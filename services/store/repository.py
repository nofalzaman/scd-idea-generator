"""Transactions and ownership checks for M2, independent of HTTP routing."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from services.store.database import Database
from services.store.models import (
    EvaluationRecord,
    EventRecord,
    IdeaRecord,
    IdeaVersion,
    ProfileRecord,
    RunRecord,
    SessionRecord,
    User,
)
from shared.application import TERMINAL, RunCreate, RunUpdate
from shared.contracts import Profile, ProfileInput, RunEvent
from shared.revisions import ScoredEvaluation


def identifier(prefix: str) -> str:
    return prefix + "_" + uuid.uuid4().hex


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Repository:
    def __init__(self, database: Database):
        self.database = database

    def user_by_email(self, email: str) -> User | None:
        with self.database.sessions() as db:
            return db.scalar(select(User).where(User.email == email))

    def register(self, email: str, password_hash: str) -> dict[str, str]:
        user = User(id=identifier("user"), email=email, password_hash=password_hash)
        try:
            with self.database.sessions.begin() as db:
                db.add(user)
        except IntegrityError as error:
            raise HTTPException(409, "Account already exists") from error
        return {"id": user.id, "email": user.email}

    def session(self, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        with self.database.sessions.begin() as db:
            db.add(
                SessionRecord(
                    token_hash=token_hash(token),
                    user_id=user_id,
                    expires_at=datetime.now(UTC) + timedelta(days=1),
                )
            )
        return token

    def authenticate(self, token: str) -> dict[str, str]:
        with self.database.sessions() as db:
            user = db.scalar(
                select(User)
                .join(SessionRecord)
                .where(
                    SessionRecord.token_hash == token_hash(token),
                    SessionRecord.expires_at > datetime.now(UTC),
                )
            )
            if user is None:
                raise HTTPException(401, "Session expired or invalid")
            return {"id": user.id, "email": user.email}

    def logout(self, token: str) -> None:
        with self.database.sessions.begin() as db:
            db.execute(delete(SessionRecord).where(SessionRecord.token_hash == token_hash(token)))

    def profile(self, user_id: str) -> Profile:
        with self.database.sessions() as db:
            record = db.get(ProfileRecord, user_id)
            if record is None:
                raise HTTPException(404, "Save a profile first")
            return Profile.model_validate({**record.data, "user_id": user_id, "version": record.version})

    def save_profile(self, user_id: str, profile: ProfileInput) -> Profile:
        with self.database.sessions.begin() as db:
            if db.get(User, user_id) is None:
                raise HTTPException(404, "Account not found")
            record = db.get(ProfileRecord, user_id)
            if record is None:
                db.add(ProfileRecord(user_id=user_id, data=profile.model_dump(mode="json"), version=1))
            else:
                db.execute(
                    update(ProfileRecord)
                    .where(ProfileRecord.user_id == user_id)
                    .values(data=profile.model_dump(mode="json"), version=ProfileRecord.version + 1)
                )
        return self.profile(user_id)

    def create_run(self, value: RunCreate) -> dict[str, Any]:
        # PostgreSQL stores at most 60 characters: four prefix + 56 SHA hex characters.
        # Keep full SHA-256 for session-token hashing; only the public run identifier is bounded.
        legacy_id = "run_" + token_hash(value.user_id + ":" + value.request_id) if value.request_id else None
        run_id = identifier("run") if legacy_id is None else legacy_id[:60]
        payload = value.model_dump(mode="json")
        with self.database.sessions.begin() as db:
            previous = db.get(RunRecord, run_id)
            if previous is None and legacy_id:
                # Older native SQLite stores may contain IDs PostgreSQL never accepted.
                previous = db.get(RunRecord, legacy_id)
            if previous is not None:
                if (
                    previous.user_id != value.user_id
                    or RunCreate.model_validate(previous.input).model_dump(mode="json") != payload
                ):
                    raise HTTPException(409, "Idempotency key reused with different input")
                return self._run(previous)
            if db.get(User, value.user_id) is None:
                raise HTTPException(404, "Account not found")
            if value.origin:
                base = db.get(RunRecord, value.origin.base_run_id)
                if (
                    base is None
                    or base.user_id != value.user_id
                    or base.idea_id != value.idea_id
                    or base.status != "SUCCEEDED"
                    or base.result is None
                    or base.input["kind"] != "validate"
                ):
                    raise HTTPException(
                        409, "Revision requires a completed, owned Validate run for this idea"
                    )
                if value.origin.action == "challenge":
                    recorded = db.get(EvaluationRecord, base.id)
                    if recorded is None:
                        raise HTTPException(
                            409, "Revalidate this older run before challenging its scoring inputs"
                        )
                    snapshot = ScoredEvaluation.model_validate(recorded.data)
                    if (
                        value.profile.model_dump(mode="json") != base.input["profile"]
                        or value.idea != snapshot.idea
                    ):
                        raise HTTPException(422, "Challenge must preserve the original idea/profile snapshot")
                    assert value.origin.challenge is not None
                    if not set(value.origin.challenge.evidence_ids) <= {
                        e.evidence_id for e in snapshot.input.evidence
                    }:
                        raise HTTPException(422, "Challenge references unknown evidence")
            if value.idea_id:
                idea = db.scalar(
                    select(IdeaRecord)
                    .where(IdeaRecord.id == value.idea_id, IdeaRecord.user_id == value.user_id)
                    .with_for_update()
                )
                if idea is None:
                    raise HTTPException(404, "Idea not found")
                version = (
                    db.scalar(select(func.max(IdeaVersion.version)).where(IdeaVersion.idea_id == idea.id))
                    or 0
                ) + 1
            else:
                idea = IdeaRecord(
                    id=identifier("idea"),
                    user_id=value.user_id,
                    title=value.idea.title,
                    source="own" if value.kind == "validate" else "generated",
                )
                db.add(idea)
                db.flush()
                version = 1
            db.add(IdeaVersion(idea_id=idea.id, version=version, input=payload))
            record = RunRecord(
                id=run_id,
                user_id=value.user_id,
                idea_id=idea.id,
                version=version,
                input=payload,
                status="QUEUED",
                next_sequence=0,
            )
            db.add(record)
            db.flush()
            result = self._run(record)
        return result

    @staticmethod
    def _run(record: RunRecord) -> dict[str, Any]:
        return {
            "id": record.id,
            "run_id": record.id,
            "user_id": record.user_id,
            "idea_id": record.idea_id,
            "version": record.version,
            "status": record.status,
            "input": record.input,
            "result": record.result,
            "discovery": record.discovery,
            "error": record.error,
            "pending": record.pending,
            "created_at": record.created_at.replace(tzinfo=UTC).isoformat(),
        }

    def run(self, user_id: str, run_id: str) -> dict[str, Any]:
        with self.database.sessions() as db:
            record = db.scalar(select(RunRecord).where(RunRecord.id == run_id, RunRecord.user_id == user_id))
            if record is None:
                raise HTTPException(404, "Run not found")
            return self._run(record)

    def update_run(self, user_id: str, run_id: str, value: RunUpdate) -> dict[str, Any]:
        transitions = {
            "QUEUED": {"RUNNING", "FAILED", "CANCELLED"},
            "RUNNING": {"WAITING_CLARIFICATION", "WAITING_APPROVAL", *TERMINAL},
            "WAITING_CLARIFICATION": {"RUNNING", "CANCELLED", "TIMED_OUT"},
            "WAITING_APPROVAL": {"RUNNING", "DECLINED", "CANCELLED", "TIMED_OUT"},
        }
        existing = self.run(user_id, run_id)
        result = value.result.model_dump(mode="json") if value.result else None
        discovery = value.discovery.model_dump(mode="json") if value.discovery else None
        evaluation = value.evaluation.model_dump(mode="json") if value.evaluation else None
        if existing["status"] == value.status:
            if (
                existing["result"] != result
                or existing["discovery"] != discovery
                or existing["pending"] != value.pending
                or existing["error"] != value.error
            ):
                raise HTTPException(409, "Repeated transition has different data")
            with self.database.sessions() as db:
                recorded = db.get(EvaluationRecord, run_id)
                if (recorded.data if recorded else None) != evaluation:
                    raise HTTPException(409, "Repeated transition has a different scoring snapshot")
            return existing
        if existing["status"] != value.expected_status or value.status not in transitions.get(
            value.expected_status, set()
        ):
            raise HTTPException(409, "Invalid or stale run transition")
        if value.result and (value.result.idea_id, value.result.version, value.result.run_id) != (
            existing["idea_id"],
            existing["version"],
            run_id,
        ):
            raise HTTPException(422, "Verdict does not belong to this run/version")
        if value.result and existing["input"]["kind"] != "validate":
            raise HTTPException(
                422, "Discover parents publish candidate lists, not a fabricated parent verdict"
            )
        if value.discovery and existing["input"]["kind"] != "discover":
            raise HTTPException(422, "Validate runs publish a verdict, not a discovery result")
        if value.evaluation:
            assert value.result is not None
            scored = value.evaluation.input
            if (
                (scored.idea_id, scored.version, scored.run_id)
                != (existing["idea_id"], existing["version"], run_id)
                or scored.profile.model_dump(mode="json") != existing["input"]["profile"]
                or scored.scores != value.result.scores
                or scored.evidence != value.result.evidence
            ):
                raise HTTPException(422, "Scoring snapshot does not match the completed verdict")
            original = existing["input"]["idea"]
            if any(
                getattr(value.evaluation.idea, field) != original[field]
                for field in ("title", "text", "niche")
            ):
                raise HTTPException(422, "Effective idea may only add customer/effort clarifications")
        with self.database.sessions.begin() as db:
            if value.discovery:
                for candidate in value.discovery.candidates:
                    child = db.get(RunRecord, candidate.validation_run_id)
                    if (
                        child is None
                        or child.user_id != user_id
                        or child.id == run_id
                        or child.input["kind"] != "validate"
                        or child.status not in TERMINAL
                        or child.input["profile"] != existing["input"]["profile"]
                        or child.input["idea"] != candidate.idea.model_dump(mode="json")
                    ):
                        raise HTTPException(
                            422, "Candidate validation must match this owner, idea and profile"
                        )
            changed = db.scalar(
                update(RunRecord)
                .where(
                    RunRecord.id == run_id,
                    RunRecord.user_id == user_id,
                    RunRecord.status == value.expected_status,
                )
                .values(
                    status=value.status,
                    result=result,
                    discovery=discovery,
                    pending=value.pending,
                    error=value.error,
                )
                .returning(RunRecord.id)
            )
            if changed is None:
                raise HTTPException(409, "Run changed concurrently")
            if evaluation is not None:
                db.add(EvaluationRecord(run_id=run_id, data=evaluation))
            if value.result:
                db.execute(
                    update(IdeaVersion)
                    .where(
                        IdeaVersion.idea_id == existing["idea_id"], IdeaVersion.version == existing["version"]
                    )
                    .values(verdict=result)
                )
        return self.run(user_id, run_id)

    def append_event(self, user_id: str, run_id: str, payload: dict[str, Any]) -> RunEvent:
        with self.database.sessions.begin() as db:
            sequence = db.scalar(
                update(RunRecord)
                .where(RunRecord.id == run_id, RunRecord.user_id == user_id)
                .values(next_sequence=RunRecord.next_sequence + 1)
                .returning(RunRecord.next_sequence)
            )
            if sequence is None:
                raise HTTPException(404, "Run not found")
            event = RunEvent.model_validate({**payload, "run_id": run_id, "sequence": sequence})
            db.add(EventRecord(run_id=run_id, sequence=sequence, data=event.model_dump(mode="json")))
        return event

    def events(self, user_id: str, run_id: str, after: int) -> list[dict[str, Any]]:
        self.run(user_id, run_id)
        with self.database.sessions() as db:
            return [
                r.data
                for r in db.scalars(
                    select(EventRecord)
                    .where(EventRecord.run_id == run_id, EventRecord.sequence > after)
                    .order_by(EventRecord.sequence)
                    .limit(200)
                )
            ]

    def ideas(self, user_id: str) -> list[dict[str, Any]]:
        with self.database.sessions() as db:
            return [
                {"id": r.id, "title": r.title, "source": r.source}
                for r in db.scalars(
                    select(IdeaRecord)
                    .where(IdeaRecord.user_id == user_id)
                    .order_by(IdeaRecord.created_at.desc())
                    .limit(100)
                )
            ]

    def versions(self, user_id: str, idea_id: str) -> list[dict[str, Any]]:
        with self.database.sessions() as db:
            idea = db.scalar(
                select(IdeaRecord).where(IdeaRecord.id == idea_id, IdeaRecord.user_id == user_id)
            )
            if idea is None:
                raise HTTPException(404, "Idea not found")
            return [
                {
                    "idea_id": r.idea_id,
                    "version": r.version,
                    "input": r.input,
                    "verdict": r.verdict,
                    "run_id": db.scalar(
                        select(RunRecord.id).where(
                            RunRecord.idea_id == r.idea_id,
                            RunRecord.version == r.version,
                            RunRecord.user_id == user_id,
                        )
                    ),
                }
                for r in db.scalars(
                    select(IdeaVersion).where(IdeaVersion.idea_id == idea_id).order_by(IdeaVersion.version)
                )
            ]

    def evaluation(self, user_id: str, run_id: str) -> dict[str, Any]:
        self.run(user_id, run_id)
        with self.database.sessions() as db:
            record = db.get(EvaluationRecord, run_id)
            if record is None:
                raise HTTPException(409, "This run has no saved scoring snapshot; revalidate it first")
            return record.data
