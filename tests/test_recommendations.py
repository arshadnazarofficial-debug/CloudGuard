import json
from app.models import AWSResource
from app.services.recommendation_engine import generate_recommendations


def _make_res(**kwargs):
    defaults = {
        "mode": "demo",
        "resource_id": "res-1",
        "resource_name": "res-1",
        "resource_type": "EC2 Instance",
        "service": "EC2",
        "region": "us-east-1",
        "status": "Healthy",
        "raw_state": "running",
        "cost_classification": "Active Billable",
        "tags_json": "{}",
        "metadata_json": "{}",
    }
    defaults.update(kwargs)
    return AWSResource(**defaults)


def test_unattached_ebs_and_unused_eip_calculate_reliable_savings():
    vol = _make_res(
        resource_id="vol-idle",
        resource_type="EBS Volume",
        service="EBS",
        raw_state="available",
        metadata_json=json.dumps({"size_gb": 100, "volume_type": "gp3"}),
    )
    eip = _make_res(
        resource_id="eipalloc-idle",
        resource_type="Elastic IP",
        service="VPC",
        raw_state="unassociated",
        metadata_json=json.dumps({"public_ip": "1.2.3.4"}),
    )
    recs = generate_recommendations([vol, eip])
    assert len(recs) == 2

    ebs_rec = next(r for r in recs if r["rule_code"] == "UNATTACHED_EBS")
    assert ebs_rec["savings_reliable"] is True
    assert ebs_rec["estimated_monthly_savings"] == 8.00

    eip_rec = next(r for r in recs if r["rule_code"] == "UNUSED_EIP")
    assert eip_rec["savings_reliable"] is True
    assert eip_rec["estimated_monthly_savings"] == 3.65


def test_stopped_ec2_not_flagged_solely_because_stopped():
    short_stopped = _make_res(
        resource_id="i-short",
        raw_state="stopped",
        metadata_json=json.dumps({"stopped_days": 5, "attached_ebs_gb": 50}),
    )
    no_storage_stopped = _make_res(
        resource_id="i-nostorage",
        raw_state="stopped",
        metadata_json=json.dumps({"stopped_days": 60, "attached_ebs_gb": 0}),
    )
    long_stopped_with_storage = _make_res(
        resource_id="i-long",
        raw_state="stopped",
        metadata_json=json.dumps({"stopped_days": 45, "attached_ebs_gb": 100, "attached_ebs_type": "gp3"}),
    )
    recs = generate_recommendations([short_stopped, no_storage_stopped, long_stopped_with_storage])
    assert len(recs) == 1
    assert recs[0]["resource_id"] == "i-long"
    assert recs[0]["rule_code"] == "LONG_STOPPED_EC2"
    assert recs[0]["estimated_monthly_savings"] == 8.00


def test_compliance_tagged_old_snapshots_are_not_flagged():
    retained_ebs = _make_res(
        resource_id="snap-keep",
        resource_type="EBS Snapshot",
        service="EBS",
        raw_state="completed",
        tags_json=json.dumps({"Retain": "true"}),
        metadata_json=json.dumps({"age_days": 300, "volume_size_gb": 200}),
    )
    old_ebs = _make_res(
        resource_id="snap-old",
        resource_type="EBS Snapshot",
        service="EBS",
        raw_state="completed",
        metadata_json=json.dumps({"age_days": 150, "volume_size_gb": 200}),
    )
    old_rds = _make_res(
        resource_id="rds-manual-old",
        resource_type="RDS Snapshot",
        service="RDS",
        raw_state="available",
        metadata_json=json.dumps({"snapshot_type": "manual", "age_days": 120}),
    )
    recs = generate_recommendations([retained_ebs, old_ebs, old_rds])
    codes = {r["rule_code"] for r in recs}
    assert "OLD_EBS_SNAPSHOT" in codes
    assert "RETAINED_RDS_SNAPSHOT" in codes
    assert all(r["resource_id"] != "snap-keep" for r in recs)
    assert all(r["savings_reliable"] is False for r in recs)


def test_underutilized_ec2_requires_sufficient_datapoints():
    insufficient = _make_res(
        resource_id="i-new",
        raw_state="running",
        metadata_json=json.dumps({"cpu_avg_14d": 2.0, "cpu_max_14d": 5.0, "cpu_datapoints": 2}),
    )
    underutilized = _make_res(
        resource_id="i-idle",
        raw_state="running",
        metadata_json=json.dumps({"cpu_avg_14d": 3.5, "cpu_max_14d": 12.0, "cpu_datapoints": 14, "instance_type": "m5.xlarge"}),
    )
    recs = generate_recommendations([insufficient, underutilized])
    assert len(recs) == 1
    assert recs[0]["resource_id"] == "i-idle"
    assert recs[0]["rule_code"] == "UNDERUTILIZED_EC2"
