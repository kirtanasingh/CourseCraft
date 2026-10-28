"""
BaseAgent -- every A1-A17 agent subclasses this. Handles the Groq call (with
retry on malformed JSON), and gives search agents a Tavily helper.

Each concrete agent implements:
  - `run(context: AAPContext) -> AAPContext`   (reads what it needs, writes its field(s), returns context)

Agents raising should be caught by the orchestrator, which marks that step
failed but lets independent branches continue (see orchestrator.py).
"""
import time
import threading
import json
import os
import random
import re
import logging
from abc import ABC, abstractmethod
from collections import deque
from typing import Any

from app.core.config import settings
from groq import Groq
from tavily import TavilyClient

from app.schemas.aap_context import AAPContext

logger = logging.getLogger(__name__)

_groq_client: Groq | None = None
_tavily_client: TavilyClient | None = None
_tavily_checked = False


def _get_groq_client() -> Groq:
    """Return the one process-wide Groq client.

    Every Groq request in the application goes through this module so that
    upload validation cannot bypass the pipeline's quota protection.
    """
    global _groq_client

    if _groq_client is None:
        api_key = settings.GROQ_API_KEY

        if not api_key:
            raise RuntimeError(
                "GROQ_API_KEY is not set. If you just added it to .env, "
                "restart the server process."
            )

        _groq_client = Groq(api_key=api_key)

    return _groq_client


def _get_tavily_client() -> TavilyClient | None:
    global _tavily_client, _tavily_checked
    if not _tavily_checked:
        api_key = os.getenv("TAVILY_API_KEY")
        _tavily_client = TavilyClient(api_key=api_key) if api_key else None
        _tavily_checked = True
    return _tavily_client


# ---------------------------------------------------------------------------
# A shared request-and-token limiter. Groq applies limits to the whole API
# project, not to individual workers. Reserving the input estimate plus the
# requested output budget prevents the parallel pipeline from creating a TPM
# burst even when several Celery jobs arrive at once.
_WINDOW_SECONDS = 60.0
_request_times: deque[tuple[float, int]] = deque()
_rate_limit_lock = threading.Lock()


