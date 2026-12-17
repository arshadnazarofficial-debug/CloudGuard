from datetime import datetime, timedelta, timezone
import re
from typing import Optional

from app.services.aws_client import AWSClientManager, AWSServiceError, translate_boto_error
from app.services.demo_data import get_demo_resources
from app.services.recommendation_engine import EBS_RATE_PER_GB, EIP_MONTHLY_USD


def _tags_list_to_dict(tags: Optional[list]) -> dict:
    if not tags:
        return {}
    return {t.get("Key", ""): t.get("Value", "") for t in tags if t.get("Key")}


def _extract_name(tags_dict: dict, fallback: str) -> str:
    return tags_dict.get("Name") or fallback


def _parse_ec2_stopped_days(reason: str) -> Optional[int]:
    """Parse AWS StateTransitionReason e.g. 'User initiated (2026-10-01 12:34:56 GMT)'."""
    if not reason:
        return None
    match = re.search(r"\((\d{4}-\d{2}-\d{2})\s+\d{2}:\d{2}:\d{2}", reason)
    if not match:
        return None
    try:
        stopped_dt = datetime.strptime(match.group(1), "%Y-%m-%d").replace(tzinfo=timezone.utc)
        return max(0, (datetime.now(timezone.utc) - stopped_dt).days)
    except ValueError:
        return None


def _discover_s3_buckets(client_mgr: AWSClientManager, default_region: str) -> tuple[list[dict], list[dict]]:
    """S3 is global; list buckets once and resolve their regions."""
    discovered = []
    errors = []
    try:
        s3 = client_mgr.get_client("s3", default_region)
        resp = s3.list_buckets()
        for b in resp.get("Buckets", []):
            name = b["Name"]
            bucket_region = default_region
            try:
                loc = s3.get_bucket_location(Bucket=name).get("LocationConstraint")
                bucket_region = loc or "us-east-1"
            except Exception:
                pass
            tags = {}
            try:
                tag_resp = s3.get_bucket_tagging(Bucket=name)
                tags = _tags_list_to_dict(tag_resp.get("TagSet"))
            except Exception:
                pass
            discovered.append({
                "resource_id": name,
                "resource_name": name,
                "resource_type": "S3 Bucket",
                "service": "S3",
                "region": bucket_region,
                "status": "Healthy",
                "raw_state": "active",
                "cost_classification": "Active Billable",
                "estimated_monthly_cost": None,
                "cost_basis": "Usage-based (see Cost Explorer)",
                "tags": tags,
                "metadata": {"creation_date": b.get("CreationDate").isoformat() if b.get("CreationDate") else None},
                "created_at_aws": b.get("CreationDate"),
            })
    except Exception as exc:
        err = translate_boto_error("s3", default_region, exc)
        errors.append({"service": err.service, "region": err.region, "code": err.code, "message": err.message})
    return discovered, errors


def _get_ec2_cpu_metrics(cw_client, instance_id: str) -> dict:
    """Fetch 14-day daily average & max CPUUtilization from CloudWatch."""
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=14)
    try:
        resp = cw_client.get_metric_statistics(
            Namespace="AWS/EC2",
            MetricName="CPUUtilization",
            Dimensions=[{"Name": "InstanceId", "Value": instance_id}],
            StartTime=start,
            EndTime=now,
            Period=86400,
            Statistics=["Average", "Maximum"],
        )
        datapoints = resp.get("Datapoints", [])
        if not datapoints:
            return {"cpu_avg_14d": None, "cpu_max_14d": None, "cpu_datapoints": 0}
        avgs = [dp["Average"] for dp in datapoints if "Average" in dp]
        maxs = [dp["Maximum"] for dp in datapoints if "Maximum" in dp]
        return {
            "cpu_avg_14d": round(sum(avgs) / len(avgs), 2) if avgs else None,
            "cpu_max_14d": round(max(maxs), 2) if maxs else None,
            "cpu_datapoints": len(datapoints),
        }
    except Exception:
        return {"cpu_avg_14d": None, "cpu_max_14d": None, "cpu_datapoints": 0}


