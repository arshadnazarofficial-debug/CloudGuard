import os
from flask import Flask, render_template, session
from flask_login import current_user

from app.config import config_by_name
from app.extensions import csrf, db, login_manager
from app.models import Alert, AppSetting, SyncLog, User
from app.services.sync_service import get_active_mode, get_monitored_regions


def create_app(config_name: str = None) -> Flask:
    env_name = config_name or os.environ.get("FLASK_ENV", "development")
    cfg_class = config_by_name.get(env_name, config_by_name["development"])

    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.from_object(cfg_class)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    @login_manager.user_loader
    def load_user(user_id: str):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    from app.auth import auth_bp
    from app.routes import api_bp, main_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(api_bp)

    @app.context_processor
    def inject_global_layout_context():
        mode = get_active_mode()
        regions = get_monitored_regions()
        selected_region = session.get("selected_region", "all")

        last_sync = None
        unack_alerts_count = 0
        recent_alerts = []

        if current_user.is_authenticated:
            last_sync = (
                SyncLog.query.filter_by(mode=mode)
                .order_by(SyncLog.completed_at.desc())
                .first()
            )
            unack_alerts_count = Alert.query.filter_by(
                mode=mode, is_acknowledged=False
            ).count()
            recent_alerts = (
                Alert.query.filter_by(mode=mode)
                .order_by(Alert.is_acknowledged.asc(), Alert.created_at.desc())
                .limit(5)
                .all()
            )

        return {
            "app_name": app.config["APP_NAME"],
            "app_tagline": app.config["APP_TAGLINE"],
            "operating_mode": mode,
            "monitored_regions": regions,
            "selected_region": selected_region,
            "last_sync": last_sync,
            "unack_alerts_count": unack_alerts_count,
            "recent_alerts": recent_alerts,
        }

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.errorhandler(403)
    def forbidden(err):
        return render_template("errors/error.html", code=403, title="Access Denied", message=str(err.description)), 403

    @app.errorhandler(404)
    def not_found(err):
        return render_template("errors/error.html", code=404, title="Page Not Found", message="The requested resource could not be found."), 404

    with app.app_context():
        db.create_all()
        _bootstrap_defaults(app)

    return app


def _bootstrap_defaults(app: Flask) -> None:
    """Create initial admin and demo visitor users if none exist."""
    if not AppSetting.get("operating_mode"):
        AppSetting.set("operating_mode", app.config["CLOUDGUARD_MODE"])
    if not AppSetting.get("monitored_regions"):
        AppSetting.set("monitored_regions", ",".join(app.config["AWS_MONITORED_REGIONS"]))

    if not User.query.filter_by(role="admin").first():
        admin = User(
            username=app.config["ADMIN_USERNAME"],
            email=app.config["ADMIN_EMAIL"],
            role="admin",
        )
        admin.set_password(app.config["ADMIN_PASSWORD"])
        db.session.add(admin)

    if not User.query.filter_by(username="demo_visitor").first():
        demo = User(
            username="demo_visitor",
            email="demo@cloudguard.local",
            role="demo_visitor",
        )
        demo.set_password("demo-visitor-read-only")
        db.session.add(demo)

    db.session.commit()