def _estimate_tokens(*texts: str, completion_tokens: int) -> int:
    # A deliberately conservative English-text estimate. The completion
    # allowance is included because Groq's TPM counts input and output.
    return max(1, sum(len(text) for text in texts) // 4 + completion_tokens)


def _throttle_groq_call(token_cost: int) -> None:
    """Reserve request and token capacity before a real Groq API call."""
    with _rate_limit_lock:
        while True:
            now = time.monotonic()
            while _request_times and now - _request_times[0][0] >= _WINDOW_SECONDS:
                _request_times.popleft()

            request_ok = len(_request_times) < settings.GROQ_REQUESTS_PER_MINUTE
            token_ok = sum(cost for _, cost in _request_times) + token_cost <= settings.GROQ_TOKENS_PER_MINUTE
            if request_ok and token_ok:
                _request_times.append((now, token_cost))
                return

            # Wait for the earliest reservation to leave the rolling window.
            sleep_for = _WINDOW_SECONDS - (now - _request_times[0][0]) + 0.05
            if sleep_for > 0:
                time.sleep(sleep_for)


def _truncate_prompt(prompt: str) -> str:
    limit = settings.GROQ_MAX_INPUT_CHARS
    if len(prompt) <= limit:
        return prompt
    return prompt[:limit] + "\n\n[Input truncated to stay within the Groq token budget.]"


def _retry_after_seconds(error: Exception, attempt: int) -> float:
    """Prefer Groq's Retry-After header; otherwise use bounded jittered backoff."""
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", {}) or {}
    try:
        retry_after = float(headers.get("retry-after", 0))
    except (TypeError, ValueError):
        retry_after = 0
    return min(60.0, retry_after if retry_after > 0 else (2 ** attempt) + random.uniform(0, 1))


def _is_retryable_groq_error(error: Exception) -> bool:
    status = getattr(error, "status_code", None)
    if status in {408, 409, 429, 500, 502, 503, 504}:
        return True
    text = str(error).lower()
    return any(marker in text for marker in ("rate limit", "timeout", "connection", "capacity_exceeded"))


def _parse_json_object(raw: str | None) -> dict[str, Any]:
    """Accept a plain object, a fenced JSON block, or an object with text
    around it. Strips markdown fences and text outside outermost { },
    and as a fallback only repairs JSON using json_repair with a warning.
    """
    if not raw or not raw.strip():
        raise json.JSONDecodeError("empty response", "", 0)

    text = raw.strip()

    # Strip markdown code fences if present (e.g. ```json ... ``` or ``` ... ```)
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if fence_match:
        text = fence_match.group(1).strip()

    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        raise json.JSONDecodeError("no JSON object found", text, 0)

    candidate = text[start : end + 1]

    # 1. Strict standard JSON parse
    try:
        value = json.loads(candidate)
        if isinstance(value, dict):
            return value
        raise json.JSONDecodeError("JSON response must be an object", candidate, 0)
    except (json.JSONDecodeError, ValueError) as parse_error:
        # 2. Fallback: repair with json_repair library
        try:
            import json_repair
            repaired = json_repair.repair_json(candidate, return_objects=True)
            if isinstance(repaired, dict):
                logger.warning(
                    "Repaired malformed JSON using json_repair: %s", parse_error
                )
                return repaired
        except Exception as repair_err:
            logger.warning("json_repair fallback failed: %s", repair_err)

        raise parse_error


def request_groq_completion(
    *,
    model: str,
    messages: list[dict[str, str]],
    json_mode: bool,
    temperature: float,
    max_retries: int | None = None,
    max_completion_tokens: int | None = None,
):
    """The only gateway for Groq chat requests in this backend."""
    bounded_messages = [
        {**message, "content": _truncate_prompt(message["content"])}
        for message in messages
    ]
    completion_tokens = max_completion_tokens or settings.GROQ_MAX_COMPLETION_TOKENS
    token_cost = _estimate_tokens(
        *(message["content"] for message in bounded_messages),
        completion_tokens=completion_tokens,
    )
    retries = settings.GROQ_MAX_RETRIES if max_retries is None else max_retries
    last_error: Exception | None = None

    for attempt in range(retries + 1):
        try:
            _throttle_groq_call(token_cost)
            kwargs: dict[str, Any] = {
                "model": model,
                "messages": bounded_messages,
                "temperature": temperature,
                "max_completion_tokens": completion_tokens,
                "tool_choice": "none",
            }
            if json_mode and settings.GROQ_USE_SERVER_JSON_MODE:
                kwargs["response_format"] = {"type": "json_object"}
            if "gpt-oss" in model:
                # Reasoning tokens share the completion budget; keep them
                # short so the visible JSON answer is never cut off.
                kwargs["extra_body"] = {"reasoning_effort": "low"}
            return _get_groq_client().chat.completions.create(**kwargs)
        except Exception as error:
            last_error = error
            if attempt >= retries or not _is_retryable_groq_error(error):
                break
            time.sleep(_retry_after_seconds(error, attempt))

    raise RuntimeError(f"Groq request failed after {retries + 1} attempts: {last_error}")


class AgentError(Exception):
    def __init__(self, agent_name: str, message: str):
        self.agent_name = agent_name
        super().__init__(f"[{agent_name}] {message}")


class BaseAgent(ABC):
    name: str = "BaseAgent"
    model: str = settings.GROQ_MODEL

    # Set by the orchestrator before a single-section regenerate run (see
    # orchestrator.run_single_agent). None during a normal full pipeline run.
    instruction: str | None = None

    @abstractmethod
    def run(self, context: AAPContext) -> AAPContext:
        ...

    def _with_instruction(self, system_prompt: str) -> str:
        """Appends a faculty-provided steering instruction to the system
        prompt, if one was set. Call this instead of using system_prompt
        directly in any agent that should be steerable during regeneration."""
        if self.instruction:
            return f"{system_prompt}\n\nAdditional instruction from the reviewer, follow it precisely: {self.instruction}"
        return system_prompt

    def call_llm(
        self,
        system_prompt: str,
        user_prompt: str,
        json_mode: bool = True,
        max_retries: int = 2,
        temperature: float = 0.3,
        max_completion_tokens: int | None = None,
    ) -> dict[str, Any] | str:
        """Calls Groq chat completion. When json_mode=True, parses the
        response as JSON and retries once with an explicit correction
        message if parsing fails. Also retries when the model's answer was
        truncated by the completion-token limit (common with reasoning
        models like GPT-OSS, whose hidden reasoning tokens eat into the
        same budget as the visible JSON answer)."""
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        current_completion_tokens = max_completion_tokens or settings.GROQ_MAX_COMPLETION_TOKENS
        last_error: Exception | None = None
        raw: str | None = None

        for attempt in range(max_retries + 1):
            raw = None
            try:
                completion = request_groq_completion(
                    model=self.model,
                    messages=messages,
                    temperature=temperature,
                    json_mode=json_mode,
                    max_retries=max_retries,
                    max_completion_tokens=current_completion_tokens,
                )
                choice = completion.choices[0]
                raw = choice.message.content

                if not json_mode:
                    return raw or ""

                if choice.finish_reason == "length":
                    raise json.JSONDecodeError(
                        f"output cut off at the {current_completion_tokens}-token completion limit (finish_reason=length)",
                        raw or "",
                        len(raw or ""),
                    )

                return _parse_json_object(raw)

            except (json.JSONDecodeError, TypeError) as e:
                last_error = e
                # On parse failure or truncation, raise token limit for next attempt
                current_completion_tokens = min(int(current_completion_tokens * 1.5), 8000)
                messages.append({"role": "assistant", "content": raw or ""})
                messages.append({
                    "role": "user",
                    "content": (
                        f"Your previous reply could not be parsed as valid JSON ({e}). "
                        "Return ONLY a single complete, valid JSON object starting with { and ending with }. "
                        "Ensure all arrays and objects are properly closed with ] and }, "
                        "escape any double quotes inside string values as \\\", and do NOT wrap in code fences or conversational text."
                    ),
                })
            except Exception as e:  # Groq API errors, rate limits, etc.
                last_error = e
                break

        raw_snippet = (raw or "").strip()
        if len(raw_snippet) > 800:
            raw_snippet = raw_snippet[:800] + "... [truncated]"
        raise AgentError(
            self.name,
            f"LLM call failed after {max_retries + 1} attempts: {last_error}\nRaw model response:\n{raw_snippet or '(None)'}",
        )

    def call_search(self, query: str, max_results: int = 5) -> list[dict[str, Any]]:
        client = _get_tavily_client()
        if client is None:
            raise AgentError(self.name, "TAVILY_API_KEY not configured")
        try:
            results = client.search(query=query, max_results=max_results)
            return results.get("results", [])
        except Exception as e:
            raise AgentError(self.name, f"Tavily search failed: {e}")