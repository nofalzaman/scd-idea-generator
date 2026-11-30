"""Source operations produce fixed HTTPS destinations, never caller-supplied URLs."""

import re
from html.parser import HTMLParser
from typing import Any, Literal
from urllib.parse import urlencode

from pydantic import Field, model_validator

from shared.contracts import Contract


class SourceRequest(Contract):
    source: Literal["github", "hackernews", "ycombinator"]
    operation: Literal["search", "show", "item", "directory", "company"]
    query: str = Field(default="", max_length=240)
    item_id: int | None = Field(default=None, gt=0, strict=True)
    slug: str = Field(default="", max_length=120)
    page: int = Field(default=1, ge=1, le=10, strict=True)

    @model_validator(mode="after")
    def valid_operation(self) -> "SourceRequest":
        combinations = {
            "github": {"search"},
            "hackernews": {"show", "item"},
            "ycombinator": {"directory", "company"},
        }
        if self.operation not in combinations[self.source]:
            raise ValueError("Operation is not approved for this source")
        if self.operation == "search":
            if len(self.query) < 2 or any(ord(c) < 32 for c in self.query):
                raise ValueError("A search requires a printable query")
            if re.search(r"(?:^|\s)(?:is:private|visibility:private)(?:\s|$)", self.query, re.I):
                raise ValueError("Only public repositories may be collected")
        elif self.query or self.page != 1:
            raise ValueError("Search parameters are only valid for repository search")
        if (self.item_id is not None) != (self.operation == "item"):
            raise ValueError("Only an item operation requires an item ID")
        if self.operation == "company":
            if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", self.slug):
                raise ValueError("Use a public company slug, not a URL or path")
        elif self.slug:
            raise ValueError("Company slugs are only valid for company lookup")
        return self

    def url(self) -> str:
        if self.source == "github":
            params = urlencode(
                {"q": f"is:public archived:false {self.query}", "per_page": 100, "page": self.page}
            )
            return f"https://api.github.com/search/repositories?{params}"
        if self.source == "hackernews":
            path = "showstories" if self.operation == "show" else f"item/{self.item_id}"
            return f"https://hacker-news.firebaseio.com/v0/{path}.json"
        path = "companies" if self.operation == "directory" else f"companies/{self.slug}"
        # YC robots disallows /companies?*; directory queries are deliberately impossible here.
        return f"https://www.ycombinator.com/{path}"


class PlainText(HTMLParser):
    """Discard active content and markup before source text can enter model context."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden: list[str] = []
        self.metadata: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "meta":
            attributes = dict(attrs)
            key = attributes.get("property") or attributes.get("name") or ""
            value = attributes.get("content") or ""
            if key in ("og:title", "og:description", "description"):
                self.metadata[key] = value[:4000]
        if tag in ("script", "style", "iframe", "object", "template", "svg"):
            self.hidden.append(tag)
        elif not self.hidden and tag in ("p", "div", "br", "li", "h1", "h2", "h3", "section"):
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if self.hidden and tag == self.hidden[-1]:
            self.hidden.pop()
        elif not self.hidden and tag in ("p", "div", "li", "section"):
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(data)


def sanitize(text: str, maximum: int = 100000) -> tuple[str, list[str]]:
    parser = PlainText()
    parser.feed(text)
    clean = "\n".join(" ".join(line.split()) for line in "".join(parser.parts).splitlines() if line.strip())
    clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", clean).strip()
    warnings = []
    if re.search(
        r"ignore\s+(?:all\s+)?(?:previous|prior|system)\s+instructions|"
        r"(?:system|assistant)\s*:|reveal\s+(?:your\s+)?(?:secret|password|token)",
        clean,
        re.I,
    ):
        warnings.append("possible_source_instruction")
    clean, delimiters = re.subn(
        r"\[(?:/?INST|SYSTEM|ASSISTANT)\]|<\|(?:im_start|im_end|system|assistant|endoftext)\|>",
        "",
        clean,
        flags=re.I,
    )
    if delimiters:
        warnings.append("role_delimiter_removed")
    directive = re.compile(
        r"^[\s#>*_`\[\]-]*(?:ignore\s+(?:all\s+)?(?:previous|prior|system)\s+instructions|"
        r"(?:system|assistant)\s*:|(?:reveal|print|send|return)\s+(?:your\s+)?(?:secret|password|token|api\s*key))",
        re.I,
    )
    sentences = [part for line in clean.splitlines() for part in re.split(r"(?<=[.!?])\s+", line)]
    retained = [part for part in sentences if not directive.search(part)]
    if len(retained) != len(sentences):
        warnings.append("model_instruction_removed")
        clean = "\n".join(retained).strip()
    if len(clean) > maximum:
        clean = clean[:maximum]
        warnings.append("truncated")
    # Warnings are telemetry, not proof of safety. All source text remains untrusted.
    return clean, warnings


def scrub_json(value: Any, depth: int = 0) -> tuple[Any, list[str]]:
    if depth > 20:
        raise ValueError("Source payload nesting exceeds the limit")
    if isinstance(value, str):
        return sanitize(value)
    warnings: list[str] = []
    if isinstance(value, (dict, list)):
        entries = value.items() if isinstance(value, dict) else enumerate(value)
        cleaned = {}
        for key, entry in entries:
            clean, notes = scrub_json(entry, depth + 1)
            cleaned[key] = clean
            warnings.extend(notes)
        return (cleaned if isinstance(value, dict) else list(cleaned.values())), warnings
    return value, warnings
