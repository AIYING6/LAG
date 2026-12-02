"""系统权限、模板守卫、数据范围与数据包校验验收用例。"""
from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user, get_db
from app.api.v1 import system_data, system_logs, system_permissions
from app.api.v1.auth import router as auth_router
from app.core.permission_codes import (
    CLUSTER_DATA_EXPORT,
    CLUSTER_TEMPLATE_SAVE,
    SYSTEM_DATA_EXPORT,
)
from app.core.security import create_access_token, get_password_hash
from app.models.cluster_record import ClusterTaskRecord
from app.models.permission import Permission, RolePermission, UserPermission
from app.models.user import User
from app.services.cluster_package_service import cluster_package_service
from app.services.permission_seed import seed_permissions
from app.services.permission_service import permission_service
from database.base import Base


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    seed_permissions(session)
    admin = User(
        username="admin",
        email="admin@test.local",
        hashed_password=get_password_hash("admin123"),
        role="admin",
        is_active=True,
    )
    user = User(
        username="operator",
        email="op@test.local",
        hashed_password=get_password_hash("user123"),
        role="user",
        is_active=True,
    )
    session.add_all([admin, user])
    session.commit()
    session.refresh(admin)
    session.refresh(user)
    yield session, admin, user
    session.close()


@pytest.fixture()
def app_client(db_session):
    session, admin, user = db_session
    app = FastAPI()
    app.include_router(auth_router, prefix="/api/v1/auth")
    app.include_router(system_permissions.router, prefix="/api/v1/system/permissions")
    app.include_router(system_logs.router, prefix="/api/v1/system")
    app.include_router(system_data.router, prefix="/api/v1/system/data")

    def _override_db():
        try:
            yield session
        finally:
            pass

    current = {"user": admin}

    def _override_user():
        return current["user"]

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = _override_user
    client = TestClient(app)
    return client, session, admin, user, current


def test_admin_has_all_permissions(db_session):
    session, admin, user = db_session
    assert permission_service.has_permission(session, admin, CLUSTER_TEMPLATE_SAVE)
    assert permission_service.has_permission(session, admin, SYSTEM_DATA_EXPORT)
    assert permission_service.resolve_scope(session, admin, CLUSTER_DATA_EXPORT) == "all"


def test_user_default_no_template_save_or_export(db_session):
    session, admin, user = db_session
    assert not permission_service.has_permission(session, user, CLUSTER_TEMPLATE_SAVE)
    assert not permission_service.has_permission(session, user, CLUSTER_DATA_EXPORT)
    assert permission_service.has_permission(session, user, "cluster.task.read")


def test_grant_and_revoke_export_own_immediate(db_session):
    session, admin, user = db_session
    detail = permission_service.set_user_permissions(
        session,
        user,
        [{"code": CLUSTER_DATA_EXPORT, "effect": "allow", "scope": "own"}],
        admin,
    )
    assert any(g["code"] == CLUSTER_DATA_EXPORT for g in detail["effective"])
    assert permission_service.resolve_scope(session, user, CLUSTER_DATA_EXPORT) == "own"
    permission_service.revoke_user_permission(session, user, CLUSTER_DATA_EXPORT)
    assert not permission_service.has_permission(session, user, CLUSTER_DATA_EXPORT)


def test_user_deny_overrides_role_default(db_session):
    session, admin, user = db_session
    permission_service.set_user_permissions(
        session,
        user,
        [{"code": "cluster.task.read", "effect": "deny", "scope": "own"}],
        admin,
    )
    assert not permission_service.has_permission(session, user, "cluster.task.read")


def test_permissions_api_requires_admin_capability(app_client):
    client, session, admin, user, current = app_client
    current["user"] = user
    resp = client.get("/api/v1/system/permissions/catalog")
    assert resp.status_code == 403

    current["user"] = admin
    resp = client.get("/api/v1/system/permissions/catalog")
    assert resp.status_code == 200
    assert any(item["code"] == CLUSTER_TEMPLATE_SAVE for item in resp.json())


def test_me_permissions_endpoint(app_client):
    client, session, admin, user, current = app_client
    current["user"] = user
    resp = client.get("/api/v1/auth/me/permissions")
    assert resp.status_code == 200
    codes = {item["code"] for item in resp.json()}
    assert "cluster.task.read" in codes
    assert CLUSTER_TEMPLATE_SAVE not in codes


def test_log_settings_forbidden_for_normal_user(app_client):
    client, session, admin, user, current = app_client
    current["user"] = user
    resp = client.put(
        "/api/v1/system/log-settings",
        json={"retention_days": 7, "archive_enabled": True},
    )
    assert resp.status_code == 403


def test_audit_logs_have_no_delete_route(app_client):
    client, *_ = app_client
    resp = client.delete("/api/v1/system/audit-logs/1")
    assert resp.status_code == 405 or resp.status_code == 404


