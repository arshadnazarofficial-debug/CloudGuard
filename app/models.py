from datetime import datetime, timezone
import json
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(32), default="admin", nullable=False)  # admin | demo_visitor
    is_active_account = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    last_login_at = db.Column(db.DateTime(timezone=True), nullable=True)

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @property
    def is_active(self) -> bool:
        return self.is_active_account

    @property
    def is_demo_visitor(self) -> bool:
        return self.role == "demo_visitor"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "role": self.role,
            "last_login_at": self.last_login_at.isoformat() if self.last_login_at else None,
        }


class AppSetting(db.Model):
    __tablename__ = "app_settings"

    key = db.Column(db.String(64), primary_key=True)
    value = db.Column(db.Text, nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    @classmethod
    def get(cls, key: str, default: str = None) -> str:
        row = db.session.get(cls, key)
        return row.value if row is not None else default

    @classmethod
    def set(cls, key: str, value: str) -> None:
        row = db.session.get(cls, key)
        if row is None:
            row = cls(key=key, value=str(value))
            db.session.add(row)
        else:
            row.value = str(value)
        db.session.commit()


class AWSResource(db.Model):
    __tablename__ = "aws_resources"

    id = db.Column(db.Integer, primary_key=True)
    mode = db.Column(db.String(16), nullable=False, index=True)  # demo | live
    resource_id = db.Column(db.String(128), nullable=False, index=True)
    resource_name = db.Column(db.String(256), nullable=False)
    resource_type = db.Column(db.String(64), nullable=False, index=True)
    service = db.Column(db.String(32), nullable=False, index=True)  # EC2, S3, EBS, RDS, VPC
    region = db.Column(db.String(32), nullable=False, index=True)
    status = db.Column(db.String(32), nullable=False, index=True)  # Healthy, Attention, Idle, Stopped, Unknown
    raw_state = db.Column(db.String(64), nullable=False)
    cost_classification = db.Column(db.String(32), nullable=False)  # Active Billable, Idle / Review, Free Tier / No Direct Charge
    estimated_monthly_cost = db.Column(db.Float, nullable=True)
    cost_basis = db.Column(db.String(64), nullable=True)  # e.g., "Estimated", "Unpriced"
    tags_json = db.Column(db.Text, default="{}", nullable=False)
    metadata_json = db.Column(db.Text, default="{}", nullable=False)
    created_at_aws = db.Column(db.DateTime(timezone=True), nullable=True)
    last_seen_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("mode", "resource_id", "resource_type", "region", name="uq_mode_res_type_region"),
    )

    @property
    def tags(self) -> dict:
        try:
            return json.loads(self.tags_json or "{}")
        except json.JSONDecodeError:
            return {}

    @property
    def metadata_dict(self) -> dict:
        try:
            return json.loads(self.metadata_json or "{}")
        except json.JSONDecodeError:
            return {}

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "mode": self.mode,
            "resource_id": self.resource_id,
            "resource_name": self.resource_name,
            "resource_type": self.resource_type,
            "service": self.service,
            "region": self.region,
            "status": self.status,
            "raw_state": self.raw_state,
            "cost_classification": self.cost_classification,
            "estimated_monthly_cost": self.estimated_monthly_cost,
            "cost_basis": self.cost_basis,
            "tags": self.tags,
            "metadata": self.metadata_dict,
            "created_at_aws": self.created_at_aws.isoformat() if self.created_at_aws else None,
            "last_seen_at": self.last_seen_at.isoformat() if self.last_seen_at else None,
        }


class Recommendation(db.Model):
    __tablename__ = "recommendations"

    id = db.Column(db.Integer, primary_key=True)
    mode = db.Column(db.String(16), nullable=False, index=True)
    rule_code = db.Column(db.String(64), nullable=False, index=True)
    resource_id = db.Column(db.String(128), nullable=False, index=True)
    resource_name = db.Column(db.String(256), nullable=False)
    resource_type = db.Column(db.String(64), nullable=False)
    region = db.Column(db.String(32), nullable=False)
    priority = db.Column(db.String(16), nullable=False, index=True)  # High, Medium, Low
    title = db.Column(db.String(256), nullable=False)
    reason = db.Column(db.Text, nullable=False)
    suggested_action = db.Column(db.Text, nullable=False)
    estimated_monthly_savings = db.Column(db.Float, nullable=True)
    savings_reliable = db.Column(db.Boolean, default=True, nullable=False)
    status = db.Column(db.String(24), default="Open", nullable=False)  # Open, Reviewed, Dismissed
    detected_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "mode": self.mode,
            "rule_code": self.rule_code,
            "resource_id": self.resource_id,
            "resource_name": self.resource_name,
            "resource_type": self.resource_type,
            "region": self.region,
            "priority": self.priority,
            "title": self.title,
            "reason": self.reason,
            "suggested_action": self.suggested_action,
            "estimated_monthly_savings": self.estimated_monthly_savings,
            "savings_reliable": self.savings_reliable,
            "status": self.status,
            "detected_at": self.detected_at.isoformat() if self.detected_at else None,
        }


class CostSnapshot(db.Model):
    __tablename__ = "cost_snapshots"

    id = db.Column(db.Integer, primary_key=True)
    mode = db.Column(db.String(16), nullable=False, index=True)
    payload_json = db.Column(db.Text, nullable=False)
    is_available = db.Column(db.Boolean, default=True, nullable=False)
    error_message = db.Column(db.Text, nullable=True)
    captured_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    @property
    def payload(self) -> dict:
        try:
            return json.loads(self.payload_json or "{}")
        except json.JSONDecodeError:
            return {}


class Alert(db.Model):
    __tablename__ = "alerts"

    id = db.Column(db.Integer, primary_key=True)
    mode = db.Column(db.String(16), nullable=False, index=True)
    category = db.Column(db.String(48), nullable=False, index=True)
    # spending_spike | budget_threshold | idle_resource | sync_failure
    severity = db.Column(db.String(16), nullable=False, index=True)  # Critical, Warning, Info
    title = db.Column(db.String(256), nullable=False)
    message = db.Column(db.Text, nullable=False)
    resource_id = db.Column(db.String(128), nullable=True)
    region = db.Column(db.String(32), nullable=True)
    is_acknowledged = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "mode": self.mode,
            "category": self.category,
            "severity": self.severity,
            "title": self.title,
            "message": self.message,
            "resource_id": self.resource_id,
            "region": self.region,
            "is_acknowledged": self.is_acknowledged,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class SyncLog(db.Model):
    __tablename__ = "sync_logs"

    id = db.Column(db.Integer, primary_key=True)
    mode = db.Column(db.String(16), nullable=False, index=True)
    status = db.Column(db.String(24), nullable=False)  # Success, Partial, Failed
    regions_scanned = db.Column(db.String(256), nullable=False)
    resources_discovered = db.Column(db.Integer, default=0, nullable=False)
    recommendations_generated = db.Column(db.Integer, default=0, nullable=False)
    message = db.Column(db.Text, nullable=True)
    errors_json = db.Column(db.Text, default="[]", nullable=False)
    started_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    completed_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    @property
    def errors(self) -> list:
        try:
            return json.loads(self.errors_json or "[]")
        except json.JSONDecodeError:
            return []

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "mode": self.mode,
            "status": self.status,
            "regions_scanned": self.regions_scanned,
            "resources_discovered": self.resources_discovered,
            "recommendations_generated": self.recommendations_generated,
            "message": self.message,
            "errors": self.errors,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }
