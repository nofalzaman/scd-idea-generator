"""Versioned chunks, dense/BM25 fusion and transparent feature reranking."""

import hashlib
import json
import math
import threading
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import numpy as np
from sqlalchemy import JSON, Column, MetaData, String, Table, Text, create_engine, delete, insert, select
from sqlalchemy.engine import make_url

from shared.contracts import Evidence, IdeaCard
from shared.text import tokens


class Embedder(Protocol):
    version: str

    def embed(self, texts: list[str], query: bool = False) -> list[list[float]]: ...


def canonical_url(url: str) -> str:
    value = urlsplit(url)
    path = value.path.rstrip("/")
    if (value.hostname or "").removeprefix("www.") == "github.com":
        path = path.lower()
    query = urlencode(sorted((k, v) for k, v in parse_qsl(value.query) if not k.startswith("utm_")))
    return urlunsplit(("https", value.netloc.lower().removeprefix("www."), path, query, ""))


def chunks(text: str, size: int = 220, overlap: int = 40) -> list[str]:
    if size <= overlap or overlap < 0:
        raise ValueError("Chunk size must exceed nonnegative overlap")
    words = text.split()
    word_chunks = [
        " ".join(words[start : start + size])
        for start in range(0, len(words), size - overlap)
        if start == 0 or len(words[start:]) > overlap
    ]
    return list(
        dict.fromkeys(
            part[start : start + 10000] for part in word_chunks for start in range(0, len(part), 10000)
        )
    )


metadata = MetaData()
cards = Table(
    "kb_cards",
    metadata,
    Column("id", String(300), primary_key=True),
    Column("canonical", Text, nullable=False),
    Column("digest", String(64), nullable=False),
    Column("body", JSON, nullable=False),
)
passages = Table(
    "kb_chunks",
    metadata,
    Column("id", String(400), primary_key=True),
    Column("card_id", String(300), nullable=False),
    Column("text", Text, nullable=False),
    Column("vector", JSON, nullable=False),
)
state = Table(
    "kb_state", metadata, Column("key", String(80), primary_key=True), Column("body", JSON, nullable=False)
)


