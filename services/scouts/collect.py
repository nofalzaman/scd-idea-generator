"""Resumable public-card snapshot job. Source requests go exclusively through M5."""

import argparse
import hashlib
import json
import os
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from pydantic import HttpUrl

from services.tools.policy import SourceRequest, sanitize
from shared.contracts import IdeaCard


class Tools:
    def __init__(self, base: str, token: str) -> None:
        self.deadline = time.monotonic() + 900
        self.client = httpx.Client(
            base_url=base, timeout=75, trust_env=False, headers={"X-Service-Token": token}
        )

    def fetch(self, request: SourceRequest) -> dict[str, Any]:
        for _ in range(6):
            remaining = self.deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Collection exceeded its fifteen-minute budget")
            response = self.client.post("/fetch", json=request.model_dump(), timeout=min(75, remaining))
            if response.status_code == 429:
                delay = int(response.headers.get("retry-after", "5"))
                if delay > 65:
                    raise RuntimeError(f"Source rate budget exhausted; resume after {delay}s")
                if delay >= self.deadline - time.monotonic():
                    raise TimeoutError("Collection retry exceeds the remaining budget")
                time.sleep(max(1, delay))
                continue
            response.raise_for_status()
            result: dict[str, Any] = response.json()
            return result
        raise RuntimeError("Source retry budget exhausted")


def publisher(url: str, fallback: str) -> str:
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    # Hosting platforms are not independent publishers; retain a stable owner fallback.
    return host if host and host not in ("github.com", "news.ycombinator.com") else fallback


def card(
    source: str,
    identifier: str,
    name: str,
    text: str,
    url: str,
    fetched: str,
    published: str | None = None,
    tags: list[str] | None = None,
    owner: str = "",
) -> IdeaCard | None:
    clean, _ = sanitize(text)
    if len(clean) < 60:
        return None
    return IdeaCard(
        id=f"{source}:{identifier}",
        name=name[:240],
        summary=clean[:2000],
        problem="Not explicitly labelled by source",
        customer="Not explicitly labelled by source",
        niche_tags=tags or [],
        source=source,
        url=HttpUrl(url),
        published_at=datetime.fromisoformat(published.replace("Z", "+00:00")) if published else None,
        fetched_at=datetime.fromisoformat(fetched.replace("Z", "+00:00")),
        text=clean[:100000],
        independent_source=owner or publisher(url, f"{source}:{identifier}"),
        synthetic=False,
    )


def github_cards(result: dict[str, Any]) -> list[IdeaCard]:
    cards = []
    for item in result["payload"].get("items", []):
        if item.get("private") or item.get("fork") or item.get("archived"):
            continue
        text = item.get("description") or ""
        tags = item.get("topics") or []
        if tags:
            text += "\nPublic repository topics: " + ", ".join(tags)
        value = card(
            "github",
            str(item["id"]),
            item["full_name"],
            text,
            item["html_url"],
            result["fetched_at"],
            item.get("created_at"),
            tags,
            publisher(item.get("homepage") or "", f"github-owner:{item['owner']['login'].lower()}"),
        )
        if value:
            cards.append(value)
    return cards


def hn_card(result: dict[str, Any]) -> IdeaCard | None:
    item = result["payload"]
    if not item or item.get("deleted") or item.get("dead") or item.get("type") != "story":
        return None
    title = item.get("title", "")
    if not title.lower().startswith("show hn"):
        return None
    text = title + "\n" + (item.get("text") or "")
    url = f"https://news.ycombinator.com/item?id={item['id']}"
    return card(
        "hackernews",
        str(item["id"]),
        title,
        text,
        url,
        result["fetched_at"],
        datetime.fromtimestamp(item["time"], UTC).isoformat(),
        owner=publisher(item.get("url", ""), f"hn-author:{item.get('by', item['id'])}"),
    )


def yc_card(result: dict[str, Any], slug: str) -> IdeaCard | None:
    text = result["text"].split("Active Founders", 1)[0]
    # Public company profiles contain breadcrumbs before their actual description.
    text = text.split("Home", 1)[-1]
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    heading = next((i for i, line in enumerate(lines) if line.lower().replace(" ", "-") == slug), None)
    if heading is not None:
        lines = lines[heading:]
    name = lines[0] if lines else slug
    return card(
        "ycombinator",
        slug,
        name,
        "\n".join(lines),
        result["url"],
        result["fetched_at"],
        owner=f"company:{slug}",
    )


