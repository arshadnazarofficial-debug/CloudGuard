from datetime import datetime, timezone
import json

from flask import current_app

from app.extensions import db
from app.models import (
    Alert,
    AppSetting,
    AWSResource,
    CostSnapshot,
    Recommendation,
    SyncLog,
)
from app.services.alert_service import evaluate_alerts
from app.services.cost_service import fetch_cost_analytics
from app.services.inventory_service import discover_inventory
from app.services.recommendation_engine import generate_recommendations


def get_active_mode() -> str:
    mode = AppSetting.get("operating_mode")
    if mode in ("demo", "live"):
        return mode
    return current_app.config.get("CLOUDGUARD_MODE", "demo")


def get_monitored_regions() -> list[str]:
    raw = AppSetting.get("monitored_regions")
    if raw:
        regions = [r.strip() for r in raw.split(",") if r.strip()]
        if regions:
            return regions
    return current_app.config.get("AWS_MONITORED_REGIONS", ["us-east-1"])


def get_budget_settings() -> tuple[float, float]:
    budget_raw = AppSetting.get("monthly_budget_usd")
    thresh_raw = AppSetting.get("budget_alert_threshold_pct")
    budget = float(budget_raw) if budget_raw else float(current_app.config.get("MONTHLY_BUDGET_USD", 2500.0))
    thresh = float(thresh_raw) if thresh_raw else float(current_app.config.get("BUDGET_ALERT_THRESHOLD_PCT", 80.0))
    return budget, thresh


def run_sync(mode: str = None, regions: list[str] = None) -> SyncLog:
    """
    Execute a full inventory, cost, recommendation, and alert sync for the target mode.
    """
    started_at = datetime.now(timezone.utc)
    active_mode = mode or get_active_mode()
    target_regions = regions or get_monitored_regions()
    default_region = current_app.config.get("AWS_DEFAULT_REGION", "us-east-1")
    budget_usd, threshold_pct = get_budget_settings()

    inv_result = discover_inventory(
        mode=active_mode,
        regions=target_regions,
        default_region=default_region,
    )
    discovered = inv_result["resources"]
    errors = inv_result["errors"]

    # Replace mode's inventory cleanly (preserving Live honesty: empty on total failure)
    AWSResource.query.filter_by(mode=active_mode).delete()
    db.session.flush()

    resource_objs = []
    for item in discovered:
        res = AWSResource(
            mode=active_mode,
            resource_id=item["resource_id"],
            resource_name=item["resource_name"],
            resource_type=item["resource_type"],
            service=item["service"],
            region=item["region"],
            status=item["status"],
            raw_state=item["raw_state"],
            cost_classification=item["cost_classification"],
            estimated_monthly_cost=item.get("estimated_monthly_cost"),
            cost_basis=item.get("cost_basis"),
            tags_json=json.dumps(item.get("tags") or {}),
            metadata_json=json.dumps(item.get("metadata") or {}),
            created_at_aws=item.get("created_at_aws"),
            last_seen_at=datetime.now(timezone.utc),
        )
        db.session.add(res)
        resource_objs.append(res)

    db.session.flush()

    # Preserve existing Reviewed/Dismissed statuses by (rule_code, resource_id)
    prev_statuses = {
        (r.rule_code, r.resource_id): r.status
        for r in Recommendation.query.filter_by(mode=active_mode).all()
    }
    Recommendation.query.filter_by(mode=active_mode).delete()
    db.session.flush()

    rec_dicts = generate_recommendations(resource_objs)
    rec_objs = []
    for rdict in rec_dicts:
        prior_status = prev_statuses.get((rdict["rule_code"], rdict["resource_id"]), "Open")
        rec = Recommendation(
            mode=active_mode,
            rule_code=rdict["rule_code"],
            resource_id=rdict["resource_id"],
            resource_name=rdict["resource_name"],
            resource_type=rdict["resource_type"],
            region=rdict["region"],
            priority=rdict["priority"],
            title=rdict["title"],
            reason=rdict["reason"],
            suggested_action=rdict["suggested_action"],
            estimated_monthly_savings=rdict.get("estimated_monthly_savings"),
            savings_reliable=rdict.get("savings_reliable", False),
            status=prior_status,
        )
        db.session.add(rec)
        rec_objs.append(rec)

    # Fetch cost data
    cost_result = fetch_cost_analytics(
        mode=active_mode,
        budget_usd=budget_usd,
        default_region=default_region,
    )
    CostSnapshot.query.filter_by(mode=active_mode).delete()
    cost_snap = CostSnapshot(
        mode=active_mode,
        payload_json=json.dumps(cost_result.get("data") or {}),
        is_available=cost_result.get("is_available", False),
        error_message=cost_result.get("error"),
    )
    db.session.add(cost_snap)

    if not cost_result.get("is_available") and cost_result.get("error"):
        errors.append({
            "service": "ce",
            "region": "us-east-1",
            "code": "CostExplorerUnavailable",
            "message": cost_result["error"],
        })

    # Re-evaluate alerts (preserve acknowledged flags by title+category)
    prev_ack = {
        (a.category, a.title): a.is_acknowledged
        for a in Alert.query.filter_by(mode=active_mode).all()
    }
    Alert.query.filter_by(mode=active_mode).delete()
    alert_dicts = evaluate_alerts(
        mode=active_mode,
        recommendations=rec_objs,
        cost_result=cost_result,
        sync_errors=errors,
        budget_threshold_pct=threshold_pct,
    )
    for adict in alert_dicts:
        alert = Alert(
            mode=active_mode,
            category=adict["category"],
            severity=adict["severity"],
            title=adict["title"],
            message=adict["message"],
            resource_id=adict.get("resource_id"),
            region=adict.get("region"),
            is_acknowledged=prev_ack.get((adict["category"], adict["title"]), False),
        )
        db.session.add(alert)

    if not errors:
        sync_status = "Success"
        msg = f"Synchronized {len(resource_objs)} resources and {len(rec_objs)} recommendations ({active_mode} mode)."
    elif resource_objs:
        sync_status = "Partial"
        msg = f"Synchronized {len(resource_objs)} resources with {len(errors)} service error(s)."
    else:
        sync_status = "Failed"
        msg = f"Synchronization failed with {len(errors)} error(s)."

    log = SyncLog(
        mode=active_mode,
        status=sync_status,
        regions_scanned=", ".join(target_regions),
        resources_discovered=len(resource_objs),
        recommendations_generated=len(rec_objs),
        message=msg,
        errors_json=json.dumps(errors),
        started_at=started_at,
        completed_at=datetime.now(timezone.utc),
    )
    db.session.add(log)
    db.session.commit()
    return log