class Index:
    def __init__(self, database_url: str, embedder: Embedder) -> None:
        parsed = make_url(database_url)
        if parsed.get_backend_name() == "sqlite" and parsed.database and parsed.database != ":memory:":
            Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(database_url)
        metadata.create_all(self.engine)
        self.embedder = embedder
        self.lock = threading.RLock()
        self.ingest_lock = threading.Lock()

    def snapshot(self) -> dict[str, Any]:
        with self.engine.connect() as db:
            row = db.execute(select(state.c.body).where(state.c.key == "snapshot")).scalar_one_or_none()
        return row or {"ready": False, "cards": 0, "sources": {}, "snapshot": None}

    def ingest(self, incoming: list[IdeaCard]) -> dict[str, Any]:
        with self.ingest_lock:
            return self._ingest(incoming)

    def _ingest(self, incoming: list[IdeaCard]) -> dict[str, Any]:
        if not incoming or any(card.synthetic for card in incoming):
            raise ValueError("A real index requires nonempty, non-synthetic source cards")
        by_id: dict[str, IdeaCard] = {}
        for card in incoming:
            if not tokens(card.text):
                raise ValueError("Source card has no readable words")
            if card.id in by_id and card.model_dump() != by_id[card.id].model_dump():
                raise ValueError("Conflicting source records share an ID")
            by_id[card.id] = card
        unique, dropped = [], []
        seen_urls: dict[str, str] = {}
        seen_text: dict[str, str] = {}
        for card in sorted(by_id.values(), key=lambda c: c.id):
            url = canonical_url(str(card.url))
            digest = hashlib.sha256(" ".join(tokens(card.text)).encode()).hexdigest()
            duplicate = seen_urls.get(url) or seen_text.get(digest)
            if duplicate:
                dropped.append({"id": card.id, "duplicate_of": duplicate, "reason": "canonical URL or text"})
                continue
            seen_urls[url], seen_text[digest] = card.id, card.id
            unique.append((card, url, digest))
        # Embed before the transaction; a failed batch leaves the previous index intact.
        pieces = [(card, url, digest, text) for card, url, digest in unique for text in chunks(card.text)]
        cached: dict[str, list[float]] = {}
        if self.snapshot().get("embedding") == self.embedder.version:
            with self.engine.connect() as db:
                cached = {
                    row.text: row.vector for row in db.execute(select(passages.c.text, passages.c.vector))
                }
        needed = list(dict.fromkeys(piece[3] for piece in pieces if piece[3] not in cached))
        if needed:
            fresh = self.embedder.embed(needed)
            if len(fresh) != len(needed):
                raise ValueError("Embedding batch count is malformed")
            cached.update(zip(needed, fresh, strict=True))
        vectors = np.asarray([cached[piece[3]] for piece in pieces], dtype=np.float32)
        if vectors.ndim != 2 or vectors.shape[0] != len(pieces) or not np.isfinite(vectors).all():
            raise ValueError("Embedding batch is malformed")
        norms = np.linalg.norm(vectors, axis=1)
        if np.any(norms <= 0):
            raise ValueError("Embedding batch has zero vectors")
        vectors = vectors / norms[:, None]
        fingerprint = hashlib.sha256(
            json.dumps(
                {
                    "cards": [card.model_dump(mode="json") for card, _, _ in unique],
                    "embedding": self.embedder.version,
                    "chunk_words": 220,
                    "overlap": 40,
                    "chunk_max_chars": 10000,
                    "retrieval_version": "hybrid-bm25-bge-rrf-feature@v1",
                },
                sort_keys=True,
            ).encode()
        ).hexdigest()
        report = {
            "ready": True,
            "snapshot": fingerprint,
            "cards": len(unique),
            "chunks": len(pieces),
            "sources": dict(Counter(card.source for card, _, _ in unique)),
            "dropped": dropped,
            "embedding": self.embedder.version,
            "built_at": datetime.now(UTC).isoformat(),
            "synthetic": False,
            "dimensions": int(vectors.shape[1]),
            "chunks_embedded": len(needed),
        }
        with self.lock, self.engine.begin() as db:
            db.execute(delete(passages))
            db.execute(delete(cards))
            db.execute(delete(state))
            db.execute(
                insert(cards),
                [
                    {"id": c.id, "canonical": url, "digest": digest, "body": c.model_dump(mode="json")}
                    for c, url, digest in unique
                ],
            )
            db.execute(
                insert(passages),
                [
                    {
                        "id": f"{piece[0].id}#{hashlib.sha256(piece[3].encode()).hexdigest()[:16]}",
                        "card_id": piece[0].id,
                        "text": piece[3],
                        "vector": vectors[i].tolist(),
                    }
                    for i, piece in enumerate(pieces)
                ],
            )
            db.execute(insert(state), {"key": "snapshot", "body": report})
        return report

    def catalog(self) -> list[dict[str, Any]]:
        with self.engine.connect() as db:
            return [dict(row) for row in db.execute(select(cards.c.body)).scalars()]

    def assign_niches(self, assignment: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            snapshot = self.snapshot()
            if assignment["snapshot"] != snapshot["snapshot"]:
                raise ValueError("Niche map targets a different snapshot")
            ids = [identifier for niche in assignment["niches"] for identifier in niche["card_ids"]]
            known = {card["id"] for card in self.catalog()}
            if set(ids) != known or len(ids) != len(known):
                raise ValueError("Niche map must assign every source card exactly once")
            if len({n["id"] for n in assignment["niches"]}) != len(assignment["niches"]):
                raise ValueError("Repeated niche IDs")
            with self.engine.begin() as db:
                db.execute(delete(state).where(state.c.key == "niche-map"))
                db.execute(insert(state), {"key": "niche-map", "body": assignment})
            return {"assigned_cards": len(known), "snapshot": snapshot["snapshot"]}

    def analysis_input(self) -> dict[str, Any]:
        with self.lock:
            snapshot = self.snapshot()
            if not snapshot["ready"] or snapshot.get("embedding") != self.embedder.version:
                raise ValueError("Index unavailable or embedding version mismatch")
            with self.engine.connect() as db:
                grouped: dict[str, list[list[float]]] = {}
                for row in db.execute(select(passages.c.card_id, passages.c.vector)):
                    grouped.setdefault(row.card_id, []).append(row.vector)
                result = []
                for body in self.catalog():
                    vector = np.mean(grouped[body["id"]], axis=0)
                    vector /= np.linalg.norm(vector)
                    result.append({"card": body, "vector": vector.tolist()})
            return {"snapshot": snapshot, "cards": result}

    def _search(
        self,
        question: str,
        limit: int = 5,
        source: str | None = None,
        tag: str | None = None,
        max_age_days: int | None = None,
        published_after: date | None = None,
        published_before: date | None = None,
        niche: str | None = None,
    ) -> dict[str, Any]:
        snapshot = self.snapshot()
        if not snapshot["ready"] or snapshot["embedding"] != self.embedder.version:
            raise ValueError("Index unavailable or embedding version mismatch")
        if not tokens(question) or not 1 <= limit <= 30:
            raise ValueError("Use a nonempty query and a limit from 1 to 30")
        with self.engine.connect() as db:
            rows = list(
                db.execute(
                    select(passages.c.id, passages.c.text, passages.c.vector, cards.c.body).join(
                        cards, passages.c.card_id == cards.c.id
                    )
                ).mappings()
            )
        cutoff = datetime.now(UTC) - timedelta(days=max_age_days) if max_age_days is not None else None
        niche_ids = None
        if niche:
            with self.engine.connect() as db:
                assignment = db.execute(
                    select(state.c.body).where(state.c.key == "niche-map")
                ).scalar_one_or_none()
            if not assignment or assignment["snapshot"] != snapshot["snapshot"]:
                raise ValueError("Niche map is unavailable for this snapshot")
            group = next((entry for entry in assignment["niches"] if entry["id"] == niche), None)
            if not group:
                raise ValueError("Unknown niche")
            niche_ids = set(group["card_ids"])
        rows = [
            row
            for row in rows
            if (not source or row["body"]["source"] == source)
            and (not tag or tag in row["body"]["niche_tags"])
            and (not cutoff or datetime.fromisoformat(row["body"]["fetched_at"]) >= cutoff)
            and (niche_ids is None or row["body"]["id"] in niche_ids)
            and (
                not published_after
                or (
                    row["body"]["published_at"]
                    and datetime.fromisoformat(row["body"]["published_at"]).date() >= published_after
                )
            )
            and (
                not published_before
                or (
                    row["body"]["published_at"]
                    and datetime.fromisoformat(row["body"]["published_at"]).date() <= published_before
                )
            )
        ]
        if not rows:
            return {"snapshot": snapshot["snapshot"], "evidence": [], "ranks": []}
        query_vector = np.asarray(self.embedder.embed([question], query=True)[0], dtype=np.float32)
        if query_vector.shape != (snapshot["dimensions"],) or not np.isfinite(query_vector).all():
            raise ValueError("Query embedding is malformed")
        norm = np.linalg.norm(query_vector)
        if norm <= 0:
            raise ValueError("Query embedding has zero norm")
        dense = np.asarray([row["vector"] for row in rows]) @ (query_vector / norm)
        documents = [Counter(tokens(row["text"])) for row in rows]
        lengths = [sum(doc.values()) for doc in documents]
        average = sum(lengths) / len(lengths)
        terms = set(tokens(question))
        bm25 = np.zeros(len(rows))
        for term in terms:
            frequency = sum(term in doc for doc in documents)
            idf = math.log(1 + (len(rows) - frequency + 0.5) / (frequency + 0.5))
            for i, doc in enumerate(documents):
                tf = doc[term]
                bm25[i] += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * lengths[i] / average))
        fusion = np.zeros(len(rows))
        for scores in (dense, bm25):
            for rank, index in enumerate(np.argsort(-scores, kind="stable")):
                fusion[index] += 1 / (60 + rank + 1)
        candidates = np.argsort(-fusion, kind="stable")[: max(30, limit)]
        reranked = []
        for index in candidates:
            coverage = len(terms.intersection(documents[index])) / max(1, len(terms))
            score = 0.6 * fusion[index] / (2 / 61) + 0.3 * max(0, float(dense[index])) + 0.1 * coverage
            reranked.append((score, int(index)))
        reranked.sort(key=lambda value: (-value[0], rows[value[1]]["id"]))
        evidence, ranks, selected_cards = [], [], set()
        for score, index in reranked:
            row, body = rows[index], rows[index]["body"]
            if body["id"] in selected_cards:
                continue
            selected_cards.add(body["id"])
            evidence.append(
                Evidence(
                    evidence_id=row["id"],
                    card_id=body["id"],
                    quote=row["text"],
                    source=body["source"],
                    url=body["url"],
                    retrieved_at=datetime.now(UTC),
                    independent_source=body["independent_source"],
                    synthetic=False,
                ).model_dump(mode="json")
            )
            ranks.append(
                {
                    "evidence_id": row["id"],
                    "dense_cosine": float(dense[index]),
                    "bm25": float(bm25[index]),
                    "fusion": float(fusion[index]),
                    "reranked": score,
                }
            )
            if len(evidence) == limit:
                break
        return {
            "snapshot": snapshot["snapshot"],
            "evidence": evidence,
            "ranks": ranks,
            "reranker": "rrf-dense-query-coverage@v1",
        }

    def search(
        self,
        question: str,
        limit: int = 5,
        source: str | None = None,
        tag: str | None = None,
        max_age_days: int | None = None,
        published_after: date | None = None,
        published_before: date | None = None,
        niche: str | None = None,
    ) -> dict[str, Any]:
        with self.lock:
            return self._search(
                question, limit, source, tag, max_age_days, published_after, published_before, niche
            )