def _discover_region_resources(client_mgr: AWSClientManager, region: str) -> tuple[list[dict], list[dict]]:
    """Discover regional EC2, EBS, VPC, and RDS resources in a single AWS region."""
    resources = []
    errors = []
    now = datetime.now(timezone.utc)

    # 1. EC2 & VPC resources
    try:
        ec2 = client_mgr.get_client("ec2", region)
        cw = client_mgr.get_client("cloudwatch", region)

        # Volumes map first so we can attach storage size to EC2 instances
        volumes_by_id = {}
        try:
            paginator = ec2.get_paginator("describe_volumes")
            for page in paginator.paginate():
                for vol in page.get("Volumes", []):
                    vid = vol["VolumeId"]
                    volumes_by_id[vid] = vol
                    tags = _tags_list_to_dict(vol.get("Tags"))
                    state = vol.get("State", "unknown")
                    vtype = (vol.get("VolumeType") or "gp3").lower()
                    size_gb = vol.get("Size", 0)
                    rate = EBS_RATE_PER_GB.get(vtype, 0.08)
                    est_cost = round(size_gb * rate, 2) if size_gb else None
                    attached_inst = None
                    if vol.get("Attachments"):
                        attached_inst = vol["Attachments"][0].get("InstanceId")
                    resources.append({
                        "resource_id": vid,
                        "resource_name": _extract_name(tags, vid),
                        "resource_type": "EBS Volume",
                        "service": "EBS",
                        "region": region,
                        "status": "Idle" if state == "available" else "Healthy",
                        "raw_state": state,
                        "cost_classification": "Idle / Review" if state == "available" else "Active Billable",
                        "estimated_monthly_cost": est_cost,
                        "cost_basis": f"Calculated ({size_gb} GB {vtype})",
                        "tags": tags,
                        "metadata": {
                            "size_gb": size_gb,
                            "volume_type": vtype,
                            "iops": vol.get("Iops"),
                            "encrypted": vol.get("Encrypted", False),
                            "attached_instance": attached_inst,
                            "availability_zone": vol.get("AvailabilityZone"),
                        },
                        "created_at_aws": vol.get("CreateTime"),
                    })
        except Exception as exc:
            err = translate_boto_error("ec2:DescribeVolumes", region, exc)
            errors.append({"service": err.service, "region": region, "code": err.code, "message": err.message})

        # EC2 Instances
        try:
            paginator = ec2.get_paginator("describe_instances")
            for page in paginator.paginate():
                for reservation in page.get("Reservations", []):
                    for inst in reservation.get("Instances", []):
                        iid = inst["InstanceId"]
                        state = inst.get("State", {}).get("Name", "unknown")
                        if state == "terminated":
                            continue
                        tags = _tags_list_to_dict(inst.get("Tags"))
                        attached_gb = 0
                        attached_type = "gp3"
                        for bdm in inst.get("BlockDeviceMappings", []):
                            vol_id = bdm.get("Ebs", {}).get("VolumeId")
                            if vol_id and vol_id in volumes_by_id:
                                attached_gb += volumes_by_id[vol_id].get("Size", 0)
                                attached_type = volumes_by_id[vol_id].get("VolumeType", "gp3")

                        meta = {
                            "instance_type": inst.get("InstanceType"),
                            "availability_zone": inst.get("Placement", {}).get("AvailabilityZone"),
                            "private_ip": inst.get("PrivateIpAddress"),
                            "public_ip": inst.get("PublicIpAddress"),
                            "vpc_id": inst.get("VpcId"),
                            "subnet_id": inst.get("SubnetId"),
                            "attached_ebs_gb": attached_gb,
                            "attached_ebs_type": attached_type,
                        }

                        status = "Healthy"
                        cost_cls = "Active Billable"
                        if state == "running":
                            cw_metrics = _get_ec2_cpu_metrics(cw, iid)
                            meta.update(cw_metrics)
                            if (
                                cw_metrics["cpu_avg_14d"] is not None
                                and cw_metrics["cpu_datapoints"] >= 7
                                and cw_metrics["cpu_avg_14d"] < 10.0
                            ):
                                status = "Attention"
                                cost_cls = "Idle / Review"
                        elif state == "stopped":
                            stopped_days = _parse_ec2_stopped_days(inst.get("StateTransitionReason", ""))
                            meta["stopped_days"] = stopped_days
                            meta["state_transition_reason"] = inst.get("StateTransitionReason", "")
                            if stopped_days is not None and stopped_days >= 30 and attached_gb > 0:
                                status = "Attention"
                                cost_cls = "Idle / Review"
                            else:
                                status = "Stopped"
                                cost_cls = "Storage Only" if attached_gb > 0 else "No Direct Charge"

                        resources.append({
                            "resource_id": iid,
                            "resource_name": _extract_name(tags, iid),
                            "resource_type": "EC2 Instance",
                            "service": "EC2",
                            "region": region,
                            "status": status,
                            "raw_state": state,
                            "cost_classification": cost_cls,
                            "estimated_monthly_cost": None,
                            "cost_basis": "Compute + EBS (see Cost Explorer)",
                            "tags": tags,
                            "metadata": meta,
                            "created_at_aws": inst.get("LaunchTime"),
                        })
        except Exception as exc:
            err = translate_boto_error("ec2:DescribeInstances", region, exc)
            errors.append({"service": err.service, "region": region, "code": err.code, "message": err.message})

        # EBS Snapshots (OwnerIds=['self'])
        try:
            paginator = ec2.get_paginator("describe_snapshots")
            for page in paginator.paginate(OwnerIds=["self"]):
                for snap in page.get("Snapshots", []):
                    sid = snap["SnapshotId"]
                    tags = _tags_list_to_dict(snap.get("Tags"))
                    start_time = snap.get("StartTime")
                    age_days = max(0, (now - start_time).days) if start_time else 0
                    resources.append({
                        "resource_id": sid,
                        "resource_name": _extract_name(tags, sid),
                        "resource_type": "EBS Snapshot",
                        "service": "EBS",
                        "region": region,
                        "status": "Attention" if age_days >= 90 else "Healthy",
                        "raw_state": snap.get("State", "completed"),
                        "cost_classification": "Idle / Review" if age_days >= 90 else "Active Billable",
                        "estimated_monthly_cost": None,
                        "cost_basis": "Incremental (delta unexposed)",
                        "tags": tags,
                        "metadata": {
                            "volume_id": snap.get("VolumeId"),
                            "volume_size_gb": snap.get("VolumeSize"),
                            "encrypted": snap.get("Encrypted", False),
                            "age_days": age_days,
                        },
                        "created_at_aws": start_time,
                    })
        except Exception as exc:
            err = translate_boto_error("ec2:DescribeSnapshots", region, exc)
            errors.append({"service": err.service, "region": region, "code": err.code, "message": err.message})

        # Elastic IPs
        try:
            eips = ec2.describe_addresses().get("Addresses", [])
            for addr in eips:
                alloc_id = addr.get("AllocationId") or addr.get("PublicIp")
                tags = _tags_list_to_dict(addr.get("Tags"))
                associated = bool(addr.get("AssociationId"))
                resources.append({
                    "resource_id": alloc_id,
                    "resource_name": _extract_name(tags, addr.get("PublicIp", alloc_id)),
                    "resource_type": "Elastic IP",
                    "service": "VPC",
                    "region": region,
                    "status": "Healthy" if associated else "Idle",
                    "raw_state": "associated" if associated else "unassociated",
                    "cost_classification": "Active Billable" if associated else "Idle / Review",
                    "estimated_monthly_cost": EIP_MONTHLY_USD,
                    "cost_basis": "Calculated ($0.005/hr IPv4)",
                    "tags": tags,
                    "metadata": {
                        "public_ip": addr.get("PublicIp"),
                        "association_id": addr.get("AssociationId"),
                        "network_interface_id": addr.get("NetworkInterfaceId"),
                    },
                    "created_at_aws": None,
                })
        except Exception as exc:
            err = translate_boto_error("ec2:DescribeAddresses", region, exc)
            errors.append({"service": err.service, "region": region, "code": err.code, "message": err.message})

        # VPCs
        try:
            for vpc in ec2.describe_vpcs().get("Vpcs", []):
                vid = vpc["VpcId"]
                tags = _tags_list_to_dict(vpc.get("Tags"))
                resources.append({
                    "resource_id": vid,
                    "resource_name": _extract_name(tags, vid),
                    "resource_type": "VPC",
                    "service": "VPC",
                    "region": region,
                    "status": "Healthy",
                    "raw_state": vpc.get("State", "available"),
                    "cost_classification": "No Direct Charge",
                    "estimated_monthly_cost": 0.0,
                    "cost_basis": "AWS VPC Core",
                    "tags": tags,
                    "metadata": {"cidr_block": vpc.get("CidrBlock"), "is_default": vpc.get("IsDefault", False)},
                    "created_at_aws": None,
                })
        except Exception as exc:
            err = translate_boto_error("ec2:DescribeVpcs", region, exc)
            errors.append({"service": err.service, "region": region, "code": err.code, "message": err.message})

        # Subnets
        try:
            for sn in ec2.describe_subnets().get("Subnets", []):
                sid = sn["SubnetId"]
                tags = _tags_list_to_dict(sn.get("Tags"))
                resources.append({
                    "resource_id": sid,
                    "resource_name": _extract_name(tags, sid),
                    "resource_type": "Subnet",
                    "service": "VPC",
                    "region": region,
                    "status": "Healthy",
                    "raw_state": sn.get("State", "available"),
                    "cost_classification": "No Direct Charge",
                    "estimated_monthly_cost": 0.0,
                    "cost_basis": "VPC Networking",
                    "tags": tags,
                    "metadata": {
                        "vpc_id": sn.get("VpcId"),
                        "cidr_block": sn.get("CidrBlock"),
                        "availability_zone": sn.get("AvailabilityZone"),
                        "available_ips": sn.get("AvailableIpAddressCount"),
                    },
                    "created_at_aws": None,
                })
        except Exception as exc:
            err = translate_boto_error("ec2:DescribeSubnets", region, exc)
            errors.append({"service": err.service, "region": region, "code": err.code, "message": err.message})

        # Security Groups
        try:
            for sg in ec2.describe_security_groups().get("SecurityGroups", []):
                sgid = sg["GroupId"]
                tags = _tags_list_to_dict(sg.get("Tags"))
                resources.append({
                    "resource_id": sgid,
                    "resource_name": _extract_name(tags, sg.get("GroupName", sgid)),
                    "resource_type": "Security Group",
                    "service": "VPC",
                    "region": region,
                    "status": "Healthy",
                    "raw_state": "active",
                    "cost_classification": "No Direct Charge",
                    "estimated_monthly_cost": 0.0,
                    "cost_basis": "VPC Security",
                    "tags": tags,
                    "metadata": {
                        "vpc_id": sg.get("VpcId"),
                        "ingress_rules_count": len(sg.get("IpPermissions", [])),
                        "egress_rules_count": len(sg.get("IpPermissionsEgress", [])),
                        "description": sg.get("Description"),
                    },
                    "created_at_aws": None,
                })
        except Exception as exc:
            err = translate_boto_error("ec2:DescribeSecurityGroups", region, exc)
            errors.append({"service": err.service, "region": region, "code": err.code, "message": err.message})

        # Internet Gateways
        try:
            for igw in ec2.describe_internet_gateways().get("InternetGateways", []):
                igwid = igw["InternetGatewayId"]
                tags = _tags_list_to_dict(igw.get("Tags"))
                attachments = igw.get("Attachments", [])
                attached_vpc = attachments[0].get("VpcId") if attachments else None
                resources.append({
                    "resource_id": igwid,
                    "resource_name": _extract_name(tags, igwid),
                    "resource_type": "Internet Gateway",
                    "service": "VPC",
                    "region": region,
                    "status": "Healthy",
                    "raw_state": "attached" if attached_vpc else "detached",
                    "cost_classification": "No Direct Charge",
                    "estimated_monthly_cost": 0.0,
                    "cost_basis": "VPC Edge",
                    "tags": tags,
                    "metadata": {"attached_vpc_id": attached_vpc},
                    "created_at_aws": None,
                })
        except Exception as exc:
            err = translate_boto_error("ec2:DescribeInternetGateways", region, exc)
            errors.append({"service": err.service, "region": region, "code": err.code, "message": err.message})

    except Exception as exc:
        err = translate_boto_error("ec2", region, exc)
        errors.append({"service": err.service, "region": region, "code": err.code, "message": err.message})

    # 2. RDS Instances & RDS Snapshots
    try:
        rds = client_mgr.get_client("rds", region)
        try:
            for db_inst in rds.describe_db_instances().get("DBInstances", []):
                db_id = db_inst["DBInstanceIdentifier"]
                tags = {t["Key"]: t["Value"] for t in db_inst.get("TagList", [])}
                resources.append({
                    "resource_id": db_id,
                    "resource_name": _extract_name(tags, db_id),
                    "resource_type": "RDS Instance",
                    "service": "RDS",
                    "region": region,
                    "status": "Healthy" if db_inst.get("DBInstanceStatus") == "available" else "Attention",
                    "raw_state": db_inst.get("DBInstanceStatus", "unknown"),
                    "cost_classification": "Active Billable",
                    "estimated_monthly_cost": None,
                    "cost_basis": "Compute + Storage (see Cost Explorer)",
                    "tags": tags,
                    "metadata": {
                        "engine": f"{db_inst.get('Engine')} {db_inst.get('EngineVersion')}",
                        "instance_class": db_inst.get("DBInstanceClass"),
                        "multi_az": db_inst.get("MultiAZ", False),
                        "allocated_storage_gb": db_inst.get("AllocatedStorage"),
                        "storage_encrypted": db_inst.get("StorageEncrypted", False),
                    },
                    "created_at_aws": db_inst.get("InstanceCreateTime"),
                })
        except Exception as exc:
            err = translate_boto_error("rds:DescribeDBInstances", region, exc)
            errors.append({"service": err.service, "region": region, "code": err.code, "message": err.message})

        try:
            for snap in rds.describe_db_snapshots().get("DBSnapshots", []):
                snap_id = snap["DBSnapshotIdentifier"]
                snap_type = snap.get("SnapshotType", "automated")
                created = snap.get("SnapshotCreateTime")
                age_days = max(0, (now - created).days) if created else 0
                tags = {t["Key"]: t["Value"] for t in snap.get("TagList", [])}
                is_old_manual = snap_type == "manual" and age_days >= 90
                resources.append({
                    "resource_id": snap_id,
                    "resource_name": _extract_name(tags, snap_id),
                    "resource_type": "RDS Snapshot",
                    "service": "RDS",
                    "region": region,
                    "status": "Attention" if is_old_manual else "Healthy",
                    "raw_state": snap.get("Status", "available"),
                    "cost_classification": "Idle / Review" if is_old_manual else ("Free Tier / Automated" if snap_type == "automated" else "Active Billable"),
                    "estimated_monthly_cost": 0.0 if snap_type == "automated" else None,
                    "cost_basis": "Automated Backup Window" if snap_type == "automated" else "Manual Snapshot Storage",
                    "tags": tags,
                    "metadata": {
                        "db_instance_identifier": snap.get("DBInstanceIdentifier"),
                        "snapshot_type": snap_type,
                        "engine": snap.get("Engine"),
                        "allocated_storage_gb": snap.get("AllocatedStorage"),
                        "age_days": age_days,
                    },
                    "created_at_aws": created,
                })
        except Exception as exc:
            err = translate_boto_error("rds:DescribeDBSnapshots", region, exc)
            errors.append({"service": err.service, "region": region, "code": err.code, "message": err.message})

    except Exception as exc:
        err = translate_boto_error("rds", region, exc)
        errors.append({"service": err.service, "region": region, "code": err.code, "message": err.message})

    return resources, errors


