from app.models import AWSResource


# Deterministic AWS US-East-1 reference storage/IP rates (USD/month)
EBS_RATE_PER_GB = {
    "gp3": 0.08,
    "gp2": 0.10,
    "io1": 0.125,
    "io2": 0.125,
    "st1": 0.045,
    "sc1": 0.015,
    "standard": 0.05,
}
EIP_MONTHLY_USD = 3.65  # $0.005/hour * 730 hours

RETENTION_TAG_KEYS = {"retain", "keep", "compliance", "legalhold"}


def _has_retention_tag(tags: dict) -> bool:
    for k, v in tags.items():
        key_l = str(k).strip().lower()
        val_l = str(v).strip().lower()
        if key_l in RETENTION_TAG_KEYS and val_l in ("true", "yes", "1", "soc2", "hipaa", "pci"):
            return True
        if key_l == "backuppolicy" and "compliance" in val_l:
            return True
    return False


def generate_recommendations(resources: list[AWSResource]) -> list[dict]:
    """
    Rule-based optimization engine.
    - Evaluates multi-factor signals; never flags a resource solely because it is stopped or old.
    - Never performs automatic destructive actions.
    - Computes savings only when reliably calculable (storage GB / Elastic IP hourly rate).
    """
    recommendations = []

    for res in resources:
        meta = res.metadata_dict
        tags = res.tags

        # Rule 1: Unattached EBS Volumes
        if res.resource_type == "EBS Volume" and res.raw_state == "available":
            size_gb = meta.get("size_gb") or 0
            vol_type = (meta.get("volume_type") or "gp3").lower()
            rate = EBS_RATE_PER_GB.get(vol_type, 0.08)
            savings = round(size_gb * rate, 2) if size_gb > 0 else None
            recommendations.append({
                "rule_code": "UNATTACHED_EBS",
                "resource_id": res.resource_id,
                "resource_name": res.resource_name,
                "resource_type": res.resource_type,
                "region": res.region,
                "priority": "High" if (savings or 0) >= 15 else "Medium",
                "title": f"Unattached {vol_type.upper()} EBS volume ({size_gb} GB)",
                "reason": (
                    f"Volume is in 'available' state and not attached to any EC2 instance, "
                    f"incurring ongoing storage charges (~${rate:.3f}/GB-month)."
                ),
                "suggested_action": (
                    "Verify with the resource owner whether data is still needed. "
                    "Create a final snapshot if archival is required, then delete the unattached volume manually."
                ),
                "estimated_monthly_savings": savings,
                "savings_reliable": savings is not None,
            })

        # Rule 2: Unused Public IPv4 / Elastic IP Addresses
        elif res.resource_type == "Elastic IP" and res.raw_state == "unassociated":
            recommendations.append({
                "rule_code": "UNUSED_EIP",
                "resource_id": res.resource_id,
                "resource_name": res.resource_name,
                "resource_type": res.resource_type,
                "region": res.region,
                "priority": "Medium",
                "title": "Unassociated Elastic IPv4 address",
                "reason": (
                    f"Elastic IP ({meta.get('public_ip', 'N/A')}) is not associated with any running "
                    "instance or network interface. AWS bills $0.005/hr for public IPv4 addresses."
                ),
                "suggested_action": (
                    "Confirm the IP is not reserved for DNS allowlisting or upcoming cutovers, "
                    "then release the Elastic IP address in the VPC console."
                ),
                "estimated_monthly_savings": EIP_MONTHLY_USD,
                "savings_reliable": True,
            })

        # Rule 3: Long-stopped EC2 instances WITH attached billable storage
        elif res.resource_type == "EC2 Instance" and res.raw_state == "stopped":
            stopped_days = meta.get("stopped_days")
            attached_gb = meta.get("attached_ebs_gb") or 0
            vol_type = (meta.get("attached_ebs_type") or "gp3").lower()
            # Do NOT classify as unnecessary solely because it is stopped:
            # require both prolonged stopped duration (>= 30 days) AND attached billable storage.
            if stopped_days is not None and stopped_days >= 30 and attached_gb > 0:
                rate = EBS_RATE_PER_GB.get(vol_type, 0.08)
                ebs_savings = round(attached_gb * rate, 2)
                recommendations.append({
                    "rule_code": "LONG_STOPPED_EC2",
                    "resource_id": res.resource_id,
                    "resource_name": res.resource_name,
                    "resource_type": res.resource_type,
                    "region": res.region,
                    "priority": "Medium",
                    "title": f"EC2 stopped {stopped_days}d with {attached_gb} GB attached storage",
                    "reason": (
                        f"Instance ({meta.get('instance_type', 'unknown')}) has been stopped for {stopped_days} days. "
                        f"While compute is not billed when stopped, its {attached_gb} GB of attached EBS storage continues to incur charges."
                    ),
                    "suggested_action": (
                        "Confirm whether this workload is still required for DR or standby. "
                        "If retired, create an AMI or EBS snapshot and terminate the instance."
                    ),
                    "estimated_monthly_savings": ebs_savings,
                    "savings_reliable": True,
                })

        # Rule 4: Potentially underutilized running EC2 instances (only with sufficient CloudWatch data)
        elif res.resource_type == "EC2 Instance" and res.raw_state == "running":
            cpu_avg = meta.get("cpu_avg_14d")
            cpu_max = meta.get("cpu_max_14d")
            datapoints = meta.get("cpu_datapoints") or 0
            if (
                cpu_avg is not None
                and datapoints >= 7
                and cpu_avg < 10.0
                and (cpu_max is None or cpu_max < 25.0)
            ):
                recommendations.append({
                    "rule_code": "UNDERUTILIZED_EC2",
                    "resource_id": res.resource_id,
                    "resource_name": res.resource_name,
                    "resource_type": res.resource_type,
                    "region": res.region,
                    "priority": "High",
                    "title": f"Low CPU utilization on {meta.get('instance_type', 'EC2')} ({cpu_avg:.1f}% avg)",
                    "reason": (
                        f"14-day CloudWatch CPU utilization averaged {cpu_avg:.1f}% (peak {cpu_max:.1f}%) across "
                        f"{datapoints} daily samples, indicating potential over-provisioning."
                    ),
                    "suggested_action": (
                        "Review memory and network metrics before changing instance size. "
                        "Consider right-sizing to a smaller family or moving batch workloads to Spot/scheduled runs."
                    ),
                    "estimated_monthly_savings": None,
                    "savings_reliable": False,
                })

        # Rule 5: Old EBS Snapshots (must not have compliance/retention tags; age alone is not sufficient)
        elif res.resource_type == "EBS Snapshot" and res.raw_state == "completed":
            age_days = meta.get("age_days") or 0
            if age_days >= 90 and not _has_retention_tag(tags):
                recommendations.append({
                    "rule_code": "OLD_EBS_SNAPSHOT",
                    "resource_id": res.resource_id,
                    "resource_name": res.resource_name,
                    "resource_type": res.resource_type,
                    "region": res.region,
                    "priority": "Low",
                    "title": f"EBS snapshot aged {age_days} days without retention tag",
                    "reason": (
                        f"Snapshot is {age_days} days old (source volume {meta.get('volume_size_gb', '?')} GB) "
                        "and lacks a retention or compliance tag. Exact savings depend on incremental block delta."
                    ),
                    "suggested_action": (
                        "Review whether this point-in-time snapshot is superseded by newer backups or Data Lifecycle Manager policies."
                    ),
                    "estimated_monthly_savings": None,
                    "savings_reliable": False,
                })

        # Rule 6: Retained Manual RDS Snapshots
        elif res.resource_type == "RDS Snapshot" and res.raw_state == "available":
            snap_type = (meta.get("snapshot_type") or "").lower()
            age_days = meta.get("age_days") or 0
            if snap_type == "manual" and age_days >= 90 and not _has_retention_tag(tags):
                recommendations.append({
                    "rule_code": "RETAINED_RDS_SNAPSHOT",
                    "resource_id": res.resource_id,
                    "resource_name": res.resource_name,
                    "resource_type": res.resource_type,
                    "region": res.region,
                    "priority": "Medium",
                    "title": f"Manual RDS snapshot retained {age_days} days",
                    "reason": (
                        f"Manual snapshot of '{meta.get('db_instance_identifier', 'unknown')}' is {age_days} days old "
                        "and lacks a retention tag. Manual RDS snapshots do not expire automatically."
                    ),
                    "suggested_action": (
                        "Verify release/migration sign-off with the database owner before removing or archiving."
                    ),
                    "estimated_monthly_savings": None,
                    "savings_reliable": False,
                })

    return recommendations
