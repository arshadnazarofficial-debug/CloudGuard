from botocore.exceptions import NoCredentialsError

from app.models import Alert, AWSResource, CostSnapshot
from app.services.sync_service import run_sync


def test_live_mode_never_falls_back_to_demo_data_on_missing_credentials(app, monkeypatch):
    def raise_no_creds(self):
        raise NoCredentialsError()

    monkeypatch.setattr("app.services.aws_client.AWSClientManager.verify_identity", lambda self: (_ for _ in ()).throw(
        __import__("app.services.aws_client", fromlist=["AWSServiceError"]).AWSServiceError(
            service="sts", region="us-east-1", code="NoCredentials", message="No credentials"
        )
    ))
    monkeypatch.setattr(
        "app.services.cost_service.AWSClientManager.get_client",
        lambda self, svc, region=None: (_ for _ in ()).throw(NoCredentialsError()),
    )

    with app.app_context():
        log = run_sync(mode="live", regions=["us-east-1"])
        assert log.status == "Failed"
        assert log.resources_discovered == 0
        assert AWSResource.query.filter_by(mode="live").count() == 0

        cost_snap = CostSnapshot.query.filter_by(mode="live").first()
        assert cost_snap is not None
        assert cost_snap.is_available is False

        sync_alert = Alert.query.filter_by(mode="live", category="sync_failure").first()
        assert sync_alert is not None
