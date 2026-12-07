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
_thread_metrics = threading.local()


def reset_agent_metrics() -> dict[str, Any]:
    metrics = {
        "llm_calls": 0,
        "throttle_wait_ms": 0.0,
        "api_latency_ms": 0.0,
        "retry_sleep_ms": 0.0,
        "api_retries": 0,
        "json_retries": 0,
        "json_repairs": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "search_calls": 0,
        "search_ms": 0.0,
        "search_degraded": False,
        "search_reason": "",
        "search_provider": "",
        "errors": [],
    }
    _thread_metrics.data = metrics
    return metrics


def get_agent_metrics() -> dict[str, Any]:
    data = getattr(_thread_metrics, "data", None)
    if data is None:
        return reset_agent_metrics()
    return data


def _estimate_tokens(*texts: str, completion_tokens: int) -> int:
    # A deliberately conservative English-text estimate. The completion
    # allowance is included because Groq's TPM counts input and output.
    return max(1, sum(len(text) for text in texts) // 4 + completion_tokens)


def _throttle_groq_call(token_cost: int) -> float:
    """Reserve request and token capacity before a real Groq API call.
    Returns milliseconds spent waiting in the limiter."""
    wait_start = time.perf_counter()
    waited = False
    with _rate_limit_lock:
        while True:
            now = time.monotonic()
            while _request_times and now - _request_times[0][0] >= _WINDOW_SECONDS:
                _request_times.popleft()

            cur_reqs = len(_request_times)
            cur_tokens = sum(cost for _, cost in _request_times)
            request_ok = cur_reqs < settings.GROQ_REQUESTS_PER_MINUTE
            token_ok = cur_tokens + token_cost <= settings.GROQ_TOKENS_PER_MINUTE
            if request_ok and token_ok:
                _request_times.append((now, token_cost))
                wait_ms = (time.perf_counter() - wait_start) * 1000.0
                if waited:
                    logger.info(
                        "[GROQ_LIMITER] waited=%.1fms token_cost=%d window_reqs=%d/%d window_tokens=%d/%d",
                        wait_ms, token_cost, cur_reqs + 1, settings.GROQ_REQUESTS_PER_MINUTE,
                        cur_tokens + token_cost, settings.GROQ_TOKENS_PER_MINUTE,
                    )
                get_agent_metrics()["throttle_wait_ms"] += wait_ms
                return wait_ms

            # Wait for the earliest reservation to leave the rolling window.
            waited = True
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
                get_agent_metrics()["json_repairs"] += 1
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
    metrics = get_agent_metrics()
    use_server_json = bool(json_mode and settings.GROQ_USE_SERVER_JSON_MODE and "gpt-oss" not in model.lower())

    for attempt in range(retries + 1):
        try:
            wait_ms = _throttle_groq_call(token_cost)
            kwargs: dict[str, Any] = {
                "model": model,
                "messages": bounded_messages,
                "temperature": temperature,
                "max_completion_tokens": completion_tokens,
                "tool_choice": "none",
            }
            if use_server_json:
                kwargs["response_format"] = {"type": "json_object"}
            if "gpt-oss" in model:
                # Reasoning tokens share the completion budget; keep them
                # short so the visible JSON answer is never cut off.
                kwargs["extra_body"] = {"reasoning_effort": "low"}
            t0 = time.perf_counter()
            resp = _get_groq_client().chat.completions.create(**kwargs)
            api_ms = (time.perf_counter() - t0) * 1000.0
            metrics["llm_calls"] += 1
            metrics["api_latency_ms"] += api_ms
            usage = getattr(resp, "usage", None)
            p_tok = getattr(usage, "prompt_tokens", 0) or 0
            c_tok = getattr(usage, "completion_tokens", 0) or 0
            t_tok = getattr(usage, "total_tokens", 0) or (p_tok + c_tok)
            metrics["prompt_tokens"] += p_tok
            metrics["completion_tokens"] += c_tok
            metrics["total_tokens"] += t_tok
            logger.info(
                "[GROQ_CALL] model=%s api_ms=%.1f wait_ms=%.1f prompt_tok=%d comp_tok=%d total_tok=%d attempt=%d",
                model, api_ms, wait_ms, p_tok, c_tok, t_tok, attempt + 1,
            )
            return resp
        except Exception as error:
            last_error = error
            metrics["errors"].append(f"{type(error).__name__}({getattr(error, 'status_code', '?')}): {str(error)[:120]}")
            logger.warning(
                "[GROQ_ERR] model=%s attempt=%d/%d status=%s err=%s",
                model, attempt + 1, retries + 1, getattr(error, "status_code", None), str(error)[:200],
            )
            err_low = str(error).lower()
            if getattr(error, "status_code", None) == 400 and "json_validate_failed" in err_low and use_server_json and attempt < retries:
                # Server-side JSON validator rejected model output (e.g. unicode/quotes):
                # fall back immediately to standard completion + client _parse_json_object/json_repair.
                use_server_json = False
                metrics["api_retries"] += 1
                metrics["json_retries"] = int(metrics.get("json_retries") or 0) + 1
                continue
            if attempt >= retries or not _is_retryable_groq_error(error):
                break
            metrics["api_retries"] += 1
            sleep_s = _retry_after_seconds(error, attempt)
            metrics["retry_sleep_ms"] += sleep_s * 1000.0
            time.sleep(sleep_s)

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
        current_json_mode = json_mode
        last_error: Exception | None = None
        raw: str | None = None

        for attempt in range(max_retries + 1):
            raw = None
            try:
                completion = request_groq_completion(
                    model=self.model,
                    messages=messages,
                    temperature=temperature,
                    json_mode=current_json_mode,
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
                get_agent_metrics()["json_retries"] += 1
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
                # Groq server-side JSON mode occasionally rejects valid-ish model output
                # (e.g. `json_validate_failed`). Fall back to client-side JSON parsing + json_repair.
                if current_json_mode and "json_validate_failed" in str(e):
                    get_agent_metrics()["json_retries"] += 1
                    current_json_mode = False
                    current_completion_tokens = min(int(current_completion_tokens * 1.5), 8000)
                    logger.warning(
                        "[%s] Groq server json_validate_failed on attempt %d; retrying with client-side JSON parsing.",
                        self.name,
                        attempt + 1,
                    )
                    continue
                break

        raw_snippet = (raw or "").strip()
        if len(raw_snippet) > 800:
            raw_snippet = raw_snippet[:800] + "... [truncated]"
        raise AgentError(
            self.name,
            f"LLM call failed after {max_retries + 1} attempts: {last_error}\nRaw model response:\n{raw_snippet or '(None)'}",
        )

    def call_search(self, query: str, max_results: int = 5, *, category: str = "general") -> list[dict[str, Any]]:
        from app.services.search_service import search_web

        t0 = time.perf_counter()
        sr = search_web(query, max_results=max_results, category=category)
        ms = (time.perf_counter() - t0) * 1000.0
        m = get_agent_metrics()
        m["search_calls"] += 1
        m["search_ms"] += ms
        m["search_provider"] = sr.provider
        if sr.degraded:
            m["search_degraded"] = True
            m["search_reason"] = sr.reason
        return sr.results