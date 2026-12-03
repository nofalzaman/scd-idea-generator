"""Gemini scoring through M5 with the existing evidence/JSON validator."""

import json
import re

import httpx

from services.scorer.api import LocalScorer
from shared.scoring import ScoreReply, ScoreRequest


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
            "contents": [{"role": "user", "parts": [{"text": messages[1]["content"]}]}],
            "generationConfig": {
                "temperature": 0,
                "maxOutputTokens": 700,
                "responseMimeType": "application/json",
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
                    "eval_count": usage.get("candidatesTokenCount", 0),
                },
            )
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            return httpx.Response(503, json={"error": "Hosted provider unavailable"})


def score(value: ScoreRequest, key: str, model: str) -> ScoreReply:
    return LocalScorer("http://gemini-adapter", model, GeminiTransport(key, model)).score(value)