def collect(args: argparse.Namespace) -> None:
    token = getattr(args, "token", None) or os.environ["SERVICE_TOKEN"]
    tools = Tools(args.tool_url, token)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    existing = {}
    journal = args.output.with_suffix(".journal.jsonl")
    for previous in (args.output, journal):
        if previous.exists():
            for line in previous.read_text(encoding="utf-8").splitlines():
                previous_card = IdeaCard.model_validate_json(line)
                cleaned, _ = sanitize(previous_card.text)
                if len(cleaned) >= 60:
                    previous_card = previous_card.model_copy(
                        update={
                            "text": cleaned,
                            "summary": sanitize(previous_card.summary)[0] or cleaned[:2000],
                        }
                    )
                    existing[previous_card.id] = previous_card
    failures = []

    def store(values: list[IdeaCard]) -> None:
        with journal.open("a", encoding="utf-8", newline="\n") as stream:
            for value in values:
                if value.id not in existing or existing[value.id] != value:
                    stream.write(value.model_dump_json() + "\n")
                    stream.flush()
                    existing[value.id] = value
        print(
            json.dumps(
                {"cards": len(existing), "sources": dict(Counter(c.source for c in existing.values()))}
            ),
            flush=True,
        )

    languages = ["Python", "TypeScript", "Go", "Rust", "Java", "C%2B%2B", "Ruby", "C%23"]
    github_failed = False
    for language in languages:
        if github_failed:
            break
        language = language.replace("%2B", "+").replace("%23", "#")
        for page in range(1, args.github_pages + 1):
            try:
                result = tools.fetch(
                    SourceRequest(
                        source="github",
                        operation="search",
                        query=f"stars:>10 fork:false language:{language}",
                        page=page,
                    )
                )
                store(github_cards(result))
            except (httpx.HTTPError, RuntimeError) as exc:
                failures.append({"source": "github", "reason": str(exc)[:200]})
                github_failed = True
                break
    try:
        result = tools.fetch(SourceRequest(source="hackernews", operation="show"))
    except (httpx.HTTPError, RuntimeError) as exc:
        failures.append({"source": "hackernews", "reason": str(exc)[:200]})
        result = {"payload": []}
    for identifier in result["payload"][: args.hn_items]:
        try:
            value = hn_card(
                tools.fetch(SourceRequest(source="hackernews", operation="item", item_id=identifier))
            )
            if value:
                store([value])
        except (httpx.HTTPError, RuntimeError) as exc:
            failures.append({"source": "hackernews", "id": identifier, "reason": str(exc)[:200]})
    seeds = [
        "airbnb",
        "stripe",
        "dropbox",
        "zapier",
        "gitlab",
        "posthog",
        "supabase",
        "retool",
        "vanta",
        "brex",
        "rippling",
        "segment",
        "amplitude",
        "webflow",
        "sentry",
        "render",
        "railway",
    ]
    for slug in seeds:
        try:
            value = yc_card(
                tools.fetch(SourceRequest(source="ycombinator", operation="company", slug=slug)), slug
            )
            if value:
                store([value])
        except (httpx.HTTPError, RuntimeError) as exc:
            failures.append({"source": "ycombinator", "id": slug, "reason": str(exc)[:200]})
    if not existing:
        raise RuntimeError("No usable source records were collected")
    temporary = args.output.with_suffix(".tmp")
    temporary.write_text(
        "".join(existing[key].model_dump_json() + "\n" for key in sorted(existing)),
        encoding="utf-8",
        newline="\n",
    )
    temporary.replace(args.output)
    manifest = {
        "sha256": hashlib.sha256(args.output.read_bytes()).hexdigest(),
        "cards": len(existing),
        "sources": dict(Counter(c.source for c in existing.values())),
        "failures": failures,
        "generated_at": datetime.now(UTC).isoformat(),
        "synthetic": False,
        "sanitizer_version": "model-command-strip@v2",
        "notice": "Source metadata is evidence of a public project, not independent validation of demand.",
    }
    args.output.with_suffix(".manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    journal.unlink(missing_ok=True)
    print(json.dumps(manifest), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tool-url", default="http://127.0.0.1:18105")
    parser.add_argument("--output", type=Path, default=Path("data/snapshots/public-cards.jsonl"))
    parser.add_argument("--github-pages", type=int, default=4)
    parser.add_argument("--hn-items", type=int, default=120)
    args = parser.parse_args()
    if not 1 <= args.github_pages <= 10 or not 0 <= args.hn_items <= 500:
        parser.error("Collection bounds exceeded")
    collect(args)


if __name__ == "__main__":
    main()
