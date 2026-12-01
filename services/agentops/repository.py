"""An independent M13 table; does not alter the M2 Alembic schema/version."""

from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import JSON, Column, Integer, MetaData, String, Table, create_engine, insert, select, text
from sqlalchemy.exc import IntegrityError

from services.agentops.records import TraceRecord, sanitized

metadata = MetaData()
records = Table(
    "agentops_trace_v1",
    metadata,
    Column("user_id", String(60), primary_key=True),
    Column("run_id", String(100), primary_key=True),
    Column("step_id", Integer, primary_key=True),
    Column("body", JSON, nullable=False),
)


class TraceStore:
    def __init__(self, url: str):
        if url.startswith("sqlite:///") and url != "sqlite:///:memory:":
            Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(url, pool_pre_ping=True)
        metadata.create_all(self.engine)

    def ready(self) -> bool:
        try:
            with self.engine.connect() as db:
                db.execute(select(records.c.step_id).limit(1))
                db.execute(text("select 1"))
            return True
        except Exception:
            return False

    def append(self, value: TraceRecord) -> TraceRecord:
        safe = sanitized(value)
        body = safe.model_dump(mode="json")
        try:
            with self.engine.begin() as db:
                db.execute(
                    insert(records).values(
                        user_id=safe.user_id, run_id=safe.run_id, step_id=safe.step_id, body=body
                    )
                )
        except IntegrityError:
            with self.engine.connect() as db:
                old = db.execute(
                    select(records.c.body).where(
                        records.c.user_id == safe.user_id,
                        records.c.run_id == safe.run_id,
                        records.c.step_id == safe.step_id,
                    )
                ).scalar_one()
            # A delivery retry can obtain a fresh timestamp; first persisted observation wins.
            if {k: v for k, v in old.items() if k != "ts"} != {k: v for k, v in body.items() if k != "ts"}:
                raise HTTPException(409, "Trace step is immutable") from None
            return TraceRecord.model_validate(old)
        return safe

    def page(self, user_id: str, run_id: str, after: int = 0, limit: int = 100) -> dict[str, Any]:
        with self.engine.connect() as db:
            rows = list(
                db.execute(
                    select(records.c.body)
                    .where(
                        records.c.user_id == user_id, records.c.run_id == run_id, records.c.step_id > after
                    )
                    .order_by(records.c.step_id)
                    .limit(limit + 1)
                ).scalars()
            )
        page = rows[:limit]
        return {"records": page, "next_after": page[-1]["step_id"] if len(rows) > limit else None}

    def observations(self, user_id: str) -> tuple[list[TraceRecord], bool]:
        with self.engine.connect() as db:
            rows = list(
                db.execute(
                    select(records.c.body)
                    .where(records.c.user_id == user_id)
                    .order_by(records.c.run_id, records.c.step_id)
                    .limit(10001)
                ).scalars()
            )
        return [TraceRecord.model_validate(r) for r in rows[:10000]], len(rows) > 10000


def metrics(rows: list[TraceRecord], truncated: bool = False) -> dict[str, Any]:
    calls = [r for r in rows if r.kind in ("tool_call", "llm_call")]
    cache = [r.cache_hit for r in rows if r.cache_hit is not None]
    costs = [r.cost_usd for r in calls if r.cost_usd is not None]
    agents: dict[str, Any] = {}
    for name in sorted({r.agent for r in calls}):
        measured = sorted(r.latency_ms for r in calls if r.agent == name and r.latency_ms is not None)
        agents[name] = {
            "observed_calls": sum(r.agent == name for r in calls),
            "latency_measurements": len(measured),
            "mean_latency_ms": sum(measured) / len(measured) if measured else None,
            "p95_latency_ms": measured[max(0, (95 * len(measured) + 99) // 100 - 1)] if measured else None,
        }
    return {
        "scope": "Stored observations, not a peak/load benchmark; cost charged only on call records",
        "truncated": truncated,
        "records": len(rows),
        "runs": len({r.run_id for r in rows}),
        "calls": len(calls),
        "cost_measurements": len(costs),
        "observed_cost_usd": sum(costs) if costs else None,
        "cache_lookups": len(cache),
        "cache_hit_rate": sum(cache) / len(cache) if cache else None,
        "fallbacks_used": sum(r.fallback == "used" for r in calls),
        "fallback_unavailable": sum(r.fallback == "unavailable" for r in calls),
        "approval_requests": sum(r.approval == "requested" for r in rows),
        "approvals": sum(r.approval == "approved" for r in rows),
        "declines": sum(r.approval == "declined" for r in rows),
        "blocked_injections": sum(r.injection_blocked is True for r in rows),
        "agents": agents,
    }
