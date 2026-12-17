from flask import Blueprint, jsonify, request, session
from flask_login import current_user, login_required

from app.auth.decorators import admin_required, ensure_live_mode_authorized
from app.extensions import db
from app.models import Alert, AppSetting, AWSResource, CostSnapshot, Recommendation
from app.services.sync_service import get_active_mode, get_monitored_regions, run_sync

api_bp = Blueprint("api", __name__, url_prefix="/api")


@api_bp.route("/sync", methods=["POST"])
@login_required
def trigger_sync():
    ensure_live_mode_authorized()
    mode = get_active_mode()
    if mode == "live" and current_user.is_demo_visitor:
        return jsonify({"error": "Authentication required for Live Mode sync."}), 403

    sync_log = run_sync(mode=mode, regions=get_monitored_regions())
    return jsonify({
        "status": sync_log.status,
        "message": sync_log.message,
        "resources_discovered": sync_log.resources_discovered,
        "recommendations_generated": sync_log.recommendations_generated,
        "errors": sync_log.errors,
        "completed_at": sync_log.completed_at.isoformat(),
    })


@api_bp.route("/region", methods=["POST"])
@login_required
def set_region_filter():
    data = request.get_json(silent=True) or {}
    region = (data.get("region") or "all").strip()
    session["selected_region"] = region
    return jsonify({"selected_region": region})


@api_bp.route("/resources", methods=["GET"])
@login_required
def list_resources():
    ensure_live_mode_authorized()
    mode = get_active_mode()
    q = AWSResource.query.filter_by(mode=mode)

    region = request.args.get("region")
    if region and region != "all":
        q = q.filter_by(region=region)
    service = request.args.get("service")
    if service and service != "all":
        q = q.filter_by(service=service)
    status = request.args.get("status")
    if status and status != "all":
        q = q.filter_by(status=status)

    items = [r.to_dict() for r in q.all()]
    return jsonify({"mode": mode, "count": len(items), "resources": items})


@api_bp.route("/resources/<int:resource_pk>", methods=["GET"])
@login_required
def get_resource_detail(resource_pk):
    ensure_live_mode_authorized()
    mode = get_active_mode()
    res = AWSResource.query.filter_by(id=resource_pk, mode=mode).first_or_404()
    recs = Recommendation.query.filter_by(mode=mode, resource_id=res.resource_id).all()
    payload = res.to_dict()
    payload["recommendations"] = [r.to_dict() for r in recs]
    return jsonify(payload)


@api_bp.route("/recommendations/<int:rec_id>/status", methods=["POST"])
@login_required
def update_recommendation_status(rec_id):
    ensure_live_mode_authorized()
    mode = get_active_mode()
    rec = Recommendation.query.filter_by(id=rec_id, mode=mode).first_or_404()
    data = request.get_json(silent=True) or {}
    new_status = data.get("status")
    if new_status not in ("Open", "Reviewed", "Dismissed"):
        return jsonify({"error": "Invalid recommendation status."}), 400
    rec.status = new_status
    db.session.commit()
    return jsonify({"id": rec.id, "status": rec.status})


@api_bp.route("/alerts/<int:alert_id>/acknowledge", methods=["POST"])
@login_required
def acknowledge_alert(alert_id):
    ensure_live_mode_authorized()
    mode = get_active_mode()
    alert = Alert.query.filter_by(id=alert_id, mode=mode).first_or_404()
    data = request.get_json(silent=True) or {}
    ack = bool(data.get("acknowledged", True))
    alert.is_acknowledged = ack
    db.session.commit()
    return jsonify({"id": alert.id, "is_acknowledged": alert.is_acknowledged})


@api_bp.route("/mode", methods=["POST"])
@admin_required
def switch_mode():
    data = request.get_json(silent=True) or {}
    target_mode = (data.get("mode") or "").lower()
    if target_mode not in ("demo", "live"):
        return jsonify({"error": "Mode must be 'demo' or 'live'."}), 400
    AppSetting.set("operating_mode", target_mode)
    sync_log = run_sync(mode=target_mode, regions=get_monitored_regions())
    return jsonify({
        "mode": target_mode,
        "sync_status": sync_log.status,
        "message": sync_log.message,
    })


@api_bp.route("/costs", methods=["GET"])
@login_required
def get_costs_json():
    ensure_live_mode_authorized()
    mode = get_active_mode()
    snap = (
        CostSnapshot.query.filter_by(mode=mode)
        .order_by(CostSnapshot.captured_at.desc())
        .first()
    )
    if not snap:
        return jsonify({"is_available": False, "error": "No cost snapshot captured yet."}), 404
    return jsonify({
        "is_available": snap.is_available,
        "error": snap.error_message,
        "data": snap.payload if snap.is_available else None,
    })
