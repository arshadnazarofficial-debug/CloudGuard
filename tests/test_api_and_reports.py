from app.models import Alert, Recommendation


def test_inventory_and_recommendations_csv_exports(demo_visitor_client):
    inv_csv = demo_visitor_client.get("/reports/export/inventory")
    assert inv_csv.status_code == 200
    assert inv_csv.mimetype == "text/csv"
    assert b"Resource Name,Resource Type,Service,Resource ID" in inv_csv.data
    assert b"prod-api-gateway-01" in inv_csv.data

    rec_csv = demo_visitor_client.get("/reports/export/recommendations")
    assert rec_csv.status_code == 200
    assert b"Rule Code,Resource Name,Resource Type" in rec_csv.data


def test_recommendation_status_and_alert_ack_apis(app, auth_admin_client):
    with app.app_context():
        rec = Recommendation.query.filter_by(mode="demo").first()
        alert = Alert.query.filter_by(mode="demo").first()
        assert rec is not None
        assert alert is not None
        rec_id = rec.id
        alert_id = alert.id

    res_rec = auth_admin_client.post(f"/api/recommendations/{rec_id}/status", json={"status": "Reviewed"})
    assert res_rec.status_code == 200
    assert res_rec.get_json()["status"] == "Reviewed"

    res_alert = auth_admin_client.post(f"/api/alerts/{alert_id}/acknowledge", json={"acknowledged": True})
    assert res_alert.status_code == 200
    assert res_alert.get_json()["is_acknowledged"] is True


def test_sync_api_endpoint_in_demo_mode(demo_visitor_client):
    res = demo_visitor_client.post("/api/sync")
    assert res.status_code == 200
    data = res.get_json()
    assert data["status"] == "Success"
    assert data["resources_discovered"] >= 20
