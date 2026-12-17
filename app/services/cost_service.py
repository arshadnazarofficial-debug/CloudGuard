from datetime import date, datetime, timedelta, timezone

from app.services.aws_client import AWSClientManager, translate_boto_error
from app.services.demo_data import get_demo_cost_data


def _month_bounds(ref_date: date):
    first_of_this_month = ref_date.replace(day=1)
    last_of_prev_month = first_of_this_month - timedelta(days=1)
    first_of_prev_month = last_of_prev_month.replace(day=1)
    tomorrow = ref_date + timedelta(days=1)
    # End of current month (exclusive first day of next month)
    if ref_date.month == 12:
        first_of_next_month = date(ref_date.year + 1, 1, 1)
    else:
        first_of_next_month = date(ref_date.year, ref_date.month + 1, 1)
    return (
        first_of_this_month,
        tomorrow,
        first_of_prev_month,
        first_of_this_month,
        first_of_next_month,
    )


def fetch_cost_analytics(mode: str, budget_usd: float = 2500.0, default_region: str = "us-east-1") -> dict:
    """
    Retrieve cost analytics for Demo or Live Mode.
    In Live Mode, uses AWS Cost Explorer API (us-east-1 endpoint) and never fabricates data.
    Clearly distinguishes actual costs vs estimated forecasts and reports credit availability honestly.
    """
    if mode == "demo":
        return {"is_available": True, "error": None, "data": get_demo_cost_data(budget_usd)}

    client_mgr = AWSClientManager(default_region="us-east-1")
    try:
        ce = client_mgr.get_client("ce", "us-east-1")
        today = datetime.now(timezone.utc).date()
        mtd_start, tomorrow, prev_start, prev_end, next_month_start = _month_bounds(today)

        # 1. Daily MTD actual spend
        daily_resp = ce.get_cost_and_usage(
            TimePeriod={"Start": mtd_start.isoformat(), "End": tomorrow.isoformat()},
            Granularity="DAILY",
            Metrics=["UnblendedCost"],
        )
        daily_trend = []
        mtd_actual = 0.0
        for row in daily_resp.get("ResultsByTime", []):
            amt = float(row.get("Total", {}).get("UnblendedCost", {}).get("Amount", 0.0))
            mtd_actual += amt
            daily_trend.append({
                "date": row["TimePeriod"]["Start"],
                "amount": round(amt, 2),
                "type": "Actual (Cost Explorer)",
            })
        mtd_actual = round(mtd_actual, 2)

        # 2. Previous month + 6-month monthly history
        six_months_ago = (mtd_start - timedelta(days=155)).replace(day=1)
        hist_resp = ce.get_cost_and_usage(
            TimePeriod={"Start": six_months_ago.isoformat(), "End": tomorrow.isoformat()},
            Granularity="MONTHLY",
            Metrics=["UnblendedCost"],
        )
        monthly_history = []
        previous_month_actual = 0.0
        for row in hist_resp.get("ResultsByTime", []):
            start_str = row["TimePeriod"]["Start"]
            amt = round(float(row.get("Total", {}).get("UnblendedCost", {}).get("Amount", 0.0)), 2)
            dt_obj = datetime.strptime(start_str, "%Y-%m-%d").date()
            if dt_obj == prev_start:
                previous_month_actual = amt
            is_current = dt_obj == mtd_start
            monthly_history.append({
                "month": dt_obj.strftime("%Y-%m"),
                "label": f"{dt_obj.strftime('%b %Y')} (MTD)" if is_current else dt_obj.strftime("%b %Y"),
                "actual": amt,
                "estimated": None,
            })

        # 3. Cost breakdown by AWS Service (MTD)
        svc_resp = ce.get_cost_and_usage(
            TimePeriod={"Start": mtd_start.isoformat(), "End": tomorrow.isoformat()},
            Granularity="MONTHLY",
            Metrics=["UnblendedCost"],
            GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}],
        )
        by_service = []
        for row in svc_resp.get("ResultsByTime", []):
            for grp in row.get("Groups", []):
                amt = round(float(grp["Metrics"]["UnblendedCost"]["Amount"]), 2)
                if amt > 0:
                    by_service.append({"service": grp["Keys"][0], "amount": amt})
        by_service.sort(key=lambda x: x["amount"], reverse=True)

        # 4. Cost breakdown by Region (MTD)
        reg_resp = ce.get_cost_and_usage(
            TimePeriod={"Start": mtd_start.isoformat(), "End": tomorrow.isoformat()},
            Granularity="MONTHLY",
            Metrics=["UnblendedCost"],
            GroupBy=[{"Type": "DIMENSION", "Key": "REGION"}],
        )
        by_region = []
        for row in reg_resp.get("ResultsByTime", []):
            for grp in row.get("Groups", []):
                amt = round(float(grp["Metrics"]["UnblendedCost"]["Amount"]), 2)
                if amt > 0:
                    by_region.append({"region": grp["Keys"][0] or "global", "amount": amt})
        by_region.sort(key=lambda x: x["amount"], reverse=True)

        # 5. Forecast estimated monthly total
        estimated_monthly_total = None
        if tomorrow < next_month_start:
            try:
                fc_resp = ce.get_cost_forecast(
                    TimePeriod={"Start": tomorrow.isoformat(), "End": next_month_start.isoformat()},
                    Metric="UNBLENDED_COST",
                    Granularity="MONTHLY",
                )
                remaining_est = float(fc_resp.get("Total", {}).get("Amount", 0.0))
                estimated_monthly_total = round(mtd_actual + remaining_est, 2)
            except Exception:
                estimated_monthly_total = None

        if monthly_history and monthly_history[-1]["month"] == mtd_start.strftime("%Y-%m"):
            monthly_history[-1]["estimated"] = estimated_monthly_total

        budget_util = round((mtd_actual / budget_usd) * 100, 1) if budget_usd > 0 else 0.0

        return {
            "is_available": True,
            "error": None,
            "data": {
                "is_demo": False,
                "currency": "USD",
                "month_to_date_actual": mtd_actual,
                "previous_month_actual": previous_month_actual,
                "estimated_monthly_total": estimated_monthly_total,
                "budget_usd": budget_usd,
                "budget_utilization_pct": budget_util,
                "daily_trend": daily_trend,
                "monthly_history": monthly_history,
                "by_service": by_service[:10],
                "by_region": by_region,
                "credits": {
                    "available": False,
                    "remaining_usd": None,
                    "note": (
                        "AWS Cost Explorer does not provide a direct remaining-credit balance endpoint; "
                        "credit balance information is currently unavailable via read-only Cost Explorer APIs."
                    ),
                },
                "data_source": "AWS Cost Explorer API (UnblendedCost)",
            },
        }
    except Exception as exc:
        err = translate_boto_error("ce", "us-east-1", exc)
        return {
            "is_available": False,
            "error": f"{err.code}: {err.message}",
            "data": None,
        }
