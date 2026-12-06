from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from services.store.database import Database
from services.store.models import IdeaRecord, IdeaVersion, RunRecord, User
from shared.application import RunUpdate
from shared.discovery import DiscoveryResult
from tests.test_real_validation import request, system


def test_upgrade_preserves_existing_run_and_readiness_follows_schema_head(tmp_path: Path) -> None:
    database = Database(f"sqlite:///{tmp_path / 'upgrade.sqlite'}")
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parents[1] / "services/store/migrations"))
    with database.engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "001")
    assert not database.ready()
    value = request()
    payload = {
        "user_id": "old-user",
        "profile": value.profile.model_dump(mode="json"),
        "idea": value.idea.model_dump(mode="json"),
        "kind": "validate",
    }
    with database.engine.begin() as connection:
        connection.execute(
            User.__table__.insert().values(
                id="old-user",
                email="old@example.invalid",
                password_hash="fixture-only",
                created_at=datetime.now(UTC),
            )
        )
        connection.execute(
            IdeaRecord.__table__.insert().values(
                id="old-idea",
                user_id="old-user",
                title="Existing idea",
                source="own",
                created_at=datetime.now(UTC),
            )
        )
        connection.execute(
            IdeaVersion.__table__.insert().values(
                idea_id="old-idea", version=1, input=payload, verdict=None, created_at=datetime.now(UTC)
            )
        )
        connection.execute(
            RunRecord.__table__.insert().values(
                id="old-run",
                user_id="old-user",
                idea_id="old-idea",
                version=1,
                status="QUEUED",
                input=payload,
                result=None,
                error=None,
                pending=None,
                next_sequence=0,
                created_at=datetime.now(UTC),
            )
        )
    database.migrate()
    assert database.ready()
    with database.sessions() as session:
        row = session.scalar(select(RunRecord).where(RunRecord.id == "old-run"))
        assert row is not None and row.input == payload and row.discovery is None
        assert session.get(User, "old-user").email == "old@example.invalid"


def parent(store, run):
    value = {**run["input"], "kind": "discover", "request_id": None, "idea_id": None}
    created = store.call("POST", "/runs", value)
    store.call(
        "PUT",
        f"/runs/{created['run_id']}",
        {
            "status": "RUNNING",
            "expected_status": "QUEUED",
        },
        {"user_id": run["user_id"]},
    )
    return created


def test_empty_discovery_explains_gap_without_fabricating_a_parent_verdict(tmp_path: Path) -> None:
    _, run, store, _, _ = system(tmp_path)
    created = parent(store, run)
    completed = store.call(
        "PUT",
        f"/runs/{created['run_id']}",
        {
            "status": "SUCCEEDED",
            "expected_status": "RUNNING",
            "discovery": {
                "candidates": [],
                "evidence": [],
                "debate_rounds": 0,
                "missing": ["No corroborated gap evidence"],
            },
        },
        {"user_id": run["user_id"]},
    )
    assert completed["discovery"]["missing"] and completed["result"] is None
    assert (
        store.call("GET", f"/ideas/{created['idea_id']}/versions", params={"user_id": run["user_id"]})[0][
            "verdict"
        ]
        is None
    )


def test_candidate_requires_finished_matching_validation_run(tmp_path: Path) -> None:
    flow, run, store, kb, _ = system(tmp_path)
    created = parent(store, run)
    result = {
        "candidates": [
            {
                "idea": run["input"]["idea"],
                "gap_evidence_ids": [kb.evidence[0].evidence_id],
                "rationale": "A fixture hypothesis needing validation",
                "validation_run_id": run["run_id"],
            }
        ],
        "evidence": [e.model_dump(mode="json") for e in kb.evidence],
        "debate_rounds": 1,
    }
    body = {"status": "SUCCEEDED", "expected_status": "RUNNING", "discovery": result}
    with pytest.raises(HTTPException) as error:
        store.call("PUT", f"/runs/{created['run_id']}", body, {"user_id": run["user_id"]})
    assert error.value.status_code == 422
    flow.execute(run)
    result["candidates"][0]["idea"] = {**run["input"]["idea"], "title": "Different candidate"}
    with pytest.raises(HTTPException) as error:
        store.call("PUT", f"/runs/{created['run_id']}", body, {"user_id": run["user_id"]})
    assert error.value.status_code == 422
    result["candidates"][0]["idea"] = run["input"]["idea"]
    completed = store.call("PUT", f"/runs/{created['run_id']}", body, {"user_id": run["user_id"]})
    assert completed["discovery"]["candidates"][0]["validation_run_id"] == run["run_id"]
    assert completed["result"] is None


