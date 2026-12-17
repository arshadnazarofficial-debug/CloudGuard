import os
from datetime import timedelta


class Config:
    """Base configuration loaded from environment variables."""

    APP_NAME = "CloudGuard"
    APP_TAGLINE = "Cloud visibility. Smarter spending."
    APP_VERSION = "1.0.0"

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-insecure-change-in-production")
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "sqlite:///cloudguard.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Session & CSRF security
    WTF_CSRF_ENABLED = os.environ.get("WTF_CSRF_ENABLED", "true").lower() == "true"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = (
        os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"
    )
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)

    # Operating mode: 'demo' or 'live'
    CLOUDGUARD_MODE = os.environ.get("CLOUDGUARD_MODE", "demo").lower()
    if CLOUDGUARD_MODE not in ("demo", "live"):
        CLOUDGUARD_MODE = "demo"

    # AWS configuration (no hardcoded credentials; Boto3 uses IAM instance role / env)
    AWS_DEFAULT_REGION = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
    AWS_MONITORED_REGIONS = [
        r.strip()
        for r in os.environ.get(
            "AWS_MONITORED_REGIONS", "us-east-1,us-west-2,eu-west-1"
        ).split(",")
        if r.strip()
    ]

    # Budget defaults
    MONTHLY_BUDGET_USD = float(os.environ.get("MONTHLY_BUDGET_USD", "2500.00"))
    BUDGET_ALERT_THRESHOLD_PCT = float(
        os.environ.get("BUDGET_ALERT_THRESHOLD_PCT", "80")
    )

    # Initial admin bootstrap (created only when user table is empty)
    ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@cloudguard.local")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "ChangeMe123!")


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = (
        os.environ.get("SESSION_COOKIE_SECURE", "true").lower() == "true"
    )


class TestingConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    CLOUDGUARD_MODE = "demo"
    SECRET_KEY = "test-secret-key"


config_by_name = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}
