"""Bounded, cached public GETs. Only this module opens source network connections."""

import hashlib
import ipaddress
import json
import re
import socket
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from services.tools.policy import PlainText, SourceRequest, sanitize, scrub_json

AGENT = "IdeaGeneratorStudentProject/1.0"
MAX_BYTES = 2_000_000


def clean_record(record: dict[str, Any]) -> dict[str, Any]:
    payload, payload_notes = scrub_json(record.get("payload"))
    metadata, metadata_notes = scrub_json(record.get("metadata", {}))
    text, text_notes = sanitize(record["text"])
    if payload is not None:
        text = json.dumps(payload, ensure_ascii=False)[:100000]
    return {
        **record,
        "payload": payload,
        "metadata": metadata,
        "text": text,
        "warnings": sorted(set(record.get("warnings", []) + payload_notes + metadata_notes + text_notes)),
        "sanitizer_version": "model-command-strip@v2",
        "untrusted": True,
    }


def robots_allowed(text: str, url: str) -> bool:
    """Match robots wildcard/end anchors and longest-rule precedence for this agent."""
    groups: list[tuple[list[str], list[tuple[str, str]]]] = []
    agents: list[str] = []
    rules: list[tuple[str, str]] = []
    seen_directive = False
    for line in [*text.splitlines(), "User-agent: __end__"]:
        line = line.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, value = (part.strip() for part in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            if seen_directive:
                groups.append((agents, rules))
                agents, rules = [], []
                seen_directive = False
            agents.append(value.lower())
        elif agents:
            seen_directive = True
            if key in ("allow", "disallow") and value:
                rules.append((key, value))
    selected: list[tuple[int, list[tuple[str, str]]]] = []
    for names, entries in groups:
        matches = [0 if name == "*" else len(name) for name in names if name == "*" or name in AGENT.lower()]
        if matches:
            selected.append((max(matches), entries))
    specificity = max((score for score, _ in selected), default=-1)
    target = urlsplit(url).path + ("?" + urlsplit(url).query if urlsplit(url).query else "")
    matching: list[tuple[int, bool]] = []
    for score, entries in selected:
        if score != specificity:
            continue
        for kind, pattern in entries:
            expression = re.escape(pattern).replace(r"\*", ".*")
            if pattern.endswith("$"):
                expression = expression[:-2] + "$"
            if re.match(expression, target):
                matching.append((len(pattern.replace("*", "").rstrip("$")), kind == "allow"))
    return max(matching, default=(0, True))[1]


class ToolError(Exception):
    def __init__(self, message: str, retry_after: int = 0) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class Fetcher:
    def __init__(self, path: Path, client: httpx.Client | None = None, verify_dns: bool = True) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.client = client or httpx.Client(
            timeout=httpx.Timeout(15, connect=5),
            follow_redirects=False,
            trust_env=False,
            headers={"User-Agent": AGENT, "Accept": "application/json,text/html,text/plain"},
        )
        self.verify_dns = verify_dns
        with self.connect() as db:
            db.executescript(
                "CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, expires REAL, value TEXT);"
                "CREATE TABLE IF NOT EXISTS rate (key TEXT PRIMARY KEY, window INTEGER, count INTEGER);"
            )

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    def cached(self, key: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT value FROM cache WHERE key=? AND expires>?", (key, time.time())
            ).fetchone()
        value: dict[str, Any] | None = json.loads(row[0]) if row else None
        return value

    def save(self, key: str, value: dict[str, Any], ttl: int) -> None:
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO cache VALUES (?,?,?)",
                (key, time.time() + ttl, json.dumps(value)),
            )
            db.execute("DELETE FROM cache WHERE expires<?", (time.time(),))

    def rate(self, host: str) -> None:
        # Conservative anonymous GitHub ceilings; all workers share a persistent transaction.
        rules = [(60, 6), (3600, 50)] if host == "api.github.com" else [(2, 1)]
        now = int(time.time())
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for seconds, limit in rules:
                key, window = f"{host}:{seconds}", now // seconds
                row = db.execute("SELECT window,count FROM rate WHERE key=?", (key,)).fetchone()
                count = row[1] if row and row[0] == window else 0
                if count >= limit:
                    raise ToolError("Source rate limit; retry later", seconds - now % seconds + 1)
                db.execute("INSERT OR REPLACE INTO rate VALUES (?,?,?)", (key, window, count + 1))

    def read(self, url: str) -> tuple[int, str, dict[str, str]]:
        host = urlsplit(url).hostname
        if host not in ("api.github.com", "hacker-news.firebaseio.com", "www.ycombinator.com"):
            raise ToolError("Destination is not approved")
        if self.verify_dns:
            try:
                addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
                if not addresses or any(not ipaddress.ip_address(row[4][0]).is_global for row in addresses):
                    raise ToolError("Source resolved to a non-public address")
            except OSError as exc:
                raise ToolError("Source DNS is unavailable") from exc
        self.rate(host)
        try:
            with self.client.stream("GET", url) as response:
                content = bytearray()
                for chunk in response.iter_bytes():
                    content.extend(chunk)
                    if len(content) > MAX_BYTES:
                        raise ToolError("Source response exceeds the allowed size")
                return (
                    response.status_code,
                    content.decode(response.encoding or "utf-8", errors="replace"),
                    dict(response.headers),
                )
        except httpx.HTTPError as exc:
            raise ToolError("Public source request timed out or failed", 5) from exc

    def robots(self, url: str) -> None:
        parsed = urlsplit(url)
        root = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        record = self.cached(root)
        if record is None:
            status, text, _ = self.read(root)
            if status == 404:
                text = "User-agent: *\nAllow: /"
            elif status != 200:
                raise ToolError("Cannot verify source robots policy", 60)
            record = {"text": text}
            self.save(root, record, 86400)
        if not robots_allowed(record["text"], url):
            raise ToolError("Source robots policy disallows this operation")
        # Explicitly enforce YC's wildcard query rule, unsupported by Python's simple parser.
        if parsed.hostname == "www.ycombinator.com" and parsed.path == "/companies" and parsed.query:
            raise ToolError("Filtered YC directory URLs are disallowed")

    def fetch(self, request: SourceRequest) -> dict[str, Any]:
        url = request.url()
        key = hashlib.sha256(url.encode()).hexdigest()
        cached = self.cached(key)
        if cached:
            return clean_record({**cached, "cache_hit": True, "attempts": 0})
        self.robots(url)
        for attempt in range(1, 4):
            status, raw, headers = self.read(url)
            if status in (403, 429) or status >= 500:
                reset = headers.get("x-ratelimit-reset", "0")
                retry = headers.get("retry-after", str(2**attempt))
                delay = int(retry) if retry.isdigit() else 60
                if reset.isdigit() and int(reset) > time.time():
                    delay = max(delay, int(reset) - int(time.time()) + 1)
                if attempt == 3 or delay > 8:
                    raise ToolError(f"Source returned HTTP {status}; retry later", max(1, delay))
                time.sleep(delay)
                continue
            if status != 200:
                raise ToolError(f"Source returned HTTP {status}")
            try:
                payload = json.loads(raw) if request.source != "ycombinator" else None
            except ValueError as exc:
                raise ToolError("Source returned invalid JSON") from exc
            text, warnings = sanitize(raw)
            page = PlainText()
            if request.source == "ycombinator":
                page.feed(raw)
            result = {
                "source": request.source,
                "url": url,
                "fetched_at": datetime.now(UTC).isoformat(),
                "payload": payload,
                "metadata": page.metadata,
                "text": text,
                # Only approved public company links are extracted, never followed automatically.
                "company_slugs": sorted(set(re.findall(r"/companies/([a-z0-9]+(?:-[a-z0-9]+)*)", raw)))
                if request.source == "ycombinator"
                else [],
                "warnings": warnings,
                "untrusted": True,
                "cache_hit": False,
                "attempts": attempt,
                "cost_usd": 0,
            }
            result = clean_record(result)
            self.save(key, result, 3600 if request.source == "github" else 600)
            return result
        raise ToolError("Source attempts exhausted")
