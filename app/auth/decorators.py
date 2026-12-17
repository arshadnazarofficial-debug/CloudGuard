from functools import wraps
from flask import abort, flash, jsonify, redirect, request, url_for
from flask_login import current_user


def admin_required(view_func):
    """Ensure the authenticated user is a non-demo administrator."""
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Authentication required."}), 401
            return redirect(url_for("auth.login", next=request.path))
        if current_user.is_demo_visitor:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Administrator authentication is required for this action."}), 403
            flash("Please sign in with an administrator account to modify settings or access Live Mode.", "warning")
            return redirect(url_for("main.overview"))
        return view_func(*args, **kwargs)

    return wrapped


def ensure_live_mode_authorized():
    """Block uncredentialed demo visitor sessions from viewing Live Mode data."""
    from app.services.sync_service import get_active_mode

    if get_active_mode() == "live" and current_user.is_authenticated and current_user.is_demo_visitor:
        abort(403, description="Demo visitor accounts cannot access Live Mode AWS data.")
