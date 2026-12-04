"""Gemini scoring through M5 with the existing evidence/JSON validator."""

import hashlib
import json
import re

import httpx

from services.scorer.api import PROMPT_VERSION, ROOT, LocalScorer
from shared.scoring import ScoreReply, ScoreRequest, abstain


def identity(model: str) -> dict[str, str]:
    files = [
        "services/tools/gemini.py",
        "services/tools/policy.py",
        "services/scorer/api.py",
        "shared/scoring.py",
        "shared/contracts.py",
        "shared/guardrails.py",
    ]
    return {
        "model": model,
        "prompt_version": PROMPT_VERSION,
        "rubrics_digest": hashlib.sha256(
            b"".join(p.name.encode() + p.read_bytes() for p in sorted((ROOT / "rubrics").glob("*.json")))
        ).hexdigest(),
        "implementation_digest": hashlib.sha256(
            b"".join((ROOT / path).read_bytes() for path in files)
        ).hexdigest(),
    }


class GeminiTransport(httpx.BaseTransport):
    def __init__(self, key: str, model: str):
        if not re.fullmatch(r"gemini-[a-zA-Z0-9.\-]+", model):
            raise ValueError("Invalid configured Gemini model")
        self.key = key
        self.model = model

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        value = json.loads(request.read())
        messages = value["messages"]
        payload = {
            "systemInstruction": {"parts": [{"text": messages[0]["content"]}]},
            "contents": [
                {
                    "role": "model" if message["role"] == "assistant" else "user",
                    "parts": [{"text": message["content"]}],
                }
                for message in messages[1:]
            ],
            "generationConfig": {
                "temperature": 0,
                "maxOutputTokens": 700,
                "responseMimeType": "application/json",
                "responseJsonSchema": value["format"],
            },
        }
        try:
            with httpx.Client(timeout=60, trust_env=False) as client:
                reply = client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                    headers={"x-goog-api-key": self.key},
                    json=payload,
                )
            if reply.status_code != 200:
                return httpx.Response(reply.status_code, json={"error": "Hosted provider unavailable"})
            result = reply.json()
            text = "".join(
                p.get("text", "")
                for c in result.get("candidates", [])
                for p in c.get("content", {}).get("parts", [])
                if not p.get("thought")
            )
            usage = result.get("usageMetadata", {})
            return httpx.Response(
                200,
                json={
                    "message": {"content": text},
                    "prompt_eval_count": usage.get("promptTokenCount", 0),
                    "eval_count": usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0),
                },
            )
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            return httpx.Response(503, json={"error": "Hosted provider unavailable"})


def score(value: ScoreRequest, key: str, model: str) -> ScoreReply:
    result = LocalScorer("http://gemini-adapter", model, GeminiTransport(key, model)).score(value)
    provider_identity = identity(model)
    result = result.model_copy(
        update={
            "cost_measured": False,
            "call_history": [{**attempt, "provider": "gemini"} for attempt in result.call_history],
            "scores": [
                s.model_copy(update={"features": {**s.features, "hosted_identity": provider_identity}})
                for s in result.scores
            ],
        }
    )
    if result.error:
        return result.model_copy(
            update={
                "scores": [
                    s.model_copy(update={"features": {**s.features, "hosted_identity": provider_identity}})
                    for s in abstain(value, "Gemini scoring failed validation or provider access", model)
                ],
                "error": "Gemini scoring failed validation or provider access",
            }
        )
    return result
