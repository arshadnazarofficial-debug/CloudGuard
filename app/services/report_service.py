import csv
from datetime import datetime, timezone
import io

from app.models import AWSResource, CostSnapshot, Recommendation


def build_report_summary(mode: str) -> dict:
    """Build inventory and cost optimization summary for the Reports view."""
    resources = AWSResource.query.filter_by(mode=mode).all()
    recs = Recommendation.query.filter_by(mode=mode).all()
    cost_snap = (
        CostSnapshot.query.filter_by(mode=mode)
        .order_by(CostSnapshot.captured_at.desc())
        .first()
    )

    by_type = {}
    by_region = {}
    by_status = {}
    for r in resources:
        by_type[r.resource_type] = by_type.get(r.resource_type, 0) + 1
        by_region[r.region] = by_region.get(r.region, 0) + 1
        by_status[r.status] = by_status.get(r.status, 0) + 1

    open_recs = [r for r in recs if r.status == "Open"]
    reliable_savings = sum(
        r.estimated_monthly_savings for r in open_recs
        if r.savings_reliable and r.estimated_monthly_savings is not None
    )

    by_priority = {"High": 0, "Medium": 0, "Low": 0}
    for r in open_recs:
        by_priority[r.priority] = by_priority.get(r.priority, 0) + 1

    cost_data = cost_snap.payload if (cost_snap and cost_snap.is_available) else None

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "inventory": {
            "total_resources": len(resources),
            "by_type": sorted(by_type.items(), key=lambda x: x[1], reverse=True),
            "by_region": sorted(by_region.items(), key=lambda x: x[1], reverse=True),
            "by_status": by_status,
        },
        "optimization": {
            "total_recommendations": len(recs),
            "open_recommendations": len(open_recs),
            "reliable_monthly_savings": round(reliable_savings, 2),
            "by_priority": by_priority,
        },
        "cost": cost_data,
    }


def export_inventory_csv(mode: str) -> str:
    """Export discovered resources and linked recommendations as a clean CSV string."""
    resources = (
        AWSResource.query.filter_by(mode=mode)
        .order_by(AWSResource.service, AWSResource.resource_type, AWSResource.resource_name)
        .all()
    )
    recs = Recommendation.query.filter_by(mode=mode).all()
    rec_map = {}
    for rec in recs:
        rec_map.setdefault(rec.resource_id, []).append(rec.title)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Mode",
        "Resource Name",
        "Resource Type",
        "Service",
        "Resource ID",
        "AWS Region",
        "Status",
        "Raw State",
        "Cost Classification",
        "Estimated Monthly Cost (USD)",
        "Cost Basis",
        "Recommendations",
        "Last Seen (UTC)",
    ])
    for r in resources:
        rec_titles = "; ".join(rec_map.get(r.resource_id, [])) or "None"
        writer.writerow([
            mode.upper(),
            r.resource_name,
            r.resource_type,
            r.service,
            r.resource_id,
            r.region,
            r.status,
            r.raw_state,
            r.cost_classification,
            f"{r.estimated_monthly_cost:.2f}" if r.estimated_monthly_cost is not None else "N/A",
            r.cost_basis or "",
            rec_titles,
            r.last_seen_at.isoformat() if r.last_seen_at else "",
        ])
    return output.getvalue()


def export_recommendations_csv(mode: str) -> str:
    """Export optimization recommendations as CSV."""
    recs = (
        Recommendation.query.filter_by(mode=mode)
        .order_by(Recommendation.priority, Recommendation.resource_type)
        .all()
    )
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Mode",
        "Priority",
        "Rule Code",
        "Resource Name",
        "Resource Type",
        "Resource ID",
        "AWS Region",
        "Title",
        "Reason",
        "Suggested Action",
        "Estimated Monthly Savings (USD)",
        "Savings Reliably Calculable",
        "Review Status",
        "Detected At (UTC)",
    ])
    for r in recs:
        writer.writerow([
            mode.upper(),
            r.priority,
            r.rule_code,
            r.resource_name,
            r.resource_type,
            r.resource_id,
            r.region,
            r.title,
            r.reason,
            r.suggested_action,
            f"{r.estimated_monthly_savings:.2f}" if r.estimated_monthly_savings is not None else "N/A",
            "Yes" if r.savings_reliable else "No",
            r.status,
            r.detected_at.isoformat() if r.detected_at else "",
        ])
    return output.getvalue()