def test_validate_run_cannot_publish_discovery_payload(tmp_path: Path) -> None:
    _, run, store, _, _ = system(tmp_path)
    store.call(
        "PUT",
        f"/runs/{run['run_id']}",
        {"status": "RUNNING", "expected_status": "QUEUED"},
        {"user_id": run["user_id"]},
    )
    with pytest.raises(HTTPException) as error:
        store.call(
            "PUT",
            f"/runs/{run['run_id']}",
            {
                "status": "SUCCEEDED",
                "expected_status": "RUNNING",
                "discovery": {
                    "candidates": [],
                    "evidence": [],
                    "debate_rounds": 0,
                    "missing": ["Missing evidence"],
                },
            },
            {"user_id": run["user_id"]},
        )
    assert error.value.status_code == 422


def test_discovery_rejects_unknown_evidence_and_premature_final_result() -> None:
    value = request()
    with pytest.raises(ValidationError):
        DiscoveryResult.model_validate(
            {
                "candidates": [
                    {
                        "idea": value.idea.model_dump(),
                        "gap_evidence_ids": ["invented"],
                        "rationale": "An unsupported fixture proposal",
                        "validation_run_id": "child",
                    }
                ],
                "evidence": [e.model_dump() for e in value.evidence],
                "debate_rounds": 1,
            }
        )
    with pytest.raises(ValidationError):
        RunUpdate.model_validate(
            {
                "status": "RUNNING",
                "expected_status": "QUEUED",
                "discovery": {
                    "candidates": [],
                    "evidence": [],
                    "debate_rounds": 0,
                    "missing": ["No evidence"],
                },
            }
        )


@pytest.mark.parametrize("different_profile", [False, True])
def test_candidate_cannot_link_foreign_owner_or_profile(tmp_path: Path, different_profile: bool) -> None:
    _, run, store, kb, _ = system(tmp_path)
    created = parent(store, run)
    owner = run["user_id"]
    if not different_profile:
        owner = store.call(
            "POST",
            "/auth/register",
            {
                "email": "foreign@example.invalid",
                "password": "fixture-password-1234",
            },
        )["user"]["id"]
    profile = store.call(
        "PUT",
        f"/profiles/{owner}",
        {k: v for k, v in run["input"]["profile"].items() if k not in ("user_id", "version")},
    )
    child = store.call("POST", "/runs", {"user_id": owner, "profile": profile, "idea": run["input"]["idea"]})
    store.call(
        "PUT",
        f"/runs/{child['run_id']}",
        {"status": "FAILED", "expected_status": "QUEUED"},
        {"user_id": owner},
    )
    with pytest.raises(HTTPException) as error:
        store.call(
            "PUT",
            f"/runs/{created['run_id']}",
            {
                "status": "SUCCEEDED",
                "expected_status": "RUNNING",
                "discovery": {
                    "candidates": [
                        {
                            "idea": run["input"]["idea"],
                            "gap_evidence_ids": [kb.evidence[0].evidence_id],
                            "rationale": "A fixture proposal with an invalid child link",
                            "validation_run_id": child["run_id"],
                        }
                    ],
                    "evidence": [e.model_dump(mode="json") for e in kb.evidence],
                    "debate_rounds": 1,
                },
            },
            {"user_id": run["user_id"]},
        )
    assert error.value.status_code == 422
