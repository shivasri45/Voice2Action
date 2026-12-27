"""Tests for Phase 9 demo access protection and in-memory AI rate limiting."""

from collections.abc import Generator
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import create_db_engine, create_session_factory, get_db
from app.main import create_app


def _build_protected_client(
    tmp_path: Path,
    *,
    demo_token: str | None = "secret-demo-token",
    rate_limit: int = 2,
) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "phase9_sec.db"
    test_settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{db_file}",
        log_level="WARNING",
        demo_access_token=demo_token,
        ai_rate_limit_per_minute=rate_limit,
    )
    engine = create_db_engine(test_settings.database_url)
    Base.metadata.create_all(bind=engine)
    session_factory = create_session_factory(engine)
    app = create_app(settings_override=test_settings)

    def _override_get_db() -> Generator[Session, None, None]:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()
    engine.dispose()


def test_demo_access_token_protects_api_but_allows_health(tmp_path: Path) -> None:
    for tc in _build_protected_client(tmp_path, demo_token="my-secret-123"):
        assert tc.get("/api/v1/health").status_code == 200
        assert tc.get("/api/v1/ready").status_code == 200

        # Unauthenticated workflow access rejected
        assert tc.get("/api/v1/workflows").status_code == 401
        assert tc.get("/api/v1/workflows", headers={"X-Demo-Token": "wrong"}).status_code == 401

        # Authenticated access allowed
        ok = tc.get("/api/v1/workflows", headers={"Authorization": "Bearer my-secret-123"})
        assert ok.status_code == 200


def test_ai_rate_limiter_blocks_excessive_requests(tmp_path: Path) -> None:
    for tc in _build_protected_client(tmp_path, demo_token=None, rate_limit=2):
        # 2 requests allowed (even if they fail validation/config, middleware counts them)
        r1 = tc.post("/api/v1/ai/understand", json={"text": ""})
        r2 = tc.post("/api/v1/ai/understand", json={"text": ""})
        assert r1.status_code != 429
        assert r2.status_code != 429

        # 3rd request within same minute is rate-limited
        r3 = tc.post("/api/v1/ai/understand", json={"text": ""})
        assert r3.status_code == 429
