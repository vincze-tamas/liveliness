"""Tests for Apple Health sync payload parsing and endpoint behavior."""

import datetime
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

# The backend uses top-level imports (e.g. ``from models...``); add its root
# when this test is invoked from the repository root.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from api.health_sync import HealthSyncPayload, WorkoutPayload, router
from api import health_sync
from models.health_metrics import HealthMetricsCreate, HealthMetricsRead


@pytest.mark.parametrize(
    "payload",
    [
        {"date": "2026-12-04"},
        {
            "date": "2026-12-04",
            "hrv_ms": 48.5,
            "resting_hr": 52,
            "weight_kg": 71.2,
            "sleep_hours": 7.5,
            "steps": 8123,
            "active_energy_kcal": 430.0,
            "blood_oxygen_pct": 98.0,
            "workouts": [
                {
                    "type": "TrailRunning",
                    "start": "2026-12-04T07:30:00+01:00",
                    "duration_s": 3600,
                    "distance_m": 10000.0,
                    "avg_hr": 145,
                    "energy_kcal": 600.0,
                }
            ],
        },
    ],
)
def test_health_sync_payload_accepts_valid_data(payload):
    parsed = HealthSyncPayload.model_validate(payload)

    assert parsed.date == datetime.date(2026, 12, 4)
    assert parsed.workouts is not None
    if parsed.workouts:
        workout = parsed.workouts[0]
        assert workout.type == "TrailRunning"
        assert workout.duration_s == 3600
        assert workout.start.utcoffset() == datetime.timedelta(hours=1)


def test_health_sync_payload_rejects_missing_required_date():
    with pytest.raises(ValidationError):
        HealthSyncPayload.model_validate({"steps": 100})


def test_health_sync_payload_rejects_invalid_date():
    with pytest.raises(ValidationError):
        HealthSyncPayload.model_validate({"date": "not-a-date"})


def test_workout_payload_requires_core_fields():
    with pytest.raises(ValidationError):
        WorkoutPayload.model_validate({"type": "Running", "duration_s": 1200})


def test_health_metrics_schemas_validate_model_data():
    created = HealthMetricsCreate.model_validate(
        {"user_id": 7, "date": "2026-12-04", "steps": 8123, "source": "apple_health"}
    )
    read = HealthMetricsRead.model_validate(
        {
            "id": 1,
            "user_id": 7,
            "date": "2026-12-04",
            "steps": 8123,
            "source": "apple_health",
        }
    )

    assert created.date == datetime.date(2026, 12, 4)
    assert read.steps == 8123
    assert read.source == "apple_health"


def test_health_sync_returns_404_when_profile_is_missing(monkeypatch):
    db = MagicMock()
    db.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=None)))
    db.commit = AsyncMock()

    async def override_get_db():
        yield db

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[health_sync.get_db] = override_get_db

    response = TestClient(app).post("/api/health/sync", json={"date": "2026-12-04"})

    assert response.status_code == 404
    assert response.json() == {"detail": "Profile not set up"}
    db.commit.assert_not_awaited()
