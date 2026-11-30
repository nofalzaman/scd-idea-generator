import hashlib
import math
from collections import Counter
from datetime import UTC, datetime
from itertools import combinations
from typing import Any

import numpy as np
from scipy.cluster.vq import kmeans2

from shared.text import tokens

STOP = set(
    (
        "a an and are as at be by can for from has in is it its of on or our that the their this to "
        "use using with you your open source project library framework tool tools based support supports "
        "simple fast new one built build code software application applications"
    ).split()
)

STOP |= {"public", "repository", "repositories", "topics", "github"}
VERSION = "normalized-embedding-kmeans-trend@v2"


def classify_activity(months: dict[str, int], share: float, now: datetime) -> dict[str, Any]:
    serial = now.year * 12 + now.month - 1
    keys = [f"{(serial - offset) // 12:04d}-{(serial - offset) % 12 + 1:02d}" for offset in range(6)]
    recent = sum(months.get(key, 0) for key in keys[:3])
    previous = sum(months.get(key, 0) for key in keys[3:])
    change = (recent - previous) / previous if previous else None
    if recent + previous < 6:
        label = "insufficient_evidence"
    elif recent >= previous * 1.25 and recent - previous >= 3:
        label = "rising"
    elif share >= 0.1 and recent <= previous * 1.1:
        label = "saturated"
    elif previous and recent < previous * 0.75:
        label = "declining"
    else:
        label = "flat"
    return {
        "classification": label,
        "recent_three_month_records": recent,
        "previous_three_month_records": previous,
        "relative_change": change,
        "basis": "Source-cohort activity/density proxy, not a market-growth or saturation finding.",
        "rules_version": "source-cohort@v1",
    }


def analyze(payload: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    rows = sorted(payload["cards"], key=lambda row: row["card"]["id"])
    if not rows or not payload["snapshot"]["ready"]:
        raise ValueError("A populated source snapshot is required")
    vectors = np.asarray([row["vector"] for row in rows], dtype=np.float64)
    if vectors.ndim != 2 or not np.isfinite(vectors).all() or np.any(np.linalg.norm(vectors, axis=1) == 0):
        raise ValueError("Malformed card embeddings")
    vectors /= np.linalg.norm(vectors, axis=1)[:, None]
    count = min(12, max(1, round(math.sqrt(len(rows) / 20))), len(np.unique(vectors, axis=0)))
    if count == 1:
        centers, labels = np.mean(vectors, axis=0)[None, :], np.zeros(len(rows), dtype=int)
    else:
        centers, labels = kmeans2(vectors, count, iter=30, minit="++", seed=42)
    texts = [
        Counter(
            word
            for word in tokens(row["card"]["name"] + " " + row["card"]["summary"])
            if 2 < len(word) <= 48 and word not in STOP and not word.isdigit()
        )
        for row in rows
    ]
    frequencies = Counter(word for text in texts for word in text)
    niches = []
    now = now or datetime.now(UTC)
    for label in sorted(set(map(int, labels))):
        indices = [i for i, value in enumerate(labels) if value == label]
        terms: dict[str, float] = {}
        months: Counter[str] = Counter()
        platforms: Counter[str] = Counter()
        missing_customer = 0
        missing_problem = 0
        for i in indices:
            card = rows[i]["card"]
            platforms[card["source"]] += 1
            for term, frequency in texts[i].items():
                terms[term] = terms.get(term, 0.0) + frequency * math.log(
                    1 + len(rows) / (1 + frequencies[term])
                )
            published = card.get("published_at")
            if published:
                months[datetime.fromisoformat(published.replace("Z", "+00:00")).strftime("%Y-%m")] += 1
            missing_customer += card["customer"].startswith("Not explicitly")
            missing_problem += card["problem"].startswith("Not explicitly")
        keywords = [word for word, _ in sorted(terms.items(), key=lambda pair: (-pair[1], pair[0]))[:3]]
        evidence = sorted(
            indices, key=lambda i: (float(np.linalg.norm(vectors[i] - centers[label])), rows[i]["card"]["id"])
        )[:5]
        niche_id = hashlib.sha256(
            (payload["snapshot"]["snapshot"] + ":" + VERSION + ":" + str(label)).encode()
        ).hexdigest()[:16]
        gaps: list[dict[str, Any]] = []
        if len(platforms) < 3:
            gaps.append(
                {
                    "kind": "source_coverage",
                    "missing": sorted({"github", "hackernews", "ycombinator"} - set(platforms)),
                }
            )
        if missing_customer:
            gaps.append({"kind": "customer_evidence", "unlabelled_cards": missing_customer})
        if missing_problem:
            gaps.append({"kind": "problem_evidence", "unlabelled_cards": missing_problem})
        feature_cards: dict[str, set[str]] = {}
        generic = STOP | {
            "python",
            "javascript",
            "typescript",
            "java",
            "go",
            "golang",
            "rust",
            "ruby",
            "csharp",
            "cpp",
        }
        for i in indices:
            for tag in rows[i]["card"].get("niche_tags", []):
                if tag not in generic and len(tag) >= 3:
                    feature_cards.setdefault(tag, set()).add(rows[i]["card"]["id"])
        common = sorted(
            (tag for tag, ids in feature_cards.items() if len(ids) >= max(2, round(len(indices) * 0.03))),
            key=lambda tag: (-len(feature_cards[tag]), tag),
        )[:6]
        combinations_missing = 0
        for left, right in combinations(common, 2):
            if not feature_cards[left].intersection(feature_cards[right]):
                gaps.append(
                    {
                        "kind": "combination_hypothesis",
                        "features": [left, right],
                        "joint_cards": 0,
                        "evidence_card_ids": [min(feature_cards[left]), min(feature_cards[right])],
                        "verification": "Unverified sample gap; not proof of demand or an unserved market.",
                    }
                )
                combinations_missing += 1
                if combinations_missing == 2:
                    break
        niches.append(
            {
                "id": niche_id,
                "name": " / ".join(word.title() for word in keywords) or f"Niche {label + 1}",
                "keywords": keywords,
                "card_count": len(indices),
                "platform_counts": dict(platforms),
                "monthly_source_records": dict(sorted(months.items())),
                "activity_trend": classify_activity(dict(months), len(indices) / len(rows), now),
                "unknown_publication_dates": len(indices) - sum(months.values()),
                "features": {
                    "source_diversity": len(platforms),
                    "snapshot_share": len(indices) / len(rows),
                    "customer_label_coverage": 1 - missing_customer / len(indices),
                    "problem_label_coverage": 1 - missing_problem / len(indices),
                },
                "gaps": gaps,
                "evidence_card_ids": [rows[i]["card"]["id"] for i in evidence],
                "card_ids": [rows[i]["card"]["id"] for i in indices],
            }
        )
    return {
        "snapshot": payload["snapshot"]["snapshot"],
        "algorithm": VERSION,
        "as_of_month": now.strftime("%Y-%m"),
        "seed": 42,
        "niches": niches,
        "cards": len(rows),
        "built_at": now.isoformat(),
        "limitations": [
            "Monthly counts describe source-record creation cohorts, not revenue, demand or market growth.",
            "The GitHub-heavy sample has evidence gaps; these do not prove an unserved market.",
        ],
    }
