from datetime import datetime, timezone
from urllib.parse import urlparse

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.extensions import db
from app.models import User
from app.services.sync_service import get_active_mode

auth_bp = Blueprint("auth", __name__)


def _is_safe_redirect(target: str) -> bool:
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc and target.startswith("/")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.overview"))

    mode = get_active_mode()

    if request.method == "POST":
        identifier = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        remember = request.form.get("remember") == "on"

        user = User.query.filter(
            (User.username == identifier) | (User.email == identifier)
        ).first()

        if user and user.is_active and user.check_password(password):
            user.last_login_at = datetime.now(timezone.utc)
            db.session.commit()
            session.permanent = True
            login_user(user, remember=remember)
            next_url = request.args.get("next") or request.form.get("next")
            if _is_safe_redirect(next_url):
                return redirect(next_url)
            return redirect(url_for("main.overview"))

        flash("Invalid username or password.", "error")

    return render_template("auth/login.html", operating_mode=mode)


@auth_bp.route("/demo-login", methods=["POST"])
def demo_login():
    """Allow visitors to explore CloudGuard in Demo Mode without AWS credentials."""
    if get_active_mode() != "demo":
        flash("Public demonstration login is disabled while Live Mode is active.", "warning")
        return redirect(url_for("auth.login"))

    demo_user = User.query.filter_by(username="demo_visitor").first()
    if not demo_user:
        flash("Demo visitor account is unavailable.", "error")
        return redirect(url_for("auth.login"))

    demo_user.last_login_at = datetime.now(timezone.utc)
    db.session.commit()
    session.permanent = True
    login_user(demo_user, remember=False)
    return redirect(url_for("main.overview"))


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))
