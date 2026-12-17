from app.models import Alert, Recommendation


def evaluate_alerts(
    mode: str,
    recommendations: list[Recommendation],
    cost_result: dict,
    sync_errors: list[dict],
    budget_threshold_pct: float = 80.0,
) -> list[dict]:
    """
    Generate structured operational alerts for:
    1. Unexpected spending increases
    2. Budget threshold warnings
    3. Newly detected potentially idle resources
    4. Resource synchronization failures
    """
    alerts = []

    # 1. Synchronization failures
    if sync_errors:
        sample = sync_errors[0]
        alerts.append({
            "category": "sync_failure",
            "severity": "Critical" if len(sync_errors) > 3 else "Warning",
            "title": f"AWS synchronization reported {len(sync_errors)} issue(s)",
            "message": (
                f"{sample.get('service', 'AWS')} in {sample.get('region', 'unknown')}: "
                f"{sample.get('message', 'API access issue')}"
            ),
            "resource_id": None,
            "region": sample.get("region"),
        })

    # 2. Cost-based alerts (unexpected spending spike & budget threshold)
    if cost_result.get("is_available") and cost_result.get("data"):
        cdata = cost_result["data"]
        util_pct = cdata.get("budget_utilization_pct", 0.0)
        budget_usd = cdata.get("budget_usd", 0.0)
        mtd = cdata.get("month_to_date_actual", 0.0)
        est_total = cdata.get("estimated_monthly_total")

        if util_pct >= 100.0:
            alerts.append({
                "category": "budget_threshold",
                "severity": "Critical",
                "title": f"Monthly budget exceeded ({util_pct:.1f}%)",
                "message": (
                    f"Month-to-date spend (${mtd:,.2f}) has exceeded the configured "
                    f"monthly budget of ${budget_usd:,.2f}."
                ),
                "resource_id": None,
                "region": "global",
            })
        elif util_pct >= budget_threshold_pct:
            alerts.append({
                "category": "budget_threshold",
                "severity": "Warning",
                "title": f"Budget threshold reached ({util_pct:.1f}%)",
                "message": (
                    f"Month-to-date spend (${mtd:,.2f}) has reached {util_pct:.1f}% of the "
                    f"${budget_usd:,.2f} monthly budget (threshold {budget_threshold_pct:.0f}%)."
                ),
                "resource_id": None,
                "region": "global",
            })
        elif est_total and budget_usd > 0 and est_total > budget_usd:
            alerts.append({
                "category": "budget_threshold",
                "severity": "Warning",
                "title": "Forecasted spend exceeds monthly budget",
                "message": (
                    f"Estimated end-of-month total (${est_total:,.2f}) is projected to exceed "
                    f"the ${budget_usd:,.2f} monthly budget."
                ),
                "resource_id": None,
                "region": "global",
            })

        # Check for unexpected daily spending spike (> 35% above trailing average)
        daily = cdata.get("daily_trend") or []
        if len(daily) >= 5:
            amounts = [d["amount"] for d in daily[:-1]]
            avg_prev = sum(amounts) / len(amounts) if amounts else 0.0
            peak_day = max(daily, key=lambda d: d["amount"])
            if avg_prev > 0 and peak_day["amount"] > avg_prev * 1.35:
                pct_over = ((peak_day["amount"] - avg_prev) / avg_prev) * 100
                alerts.append({
                    "category": "spending_spike",
                    "severity": "Warning",
                    "title": f"Daily spend spike detected on {peak_day['date']}",
                    "message": (
                        f"Daily spend reached ${peak_day['amount']:,.2f}, which is {pct_over:.0f}% above "
                        f"the period daily average (${avg_prev:,.2f})."
                    ),
                    "resource_id": None,
                    "region": "global",
                })

    # 3. Newly detected potentially idle resources (summarize top findings)
    high_or_idle = [
        r for r in recommendations
        if r.rule_code in ("UNATTACHED_EBS", "UNUSED_EIP", "UNDERUTILIZED_EC2", "LONG_STOPPED_EC2")
    ]
    for rec in high_or_idle[:4]:
        savings_note = (
            f" Estimated savings: ${rec.estimated_monthly_savings:,.2f}/mo."
            if rec.savings_reliable and rec.estimated_monthly_savings is not None
            else ""
        )
        alerts.append({
            "category": "idle_resource",
            "severity": "Warning" if rec.priority == "High" else "Info",
            "title": f"{rec.resource_type}: {rec.resource_name}",
            "message": f"{rec.title}.{savings_note}",
            "resource_id": rec.resource_id,
            "region": rec.region,
        })

    return alerts
