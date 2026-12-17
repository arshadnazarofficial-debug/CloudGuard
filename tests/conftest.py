import pytest

from app import create_app
from app.extensions import db
from app.services.sync_service import run_sync


@pytest.fixture()
def app():
    app = create_app("testing")
    with app.app_context():
        run_sync(mode="demo")
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def auth_admin_client(client):
    res = client.post(
        "/login",
        data={"username": "admin", "password": "ChangeMe123!"},
        follow_redirects=False,
    )
    assert res.status_code in (302, 200)
    return client


@pytest.fixture()
def demo_visitor_client(client):
    res = client.post("/demo-login", follow_redirects=False)
    assert res.status_code == 302
    return client
