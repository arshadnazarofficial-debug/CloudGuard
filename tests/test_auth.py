from app.models import AppSetting, User


def test_protected_routes_redirect_when_unauthenticated(client):
    for path in ("/overview", "/inventory", "/costs", "/recommendations", "/alerts", "/reports", "/settings"):
        res = client.get(path, follow_redirects=False)
        assert res.status_code == 302
        assert "/login" in res.headers["Location"]


def test_password_hashing_and_login_flow(app, client):
    with app.app_context():
        admin = User.query.filter_by(username="admin").first()
        assert admin is not None
        assert admin.password_hash != "ChangeMe123!"
        assert admin.check_password("ChangeMe123!") is True

    bad = client.post("/login", data={"username": "admin", "password": "wrong"})
    assert bad.status_code == 200
    assert b"Invalid username or password" in bad.data

    good = client.post("/login", data={"username": "admin", "password": "ChangeMe123!"}, follow_redirects=False)
    assert good.status_code == 302
    assert "/overview" in good.headers["Location"]


def test_demo_visitor_cannot_switch_to_live_mode(demo_visitor_client):
    res = demo_visitor_client.post(
        "/api/mode",
        json={"mode": "live"},
    )
    assert res.status_code == 403


def test_demo_visitor_blocked_in_live_mode(app, demo_visitor_client):
    with app.app_context():
        AppSetting.set("operating_mode", "live")
    res = demo_visitor_client.get("/overview")
    assert res.status_code == 403


def test_logout_clears_session(auth_admin_client):
    res = auth_admin_client.post("/logout", follow_redirects=False)
    assert res.status_code == 302
    after = auth_admin_client.get("/overview", follow_redirects=False)
    assert after.status_code == 302
    assert "/login" in after.headers["Location"]
