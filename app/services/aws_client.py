from dataclasses import dataclass
from typing import Optional
import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    EndpointConnectionError,
    NoCredentialsError,
    PartialCredentialsError,
)


@dataclass
class AWSServiceError(Exception):
    """Structured exception for AWS API errors without leaking sensitive details."""

    service: str
    region: str
    code: str
    message: str

    def __str__(self) -> str:
        return f"[{self.service} / {self.region}] {self.code}: {self.message}"


class AWSClientManager:
    """
    Read-only Boto3 client factory.
    Relies exclusively on the standard AWS credential provider chain
    (EC2 IAM Instance Role in production, or environment credentials).
    Never accepts or stores hardcoded credentials.
    """

    def __init__(self, default_region: str = "us-east-1"):
        self.default_region = default_region
        self._boto_config = BotoConfig(
            connect_timeout=5,
            read_timeout=15,
            retries={"max_attempts": 2, "mode": "standard"},
        )
        self._session = boto3.session.Session(region_name=default_region)

    def get_client(self, service_name: str, region_name: Optional[str] = None):
        target_region = region_name or self.default_region
        return self._session.client(
            service_name,
            region_name=target_region,
            config=self._boto_config,
        )

    def verify_identity(self) -> dict:
        """Verify active AWS caller identity via STS without exposing secrets."""
        try:
            sts = self.get_client("sts", self.default_region)
            resp = sts.get_caller_identity()
            account = resp.get("Account", "")
            masked_account = (
                f"****{account[-4:]}" if len(account) >= 4 else "Unknown"
            )
            return {
                "connected": True,
                "account_masked": masked_account,
                "arn": resp.get("Arn", ""),
                "user_id": resp.get("UserId", ""),
            }
        except (NoCredentialsError, PartialCredentialsError) as exc:
            raise AWSServiceError(
                service="sts",
                region=self.default_region,
                code="NoCredentials",
                message="No AWS credentials or IAM instance role detected.",
            ) from exc
        except ClientError as exc:
            err = exc.response.get("Error", {})
            raise AWSServiceError(
                service="sts",
                region=self.default_region,
                code=err.get("Code", "ClientError"),
                message=err.get("Message", "Unable to verify AWS identity."),
            ) from exc
        except (EndpointConnectionError, BotoCoreError) as exc:
            raise AWSServiceError(
                service="sts",
                region=self.default_region,
                code="ConnectionError",
                message="Unable to reach AWS STS endpoint.",
            ) from exc


def translate_boto_error(service: str, region: str, exc: Exception) -> AWSServiceError:
    """Convert Boto3 exceptions into safe, user-readable AWSServiceError instances."""
    if isinstance(exc, AWSServiceError):
        return exc
    if isinstance(exc, (NoCredentialsError, PartialCredentialsError)):
        return AWSServiceError(
            service=service,
            region=region,
            code="NoCredentials",
            message="No AWS credentials or IAM instance role available.",
        )
    if isinstance(exc, ClientError):
        err = exc.response.get("Error", {})
        code = err.get("Code", "ClientError")
        msg = err.get("Message", str(exc))
        if code in ("AccessDenied", "AccessDeniedException", "UnauthorizedOperation"):
            msg = f"Missing IAM read-only permission for {service} in {region} ({code})."
        return AWSServiceError(service=service, region=region, code=code, message=msg)
    if isinstance(exc, EndpointConnectionError):
        return AWSServiceError(
            service=service,
            region=region,
            code="EndpointConnectionError",
            message=f"Could not connect to {service} endpoint in {region}.",
        )
    return AWSServiceError(
        service=service,
        region=region,
        code="AWSClientError",
        message=str(exc),
    )
