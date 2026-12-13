"""Optional configurable LLM provider (Gemini -> Groq -> deterministic fallback).

The LLM is ONLY used to:
1. Optionally polish conversational phrasing strictly from ALREADY-VERIFIED engine facts.

It NEVER calculates numbers, decides temporal eligibility, or invents records.
All keys are read exclusively from environment variables (never hardcoded or sent to frontend).
"""
import json
import os
from typing import Any, Dict, List, Optional, Tuple

import httpx


class LLMProviderService:
    """Configurable, fault-tolerant LLM wrapper with Gemini -> Groq failover."""

    def __init__(self, timeout_s: float = 10.0) -> None:
        self.timeout_s = timeout_s
        self._resolved_groq_model: Optional[str] = None

    @property
    def gemini_key(self) -> Optional[str]:
        return os.environ.get("GEMINI_API_KEY") or None

    @property
    def groq_key(self) -> Optional[str]:
        return os.environ.get("GROQ_API_KEY") or None

    @property
    def is_configured(self) -> bool:
        return bool(self.gemini_key or self.groq_key)

    def active_provider_name(self) -> str:
        if self.gemini_key and self.groq_key:
            return "gemini+groq"
        if self.gemini_key:
            return "gemini"
        if self.groq_key:
            return "groq"
        return "deterministic-offline"

    def _call_gemini(self, system_prompt: str, user_prompt: str) -> Optional[str]:
        key = self.gemini_key
        if not key:
            return None
        model = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 700},
        }
        resp = httpx.post(url, json=payload, timeout=self.timeout_s)
        resp.raise_for_status()
        res = resp.json()
        candidates = res.get("candidates") or []
        if not candidates:
            return None
        parts = candidates[0].get("content", {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts).strip()
        return text or None

    def _pick_groq_model(self, key: str) -> str:
        env_model = os.environ.get("GROQ_MODEL")
        if env_model:
            return env_model
        if self._resolved_groq_model:
            return self._resolved_groq_model
        preferred = [
            "openai/gpt-oss-120b",
            "openai/gpt-oss-20b",
            "llama-3.3-70b-versatile",
            "qwen/qwen3.8-27b",
        ]
        try:
            r = httpx.get(
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {key}"},
                timeout=self.timeout_s,
            )
            if r.status_code == 200:
                available = {m.get("id") for m in r.json().get("data", []) if isinstance(m, dict)}
                for cand in preferred:
                    if cand in available:
                        self._resolved_groq_model = cand
                        return cand
        except (httpx.HTTPError, ValueError):
            pass
        return preferred[0]

    def _call_groq(self, system_prompt: str, user_prompt: str) -> Optional[str]:
        key = self.groq_key
        if not key:
            return None
        model = self._pick_groq_model(key)
        url = "https://api.groq.com/openai/v1/chat/completions"
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.1,
            "max_tokens": 700,
        }
        resp = httpx.post(
            url,
            headers={"Authorization": f"Bearer {key}"},
            json=payload,
            timeout=self.timeout_s,
        )
        resp.raise_for_status()
        res = resp.json()
        choices = res.get("choices") or []
        if not choices:
            return None
        text = (choices[0].get("message", {}).get("content") or "").strip()
        return text or None

    def generate_grounded_reply(
        self,
        *,
        question: str,
        history: List[Dict[str, str]],
        verified_facts_json: Dict[str, Any],
    ) -> Tuple[Optional[str], str]:
        """Optionally refine natural-language response strictly from verified backend facts."""
        if not self.is_configured or os.environ.get("WORKELATE_DISABLE_LLM") == "1":
            return None, "deterministic-offline"

        system_prompt = (
            "You are WorkElate AI Assistant, helping a non-technical procurement lead (Leena Das) make decisions quickly. "
            "CRITICAL RULES:\n"
            "1. Use ONLY the facts, numbers, timestamps, names, and conclusions inside VERIFIED_FACTS.\n"
            "2. Write in clear, plain business English — avoid technical jargon, snake_case codes (like BAD_PREFIX, PROPOSAL_ONLY, request_hold), "
            "and NEVER include raw internal hex IDs (like x29e... or x3a5...).\n"
            "3. Keep answers concise and easy to scan: start with a clear 1-sentence verdict, then 3–4 short bullet points.\n"
            "4. NEVER invent emails, confirmations, approvals, quotations, or calculations.\n"
            "5. Always keep bus reservation separate from price approval and analyst 'Done' messages.\n"
            "6. If access is denied, state only that access is not granted and reveal zero task details."
        )
        hist_text = "\n".join(f"{h['role'].upper()}: {h['content']}" for h in history[-4:])
        user_prompt = (
            f"CONVERSATION_HISTORY:\n{hist_text or '(new conversation)'}\n\n"
            f"USER_QUESTION: {question}\n\n"
            f"VERIFIED_FACTS:\n{json.dumps(verified_facts_json, ensure_ascii=False)}"
        )

        for name, caller in (("gemini", self._call_gemini), ("groq", self._call_groq)):
            try:
                out = caller(system_prompt, user_prompt)
                if out:
                    model_tag = f"groq ({self._resolved_groq_model or 'auto'})" if name == "groq" else "gemini"
                    return out, model_tag
            except (httpx.HTTPError, TimeoutError, ValueError, KeyError):
                continue
        return None, "deterministic-offline"