def test_clusterpkg_checksum_tamper_rejected(db_session):
    session, admin, user = db_session
    record = ClusterTaskRecord(
        runtime_task_id=108,
        mission_id="m108",
        owner_id=user.id,
        preset_mission_type="cluster_avoidance",
        decision_mode="human_in_loop",
        avoidance_path_algorithm="dstar_lite",
        execution_mode="closed_loop",
        state="running",
        phase="transit",
        config_snapshot='{"patrol_waypoints":[{"lat":60,"lon":120},{"lat":60.1,"lon":120.1}],"reference_origin_lla":[120,60,0]}',
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    session.add(record)
    session.commit()

    _name, data, _manifest = cluster_package_service.build_package(
        session, admin, runtime_task_id=108
    )
    assert cluster_package_service.verify_package(data)["ok"] is True

    # tamper mission.yaml without updating checksums
    buf = io.BytesIO(data)
    out = io.BytesIO()
    with zipfile.ZipFile(buf, "r") as zin, zipfile.ZipFile(out, "w") as zout:
        for item in zin.infolist():
            payload = zin.read(item.filename)
            if item.filename == "mission.yaml":
                payload = payload + b"\n# tampered\n"
            zout.writestr(item, payload)
    with pytest.raises(ValueError, match="校验失败"):
        cluster_package_service.verify_package(out.getvalue())


def test_zip_path_traversal_rejected():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../evil.txt", b"x")
        zf.writestr(
            "manifest.json",
            b'{"package_type":"cluster_mission","schema_version":"1.0"}',
        )
    from app.services.data_asset_service import data_asset_service

    with pytest.raises(ValueError, match="非法 ZIP 路径"):
        data_asset_service.validate_zip_safety(buf.getvalue())


def test_clusterpkg_restore_creates_new_task(db_session):
    session, admin, user = db_session
    from app.services.cluster_record_service import cluster_record_service

    record = ClusterTaskRecord(
        runtime_task_id=300,
        mission_id="m300",
        owner_id=user.id,
        preset_mission_type="search",
        decision_mode="auto",
        avoidance_path_algorithm="dstar_lite",
        execution_mode="closed_loop",
        state="completed",
        phase="done",
        config_snapshot=json.dumps(
            {
                "patrol_waypoints": [{"lat": 60.0, "lon": 120.0}],
                "aircraft_configs": {"A1": {"lat": 60.01, "lon": 120.01, "alt": 1000}},
                "formations_plan": [
                    {"formation_id": "F1", "formation_type": "line", "member_ids": ["A1"]}
                ],
                "reference_origin_lla": [120, 60, 0],
            }
        ),
        result_summary=json.dumps({"score": 0.9}),
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    session.add(record)
    session.commit()
    cluster_record_service.append_log(
        session, runtime_task_id=300, phase="transit", action="move", message="hello"
    )

    filename, data, _manifest = cluster_package_service.build_package(
        session, admin, runtime_task_id=300
    )
    restored = cluster_package_service.restore_as_task(
        session, user, filename=filename, data=data
    )

    assert restored["runtime_task_id"] == 301
    assert restored["owner_id"] == user.id
    assert restored["preset_mission_type"] == "search"
    assert restored["state"] == "completed"
    assert restored["formation_count"] == 1
    assert restored["aircraft_count"] == 1

    snapshot = restored["config_snapshot"]
    assert snapshot["imported_from_package"]["source_task_id"] == 300
    assert restored["result_summary"] == {"score": 0.9}

    logs = cluster_record_service.list_logs(session, 301)
    assert len(logs) == 1
    assert logs[0].message == "hello"

    # 校验和不匹配的包必须被拒绝
    buf = io.BytesIO(data)
    out = io.BytesIO()
    with zipfile.ZipFile(buf, "r") as zin, zipfile.ZipFile(out, "w") as zout:
        for item in zin.infolist():
            payload = zin.read(item.filename)
            if item.filename == "mission.yaml":
                payload = payload + b"\n# tampered\n"
            zout.writestr(item, payload)
    with pytest.raises(ValueError, match="校验失败"):
        cluster_package_service.restore_as_task(
            session, user, filename="tampered.clusterpkg", data=out.getvalue()
        )


def test_admin_can_access_other_user_task_record(db_session):
    session, admin, user = db_session
    record = ClusterTaskRecord(
        runtime_task_id=201,
        mission_id="m201",
        owner_id=user.id,
        preset_mission_type="search",
        state="running",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    session.add(record)
    session.commit()
    from app.api.permissions import authorize_resource

    # should not raise for admin
    authorize_resource(
        session,
        admin,
        "cluster.task.control",
        owner_id=record.owner_id,
        resource_type="cluster_task",
        resource_id=record.id,
    )

    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        authorize_resource(
            session,
            user,
            "cluster.task.control",
            owner_id=999,
            resource_type="cluster_task",
            resource_id=record.id,
        )
    assert exc.value.status_code == 403