def discover_inventory(mode: str, regions: list[str], default_region: str = "us-east-1") -> dict:
    """
    Discover AWS resources according to the active operating mode.
    In Live Mode, never silently falls back to demo data on errors.
    """
    if mode == "demo":
        return {
            "resources": get_demo_resources(regions),
            "errors": [],
            "account_info": {"mode": "demo", "account_masked": "DEMO-0000"},
        }

    client_mgr = AWSClientManager(default_region=default_region)
    errors = []
    all_resources = []

    try:
        identity = client_mgr.verify_identity()
    except AWSServiceError as exc:
        return {
            "resources": [],
            "errors": [{"service": exc.service, "region": exc.region, "code": exc.code, "message": exc.message}],
            "account_info": {"mode": "live", "connected": False},
        }

    s3_resources, s3_errors = _discover_s3_buckets(client_mgr, default_region)
    # Filter S3 buckets by requested regions if specific regions provided
    if regions:
        s3_resources = [r for r in s3_resources if r["region"] in regions]
    all_resources.extend(s3_resources)
    errors.extend(s3_errors)

    for region in regions:
        reg_resources, reg_errors = _discover_region_resources(client_mgr, region)
        all_resources.extend(reg_resources)
        errors.extend(reg_errors)

    return {
        "resources": all_resources,
        "errors": errors,
        "account_info": identity,
    }
