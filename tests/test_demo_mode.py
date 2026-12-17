from app.models import AWSResource

EXPECTED_RESOURCE_TYPES = {
    "EC2 Instance",
    "S3 Bucket",
    "EBS Volume",
    "EBS Snapshot",
    "RDS Instance",
    "RDS Snapshot",
    "Elastic IP",
    "VPC",
    "Subnet",
    "Security Group",
    "Internet Gateway",
}


def test_demo_mode_populates_all_11_resource_types(app):
    with app.app_context():
        types = {r.resource_type for r in AWSResource.query.filter_by(mode="demo").all()}
        assert EXPECTED_RESOURCE_TYPES.issubset(types)


def test_overview_renders_demo_banner_and_cards(demo_visitor_client):
    res = demo_visitor_client.get("/overview")
    assert res.status_code == 200
    html = res.data.decode("utf-8")
    assert "DEMO DATA" in html
    assert "Total AWS Resources" in html
    assert "Current Month Spending" in html
    assert "Resources Requiring Attention" in html
    assert "Estimated Potential Savings" in html


def test_costs_page_distinguishes_simulated_and_credits_unavailable(demo_visitor_client):
    res = demo_visitor_client.get("/costs")
    assert res.status_code == 200
    html = res.data.decode("utf-8")
    assert "Month-to-Date Spending" in html
    assert "Estimated Monthly Spending" in html
    assert "Credit balance information is unavailable" in html
