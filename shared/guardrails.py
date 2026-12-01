"""Conservative extractive attribution. This does not certify real-world truth."""

from pydantic import Field

from shared.contracts import Contract, Evidence


class Support(Contract):
    evidence_id: str
    quote: str = Field(min_length=12, max_length=1200)


def check_support(support: list[Support], ids: list[str], evidence: list[Evidence]) -> bool:
    known = {e.evidence_id: e.quote for e in evidence}
    return bool(
        ids
        and len(ids) == len(set(ids))
        and support
        and {s.evidence_id for s in support} == set(ids)
        and all(s.evidence_id in known and s.quote in known[s.evidence_id] for s in support)
    )
