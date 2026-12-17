from datetime import datetime, timezone
import json
from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    Response,
    session,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import text

from app.auth.decorators import admin_required, ensure_live_mode_authorized
from app.extensions import db
from app.models import (
    Alert,
    AppSetting,
    AWSResource,
    CostSnapshot,
    Recommendation,
    SyncLog,
)
from app.services.report_service import (
    build_report_summary,
    export_inventory_csv,
    export_recommendations_csv,
)
from app.services.sync_service import (
    get_active_mode,
    get_budget_settings,
    get_monitored_regions,
    run_sync,
)

main_bp = Blueprint("main", __name__)


def _ensure_initial_demo_sync(mode: str) -> None:
    """Populate initial demo data once on first visit in Demo Mode."""
    if mode == "demo":
        has_sync = SyncLog.query.filter_by(mode="demo").first()
        if not has_sync:
            run_sync(mode="demo")


@main_bp.route("/health")
def health():
    """Application health-check endpoint for Docker, Nginx, and CI/CD verification."""
    try:
        db.session.execute(text("SELECT 1"))
        db_status = "ok"
        status_code = 200
    except Exception as exc:
        db_status = f"error: {type(exc).__name__}"
        status_code = 503

    return (
        jsonify({
            "status": "healthy" if status_code == 200 else "unhealthy",
            "service": current_app.config.get("APP_NAME", "CloudGuard"),
            "version": current_app.config.get("APP_VERSION", "1.0.0"),
            "mode": get_active_mode(),
            "database": db_status,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }),
        status_code,
    )


@main_bp.route("/")
@login_required
def index():
    return redirect(url_for("main.overview"))


@main_bp.route("/overview")
@login_required
def overview():
    ensure_live_mode_authorized()
    mode = get_active_mode()
    _ensure_initial_demo_sync(mode)

    selected_region = request.args.get("region") or session.get("selected_region", "all")
    session["selected_region"] = selected_region

    res_query = AWSResource.query.filter_by(mode=mode)
    rec_query = Recommendation.query.filter_by(mode=mode, status="Open")
    if selected_region != "all":
        res_query = res_query.filter_by(region=selected_region)
        rec_query = rec_query.filter_by(region=selected_region)

    resources = res_query.all()
    open_recs = rec_query.order_by(Recommendation.detected_at.desc()).all()

    total_resources = len(resources)
    attention_resources = sum(1 for r in resources if r.status in ("Attention", "Idle"))
    reliable_savings = round(
        sum(
            r.estimated_monthly_savings
            for r in open_recs
            if r.savings_reliable and r.estimated_monthly_savings is not None
        ),
        2,
    )

    cost_snap = (
        CostSnapshot.query.filter_by(mode=mode)
        .order_by(CostSnapshot.captured_at.desc())
        .first()
    )
    cost_data = cost_snap.payload if (cost_snap and cost_snap.is_available) else None
    cost_error = cost_snap.error_message if (cost_snap and not cost_snap.is_available) else None

    # Aggregations for Overview widgets
    service_counts = {}
    status_counts = {"Healthy": 0, "Attention": 0, "Idle": 0, "Stopped": 0}
    for r in resources:
        service_counts[r.service] = service_counts.get(r.service, 0) + 1
        status_counts[r.status] = status_counts.get(r.status, 0) + 1

    recent_syncs = (
        SyncLog.query.filter_by(mode=mode)
        .order_by(SyncLog.completed_at.desc())
        .limit(5)
        .all()
    )
    recent_resources = (
        res_query.order_by(AWSResource.created_at_aws.desc().nullslast())
        .limit(6)
        .all()
    )

    return render_template(
        "dashboard/overview.html",
        page_title="Overview",
        breadcrumb="Overview",
        total_resources=total_resources,
        attention_resources=attention_resources,
        reliable_savings=reliable_savings,
        cost_data=cost_data,
        cost_error=cost_error,
        service_counts=service_counts,
        status_counts=status_counts,
        latest_recommendations=open_recs[:5],
        recent_syncs=recent_syncs,
        recent_resources=recent_resources,
    )


@main_bp.route("/inventory")
@login_required
def inventory():
    ensure_live_mode_authorized()
    mode = get_active_mode()
    _ensure_initial_demo_sync(mode)

    selected_region = request.args.get("region") or session.get("selected_region", "all")
    session["selected_region"] = selected_region

    resources = (
        AWSResource.query.filter_by(mode=mode)
        .order_by(AWSResource.service, AWSResource.resource_type, AWSResource.resource_name)
        .all()
    )
    recs = Recommendation.query.filter_by(mode=mode).all()
    recs_by_res = {}
    for rec in recs:
        recs_by_res.setdefault(rec.resource_id, []).append(rec.to_dict())

    services = sorted({r.service for r in resources})
    resource_types = sorted({r.resource_type for r in resources})
    statuses = sorted({r.status for r in resources})
    classifications = sorted({r.cost_classification for r in resources})
    regions = sorted({r.region for r in resources})

    resources_payload = []
    for r in resources:
        item = r.to_dict()
        item["recommendations"] = recs_by_res.get(r.resource_id, [])
        resources_payload.append(item)

    return render_template(
        "dashboard/inventory.html",
        page_title="Resource Inventory",
        breadcrumb="Resource Inventory",
        resources_json=json.dumps(resources_payload),
        total_count=len(resources_payload),
        services=services,
        resource_types=resource_types,
        statuses=statuses,
        classifications=classifications,
        regions=regions,
        initial_region=selected_region,
    )


