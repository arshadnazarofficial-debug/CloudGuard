def test_health_endpoint(client):
    res = client.get("/health")
    assert res.status_code == 200
    data = res.get_json()
    assert data["status"] == "healthy"
    assert data["service"] == "CloudGuard"
    assert data["database"] == "ok"
    assert data["mode"] in ("demo", "live")


def test_security_headers_present(client):
    res = client.get("/login")
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "SAMEORIGIN"
