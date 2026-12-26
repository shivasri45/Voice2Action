"""Tests for health and readiness endpoints."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import create_db_engine, create_session_factory, get_db
from app.main import create_app


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["environment"] == "test"
    assert "X-Correlation-ID" in response.headers


def test_health_preserves_correlation_id(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"X-Correlation-ID": "req-12345"})
    assert response.status_code == 200
    assert response.headers["X-Correlation-ID"] == "req-12345"


def test_readiness_endpoint_connected(client: TestClient) -> None:
    response = client.get("/api/v1/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "connected"}


def test_readiness_endpoint_unavailable_when_db_down() -> None:
    app = create_app(Settings(app_env="test", log_level="WARNING"))
    bad_engine = create_db_engine("sqlite:///Z:/nonexistent_dir_12345/missing.db")
    bad_factory = create_session_factory(bad_engine)

    def _broken_db() -> Session:  # type: ignore[misc]
        session = bad_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _broken_db
    with TestClient(app) as broken_client:
        response = broken_client.get("/api/v1/ready")
    bad_engine.dispose()

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "disconnected"}