@main_bp.route("/costs")
@login_required
def costs():
    ensure_live_mode_authorized()
    mode = get_active_mode()
    _ensure_initial_demo_sync(mode)

    cost_snap = (
        CostSnapshot.query.filter_by(mode=mode)
        .order_by(CostSnapshot.captured_at.desc())
        .first()
    )
    cost_data = cost_snap.payload if (cost_snap and cost_snap.is_available) else None
    cost_error = cost_snap.error_message if (cost_snap and not cost_snap.is_available) else None

    return render_template(
        "dashboard/costs.html",
        page_title="Cost Analytics",
        breadcrumb="Cost Analytics",
        cost_data=cost_data,
        cost_data_json=json.dumps(cost_data or {}),
        cost_error=cost_error,
    )


@main_bp.route("/recommendations")
@login_required
def recommendations():
    ensure_live_mode_authorized()
    mode = get_active_mode()
    _ensure_initial_demo_sync(mode)

    selected_region = request.args.get("region") or session.get("selected_region", "all")
    session["selected_region"] = selected_region

    recs_q = Recommendation.query.filter_by(mode=mode)
    if selected_region != "all":
        recs_q = recs_q.filter_by(region=selected_region)

    all_recs = recs_q.order_by(Recommendation.detected_at.desc()).all()
    open_recs = [r for r in all_recs if r.status == "Open"]
    total_reliable_savings = round(
        sum(
            r.estimated_monthly_savings
            for r in open_recs
            if r.savings_reliable and r.estimated_monthly_savings is not None
        ),
        2,
    )

    return render_template(
        "dashboard/recommendations.html",
        page_title="Optimization Recommendations",
        breadcrumb="Recommendations",
        recommendations=all_recs,
        open_count=len(open_recs),
        high_count=sum(1 for r in open_recs if r.priority == "High"),
        total_reliable_savings=total_reliable_savings,
    )


@main_bp.route("/alerts")
@login_required
def alerts():
    ensure_live_mode_authorized()
    mode = get_active_mode()
    _ensure_initial_demo_sync(mode)

    all_alerts = (
        Alert.query.filter_by(mode=mode)
        .order_by(Alert.is_acknowledged.asc(), Alert.created_at.desc())
        .all()
    )
    return render_template(
        "dashboard/alerts.html",
        page_title="Alerts",
        breadcrumb="Alerts",
        alerts=all_alerts,
    )


@main_bp.route("/reports")
@login_required
def reports():
    ensure_live_mode_authorized()
    mode = get_active_mode()
    _ensure_initial_demo_sync(mode)

    summary = build_report_summary(mode)
    return render_template(
        "dashboard/reports.html",
        page_title="Reports",
        breadcrumb="Reports",
        summary=summary,
    )


@main_bp.route("/reports/export/<report_type>")
@login_required
def export_report(report_type):
    ensure_live_mode_authorized()
    mode = get_active_mode()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")

    if report_type == "inventory":
        csv_content = export_inventory_csv(mode)
        filename = f"cloudguard-inventory-{mode}-{timestamp}.csv"
    elif report_type == "recommendations":
        csv_content = export_recommendations_csv(mode)
        filename = f"cloudguard-recommendations-{mode}-{timestamp}.csv"
    else:
        flash("Unsupported report type requested.", "error")
        return redirect(url_for("main.reports"))

    return Response(
        csv_content,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@main_bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    ensure_live_mode_authorized()
    mode = get_active_mode()
    regions = get_monitored_regions()
    budget_usd, threshold_pct = get_budget_settings()

    if request.method == "POST":
        if current_user.is_demo_visitor:
            flash("Administrator login is required to modify CloudGuard settings.", "warning")
            return redirect(url_for("main.settings"))

        action = request.form.get("action")
        if action == "update_config":
            new_mode = request.form.get("operating_mode", mode).lower()
            if new_mode in ("demo", "live"):
                AppSetting.set("operating_mode", new_mode)
                mode = new_mode

            raw_regions = request.form.get("monitored_regions", "")
            cleaned_regions = [r.strip() for r in raw_regions.split(",") if r.strip()]
            if cleaned_regions:
                AppSetting.set("monitored_regions", ",".join(cleaned_regions))
                regions = cleaned_regions

            try:
                new_budget = max(1.0, float(request.form.get("monthly_budget_usd", budget_usd)))
                new_thresh = min(100.0, max(1.0, float(request.form.get("budget_alert_threshold_pct", threshold_pct))))
                AppSetting.set("monthly_budget_usd", f"{new_budget:.2f}")
                AppSetting.set("budget_alert_threshold_pct", f"{new_thresh:.0f}")
                budget_usd, threshold_pct = new_budget, new_thresh
            except ValueError:
                flash("Budget values must be valid numbers.", "error")
                return redirect(url_for("main.settings"))

            sync_log = run_sync(mode=mode, regions=regions)
            flash(f"Configuration saved. {sync_log.message}", "success")
            return redirect(url_for("main.settings"))

        elif action == "change_password":
            current_pw = request.form.get("current_password") or ""
            new_pw = request.form.get("new_password") or ""
            if not current_user.check_password(current_pw):
                flash("Current password is incorrect.", "error")
            elif len(new_pw) < 8:
                flash("New password must be at least 8 characters long.", "error")
            else:
                current_user.set_password(new_pw)
                db.session.commit()
                flash("Password updated successfully.", "success")
            return redirect(url_for("main.settings"))

    sync_logs = (
        SyncLog.query.filter_by(mode=mode)
        .order_by(SyncLog.completed_at.desc())
        .limit(8)
        .all()
    )

    return render_template(
        "dashboard/settings.html",
        page_title="Settings",
        breadcrumb="Settings",
        operating_mode=mode,
        monitored_regions_str=", ".join(regions),
        budget_usd=budget_usd,
        threshold_pct=threshold_pct,
        sync_logs=sync_logs,
    )
