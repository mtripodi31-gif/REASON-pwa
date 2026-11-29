"""Owner-triggered AI request controls.  No provider is called automatically."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Protocol


class AIProvider(Protocol):
    def generate(self, *, model: str, packet: dict, schema: dict, max_output_tokens: int): ...


@dataclass(frozen=True)
class AIProfile:
    name: str
    model: str
    max_input_tokens: int
    max_output_tokens: int
    input_usd_per_million: float
    output_usd_per_million: float


def estimate_upper_bound(profile: AIProfile, input_tokens: int):
    if input_tokens < 0 or input_tokens > profile.max_input_tokens:
        raise ValueError("input token estimate exceeds profile limit")
    return round((input_tokens * profile.input_usd_per_million + profile.max_output_tokens * profile.output_usd_per_million) / 1_000_000, 6)


def request_hash(packet, profile, prompt_version):
    body = {"packet_id": packet["packet_id"], "revision": packet["revision"], "profile": profile, "prompt_version": prompt_version}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class AIGateway:
    """A single-attempt, idempotent gateway; activation remains a separate validator step."""
    def __init__(self, store, provider, profiles, *, enabled=False, monthly_limit_usd=0.0):
        self.store, self.provider, self.profiles = store, provider, profiles
        self.enabled, self.monthly_limit_usd = enabled, monthly_limit_usd

    def run(self, *, idempotency_key, packet, profile_name, prompt_version, input_tokens, month_spend=0.0):
        if not self.enabled:
            raise RuntimeError("AI is disabled; no provider call occurred")
        if profile_name not in self.profiles:
            raise ValueError("unknown server AI profile")
        profile = self.profiles[profile_name]
        estimate = estimate_upper_bound(profile, input_tokens)
        if estimate + month_spend > self.monthly_limit_usd:
            raise RuntimeError("AI monthly spending limit would be exceeded")
        digest = request_hash(packet, profile_name, prompt_version)
        existing = self.store.get("ai_requests", idempotency_key)
        if existing:
            if existing["request_hash"] != digest:
                raise ValueError("idempotency key already used for another request")
            return existing
        record = {"id": idempotency_key, "request_hash": digest, "state": "in_progress", "profile": profile_name,
                  "model": profile.model, "estimated_max_cost_usd": estimate, "provider_attempts": 1}
        if not self.store.create("ai_requests", idempotency_key, record):
            return self.store.get("ai_requests", idempotency_key)
        try:
            result = self.provider.generate(model=profile.model, packet=packet, schema=packet["schema"], max_output_tokens=profile.max_output_tokens)
            record.update(state="complete", result=result)
        except TimeoutError:
            record.update(state="charge_uncertain", error="provider timeout; request was not retried")
        except Exception:
            record.update(state="failed", error="provider request failed; request was not retried")
        self.store.put("ai_requests", idempotency_key, record)
        return record
