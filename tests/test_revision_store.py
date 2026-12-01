"""Native ownership/immutability checks with labelled worked-example scoring fixtures."""

import json
from pathlib import Path

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import update

from services.store.models import RunRecord
from shared.contracts import VerdictInput
from shared.revisions import WhatIfInput
from tests.test_real_validation import system


def completed(tmp_path: Path):
    flow, run, store, kb, agents = system(tmp_path)
    fixture = json.loads(
        (Path(__file__).parents[1] / "data/fixtures/worked-example.json").read_text(encoding="utf-8")
    )
    fixture.update(
        idea_id=run["idea_id"], version=run["version"], run_id=run["run_id"], profile=run["input"]["profile"]
    )
    fixture["facts"]["estimated_hours"] = run["input"]["idea"]["estimated_hours"]
    scored = VerdictInput.model_validate(fixture)
    verdict = flow.verdict.call("POST", "/verdict", scored.model_dump(mode="json"))
    snapshot = {
        "idea": run["input"]["idea"],
        "input": scored.model_dump(mode="json"),
        "original_scores": [s.model_dump(mode="json") for s in scored.scores],
    }
    store.call(
        "PUT",
        f"/runs/{run['run_id']}",
        {"status": "RUNNING", "expected_status": "QUEUED"},
        {"user_id": run["user_id"]},
    )
    completion = {
        "status": "SUCCEEDED",
        "expected_status": "RUNNING",
        "result": verdict,
        "evaluation": snapshot,
    }
    store.call("PUT", f"/runs/{run['run_id']}", completion, {"user_id": run["user_id"]})
    return run, store, completion


def revision(run, action="whatif"):
    payload = {
        **run["input"],
        "idea_id": run["idea_id"],
        "request_id": "revision-key-123",
        "origin": {"action": action, "base_run_id": run["run_id"]},
    }
    if action == "challenge":
        payload["origin"]["challenge"] = {
            "dimension": "demand_pain",
            "objection": "The cited premise is not supported.",
            "evidence_ids": ["e1"],
        }
    return payload


def test_saved_scoring_inputs_are_owner_scoped_and_immutable(tmp_path: Path) -> None:
    run, store, completion = completed(tmp_path)
    recorded = store.call("GET", f"/runs/{run['run_id']}/evaluation", params={"user_id": run["user_id"]})
    assert recorded["input"] == completion["evaluation"]["input"]
    with pytest.raises(HTTPException):
        store.call("GET", f"/runs/{run['run_id']}/evaluation", params={"user_id": "other"})
    completion["evaluation"]["original_scores"][0]["reason"] = "A changed historical reason"
    with pytest.raises(HTTPException, match="snapshot"):
        store.call("PUT", f"/runs/{run['run_id']}", completion, {"user_id": run["user_id"]})


def test_whatif_creates_version_two_and_retries_do_not_create_version_three(tmp_path: Path) -> None:
    run, store, completion = completed(tmp_path)
    payload = revision(run)
    payload["idea"] = {**payload["idea"], "estimated_hours": 12}
    first = store.call("POST", "/runs", payload)
    repeat = store.call("POST", "/runs", payload)
    assert first["run_id"] == repeat["run_id"] and first["version"] == 2
    original = store.call("GET", f"/runs/{run['run_id']}", params={"user_id": run["user_id"]})
    assert original["result"] == completion["result"] and original["input"]["idea"]["estimated_hours"] == 20


@pytest.mark.parametrize("case", ["owner", "profile", "evidence"])
def test_challenge_rejects_foreign_owner_profile_changes_and_unknown_sources(
    tmp_path: Path, case: str
) -> None:
    run, store, completion = completed(tmp_path)
    payload = revision(run, "challenge")
    payload["origin"]["challenge"]["evidence_ids"] = [
        completion["evaluation"]["input"]["evidence"][0]["evidence_id"]
    ]
    if case == "owner":
        payload["user_id"] = "other"
        payload["profile"] = {**payload["profile"], "user_id": "other"}
    if case == "profile":
        payload["profile"] = {**payload["profile"], "version": 999}
    if case == "evidence":
        payload["origin"]["challenge"]["evidence_ids"] = ["invented"]
    with pytest.raises(HTTPException):
        store.call("POST", "/runs", payload)


def test_optional_contract_upgrade_preserves_old_idempotency_payloads(tmp_path: Path) -> None:
    flow, run, store, kb, agents = system(tmp_path)
    payload = {**run["input"], "request_id": "legacy-retry-key"}
    first = store.call("POST", "/runs", payload)
    old_input = {k: v for k, v in first["input"].items() if k != "origin"}
    with store.client.app.state.database.sessions.begin() as db:
        db.execute(update(RunRecord).where(RunRecord.id == first["run_id"]).values(input=old_input))
    assert store.call("POST", "/runs", payload)["run_id"] == first["run_id"]


def test_public_whatif_does_not_accept_browser_supplied_scores() -> None:
    with pytest.raises(ValidationError):
        WhatIfInput.model_validate(
            {
                "base_run_id": "run_" + "a" * 32,
                "idea": {"title": "Project", "text": "A scoped project idea"},
                "scores": [{"dimension": "risk", "score": 5}],
            }
        )


@pytest.mark.parametrize("identifier", ["../profiles/other", "run_foo", "run_/../auth/session"])
def test_revision_source_ids_cannot_be_service_paths(identifier: str) -> None:
    with pytest.raises(ValidationError, match="pattern"):
        WhatIfInput.model_validate(
            {"base_run_id": identifier, "idea": {"title": "Project", "text": "A scoped project idea"}}
        )
