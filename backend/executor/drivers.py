"""Pluggable agent execution drivers for Virtual AI Office v2.

Supports three interchangeable backends:
1. ``CLIDriver``: Runs a local coding CLI (``claude``, ``gemini``, or a
   user-configured command template) as an async subprocess and streams
   stdout/stderr line by line into the office UI.
2. ``OpenAICompatDriver``: Calls any OpenAI-compatible ``/chat/completions``
   endpoint (OpenAI, FreeLLMAPI, OpenRouter, Ollama).
3. ``DemoDriver``: Fast, realistic interactive simulation that produces
   structured task plans, writes real deliverable files inside the task's
   git worktree (so genuine ``git diff`` output appears in the Diff Viewer),
   and exercises the Review/QA retry and HITL escalation loops.
"""

from __future__ import annotations

import asyncio
import json
import os
import shlex
import shutil
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import urlparse

import httpx

from backend.executor.workspace_tools import (
    WorkspaceToolset,
    build_repo_primer,
    check_syntax,
    extract_tool_calls,
    get_openai_tools,
)

LogCallback = Callable[[str], Awaitable[None]]


@dataclass
class AgentRunResult:
    success: bool
    output: str
    summary: str
    tokens_used: int = 0
    error: Optional[str] = None
    data: Optional[dict] = None


def detect_available_drivers(settings: Optional[dict[str, str]] = None) -> dict:
    """Inspect the local machine for available coding CLIs and API settings."""
    settings = settings or {}
    claude_path = shutil.which("claude")
    gemini_path = shutil.which("gemini")
    codex_path = shutil.which("codex")
    git_path = shutil.which("git")
    custom_cli = (settings.get("cli_command") or "").strip()
    api_key = (settings.get("api_key") or "").strip()
    api_base_url = (settings.get("api_base_url") or "").strip()
    default_driver = (settings.get("default_driver") or "demo").strip()

    cli_available = bool(claude_path or gemini_path or codex_path or custom_cli)
    api_available = bool(api_key and api_base_url)

    active = default_driver
    if active == "auto":
        if cli_available:
            active = "cli"
        elif api_available:
            active = "api"
        else:
            active = "demo"

    return {
        "claude": claude_path,
        "gemini": gemini_path,
        "codex": codex_path,
        "git": git_path,
        "custom_cli": custom_cli,
        "cli_available": cli_available,
        "api_available": api_available,
        "demo_available": True,
        "default_driver": default_driver,
        "resolved_mode": active,
    }


def _resolve_cli_command(
    command_template: str,
    prompt: str,
    settings: dict[str, str],
) -> list[str]:
    """Turn a command template or auto-detected CLI into argv list."""
    template = (command_template or settings.get("cli_command") or "").strip()
    if not template:
        if shutil.which("claude"):
            return ["claude", "-p", prompt]
        if shutil.which("gemini"):
            return ["gemini", "-p", prompt]
        if shutil.which("codex"):
            return ["codex", prompt]
        raise RuntimeError(
            "No local coding CLI found (claude/gemini/codex). Configure a custom "
            "CLI command in Settings or switch to API/Demo mode."
        )

    parts = shlex.split(template, posix=os.name != "nt")
    # Strip surrounding quotes on Windows split if present.
    parts = [p.strip('"') if len(p) >= 2 and p[0] == '"' and p[-1] == '"' else p for p in parts]
    if any("{prompt}" in p for p in parts):
        return [p.replace("{prompt}", prompt) for p in parts]
    return [*parts, prompt]


class CLIDriver:
    """Async subprocess driver for local coding CLIs."""

    def __init__(self, settings: dict[str, str], command_template: str = "", timeout: int = 300):
        self.settings = settings
        self.command_template = command_template
        self.timeout = timeout

    async def run(
        self,
        prompt: str,
        cwd: str,
        system_prompt: str,
        on_log: LogCallback,
        **_: object,
    ) -> AgentRunResult:
        full_prompt = f"{system_prompt}\n\n{prompt}" if system_prompt else prompt
        try:
            argv = _resolve_cli_command(self.command_template, full_prompt, self.settings)
        except Exception as exc:
            return AgentRunResult(success=False, output="", summary=str(exc), error=str(exc))

        await on_log(f"$ {' '.join(argv[:3])} ...")
        proc = None
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv,
                cwd=cwd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            lines: list[str] = []

            async def _read_stream() -> None:
                assert proc.stdout is not None
                while True:
                    raw = await proc.stdout.readline()
                    if not raw:
                        break
                    line = raw.decode("utf-8", errors="replace").rstrip()
                    lines.append(line)
                    if line:
                        await on_log(line)

            await asyncio.wait_for(_read_stream(), timeout=self.timeout)
            rc = await proc.wait()
            output = "\n".join(lines)
            tokens = max(1, (len(full_prompt) + len(output)) // 4)
            if rc != 0:
                return AgentRunResult(
                    success=False,
                    output=output,
                    summary=f"CLI exited with code {rc}",
                    tokens_used=tokens,
                    error=f"CLI exited with code {rc}",
                )
            summary = lines[-1][:240] if lines else "CLI task completed."
            return AgentRunResult(success=True, output=output, summary=summary, tokens_used=tokens)
        except asyncio.TimeoutError:
            if proc is not None and proc.returncode is None:
                try:
                    proc.kill()
                    await proc.wait()
                except Exception:
                    pass
            return AgentRunResult(
                success=False,
                output="",
                summary=f"CLI timed out after {self.timeout}s",
                error="timeout",
            )
        except Exception as exc:
            if proc is not None and proc.returncode is None:
                try:
                    proc.kill()
                    await proc.wait()
                except Exception:
                    pass
            return AgentRunResult(
                success=False,
                output="",
                summary=f"CLI failed: {exc}",
                error=str(exc),
            )


def validate_api_base_url(base_url: str) -> str:
    """Validate that ``base_url`` uses http/https and includes a network host."""
    url = (base_url or "").strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(
            "Invalid API base URL: must start with http:// or https:// and include a host."
        )
    return url


async def fetch_openai_models(base_url: str, api_key: str, timeout: int = 15) -> dict:
    """Fetch available models from an OpenAI-compatible ``/models`` endpoint (e.g. FreeLLMAPI)."""
    raw_url = (base_url or "http://127.0.0.1:31415/v1").strip()
    try:
        url = validate_api_base_url(raw_url)
    except ValueError as exc:
        return {"ok": False, "models": [], "error": str(exc)}

    headers = {}
    if (api_key or "").strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(f"{url}/models", headers=headers)
        if resp.status_code == 401:
            return {
                "ok": False,
                "models": [],
                "error": "Unauthorized (401): Please enter your FreeLLMAPI / API key.",
            }
        if resp.status_code >= 400:
            return {
                "ok": False,
                "models": [],
                "error": f"HTTP {resp.status_code} from {url}/models",
            }
        try:
            payload = resp.json()
        except ValueError:
            snippet = resp.text[:120].strip().replace("\n", " ")
            return {
                "ok": False,
                "models": [],
                "error": f"Non-JSON response from {url}/models: {snippet or 'empty body'}",
            }
        raw = payload.get("data", []) if isinstance(payload, dict) else []
        models = sorted(
            {str(item.get("id")) for item in raw if isinstance(item, dict) and item.get("id")}
        )
        return {"ok": True, "models": models, "error": None}
    except Exception as exc:
        return {"ok": False, "models": [], "error": str(exc)}


_PRIORITY_PROBE_MODELS = [
    "claude-sonnet-4-5",
    "claude-opus-4-5",
    "gpt-4.1",
    "gpt-4.1-mini",
    "gpt-4o",
    "gpt-4o-mini",
    "deepseek-v4-pro",
    "deepseek-v4-flash",
    "qwen3-coder",
    "gemini-2.5-flash",
    "auto",
]


async def probe_openai_models(base_url: str, api_key: str, timeout: float = 12.0) -> dict:
    """Concurrently probe candidate models and recommend best tiers."""
    fetched = await fetch_openai_models(base_url, api_key, timeout=int(max(5, timeout)))
    if not fetched.get("ok"):
        return {
            "ok": False,
            "results": [],
            "recommended": {},
            "error": fetched.get("error") or "Could not fetch models.",
        }

    available: list[str] = fetched.get("models") or []
    avail_set = set(available)
    candidates = [m for m in _PRIORITY_PROBE_MODELS if m in avail_set][:10]
    if not candidates:
        candidates = available[:6]

    url = validate_api_base_url((base_url or "http://127.0.0.1:31415/v1").strip())
    headers = {"Content-Type": "application/json"}
    if (api_key or "").strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"

    async def _probe_one(client: httpx.AsyncClient, model: str) -> dict[str, Any]:
        t0 = time.perf_counter()
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": "Reply OK"}],
            "max_tokens": 6,
        }
        try:
            resp = await client.post(f"{url}/chat/completions", json=payload, headers=headers)
            latency_ms = int((time.perf_counter() - t0) * 1000)
            ok = 200 <= resp.status_code < 300
            return {
                "model": model,
                "ok": ok,
                "status": resp.status_code,
                "latency_ms": latency_ms,
                "error": None if ok else f"HTTP {resp.status_code}",
            }
        except Exception as exc:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            return {
                "model": model,
                "ok": False,
                "status": 0,
                "latency_ms": latency_ms,
                "error": str(exc)[:80],
            }

    async with httpx.AsyncClient(timeout=timeout) as client:
        results = list(await asyncio.gather(*(_probe_one(client, m) for m in candidates)))

    passing = [r for r in results if r["ok"]]
    recommended: dict[str, str] = {}
    if passing:
        passing_names = {r["model"] for r in passing}
        fastest = min(passing, key=lambda r: r["latency_ms"])["model"]

        powerful = next(
            (
                m
                for m in (
                    "claude-sonnet-4-5",
                    "claude-opus-4-5",
                    "gpt-4.1",
                    "deepseek-v4-pro",
                    "gpt-4o",
                )
                if m in passing_names
            ),
            fastest,
        )
        balanced = next(
            (
                m
                for m in ("gpt-4.1-mini", "gpt-4o-mini", "claude-sonnet-4-5")
                if m in passing_names
            ),
            fastest,
        )
        recommended = {
            "api_model": powerful,
            "api_model_powerful": powerful,
            "api_model_balanced": balanced,
            "api_model_fast": fastest,
        }

    return {
        "ok": True,
        "results": results,
        "recommended": recommended,
        "error": None if passing else "No tested models returned HTTP 200.",
    }


def _compact_messages(messages: list[dict[str, Any]], keep_tail: int = 6) -> list[dict[str, Any]]:
    """Compact older bulky tool outputs to prevent O(N^2) prompt growth."""
    if len(messages) <= 2 + keep_tail:
        return messages
    head = messages[:2]
    tail = messages[-keep_tail:]
    middle: list[dict[str, Any]] = []
    for msg in messages[2:-keep_tail]:
        role = msg.get("role")
        content = msg.get("content")
        if role in ("tool", "user") and isinstance(content, str) and len(content) > 600:
            middle.append(
                {**msg, "content": content[:450] + "\n...[earlier tool output compacted]..."}
            )
        else:
            middle.append(msg)
    return head + middle + tail


class OpenAICompatDriver:
    """Calls any OpenAI-compatible ``/chat/completions`` endpoint (incl. FreeLLMAPI).

    Supports smart tier routing (``fast`` / ``balanced`` / ``powerful``) with
    automatic fallback across configured models.
    """

    def __init__(
        self,
        settings: dict[str, str],
        model: str = "",
        tier: str = "balanced",
        timeout: int = 120,
    ):
        self.base_url = (settings.get("api_base_url") or "http://127.0.0.1:31415/v1").rstrip("/")
        self.api_key = (settings.get("api_key") or "").strip()
        self.default_model = (settings.get("api_model") or "auto").strip()
        self.settings = settings
        self.explicit_model = (model or "").strip()
        self.tier = tier
        self.timeout = timeout

    def _model_candidates(self, stage: str = "") -> list[str]:
        """Build ordered deduplicated list of models to try."""
        stage_tier = self.tier
        if stage in ("chat", "qa"):
            stage_tier = "fast"
        elif stage in ("plan", "review"):
            stage_tier = "balanced"
        elif stage == "code":
            stage_tier = "powerful"

        candidates: list[str] = []
        if self.explicit_model:
            candidates.append(self.explicit_model)

        tier_order = [stage_tier, "balanced", "fast", "powerful"]
        for t in tier_order:
            m = (self.settings.get(f"api_model_{t}") or "").strip()
            if m and m not in candidates:
                candidates.append(m)

        if self.default_model and self.default_model not in candidates:
            candidates.append(self.default_model)
        if not candidates:
            candidates.append("auto")
        return candidates

    def _tool_system_prompt(self, stage: str, base_prompt: str, test_command: str) -> str:
        header = (
            base_prompt.strip()
            or "You are an expert software engineer at Sarwar Digital."
        )
        if stage == "plan":
            return (
                f"{header}\n\n"
                "You can inspect the repository before planning by emitting a JSON tool call:\n"
                '- {"tool": "list_files", "args": {"path": "."}}\n'
                '- {"tool": "search_text", "args": {"query": "...", "path": "."}}\n'
                '- {"tool": "read_file", "args": {"path": "routes/web.php", "start_line": 1, "end_line": 200}}\n\n'
                "When ready, respond with final JSON:\n"
                '{"tasks": [{"title": "...", "description": "...", "role": "Backend|Frontend|QA|...", "priority": "high|medium"}]}'
            )
        if stage == "review":
            return (
                f"{header}\n\n"
                "You may inspect files in the repository using JSON tool calls:\n"
                '- {"tool": "list_files", "args": {"path": "."}}\n'
                '- {"tool": "search_text", "args": {"query": "...", "path": "."}}\n'
                '- {"tool": "read_file", "args": {"path": "...", "start_line": 1, "end_line": 200}}\n\n'
                "When finished reviewing, emit:\n"
                '{"tool": "finish", "args": {"verdict": "approve" | "request_changes", "summary": "..."}}'
            )
        test_hint = (
            f'- {{"tool": "run_tests", "args": {{"filter_expr": ""}}}}  (runs: {test_command})\n'
            if test_command
            else ""
        )
        return (
            f"{header}\n\n"
            "You are working inside a real git worktree. Use JSON tool calls to inspect, edit, and test files:\n"
            '- {"tool": "list_files", "args": {"path": "."}}\n'
            '- {"tool": "search_text", "args": {"query": "...", "path": "."}}\n'
            '- {"tool": "read_file", "args": {"path": "...", "start_line": 1, "end_line": 220}}\n'
            '- {"tool": "write_file", "args": {"path": "path/to/file", "content": "..."}}\n'
            '- {"tool": "edit_file", "args": {"path": "path/to/file", "target": "exact old", "replacement": "new"}}\n'
            f"{test_hint}"
            '- {"tool": "finish", "args": {"summary": "concise summary of changes and test result"}}\n\n'
            "Always emit valid JSON for each action (one object or {\"calls\": [...]}). "
            "Never claim files were edited without calling write_file or edit_file."
        )

    @staticmethod
    def _try_parse_tasks_json(content: str) -> Optional[list[dict]]:
        if not content:
            return None
        decoder = json.JSONDecoder()
        idx = 0
        while idx < len(content):
            brace = content.find("{", idx)
            if brace == -1:
                break
            try:
                obj, end_idx = decoder.raw_decode(content, brace)
                if isinstance(obj, dict) and isinstance(obj.get("tasks"), list) and obj["tasks"]:
                    return obj["tasks"]
                idx = max(brace + 1, end_idx)
            except json.JSONDecodeError:
                idx = brace + 1
        return None

    async def _post_completion(
        self,
        client: httpx.AsyncClient,
        headers: dict[str, str],
        candidates: list[str],
        messages: list[dict[str, Any]],
        on_log: LogCallback,
        *,
        tools: Optional[list[dict[str, Any]]] = None,
    ) -> tuple[bool, dict, str, int, str]:
        """Post chat completion with tier fallback and optional native tool calling."""
        last_error = "No models configured."
        for idx, model in enumerate(candidates):
            await on_log(f"Routing via {self.base_url} → model '{model}'...")
            payload: dict[str, Any] = {
                "model": model,
                "messages": messages,
                "temperature": 0.2,
            }
            use_tools_for_call = bool(tools)
            if use_tools_for_call:
                payload["tools"] = tools
                payload["tool_choice"] = "auto"
            try:
                resp = None
                for retry_idx in range(2):
                    resp = await client.post(
                        f"{self.base_url}/chat/completions",
                        json=payload,
                        headers=headers,
                    )
                    if resp.status_code in (429, 502, 503) and retry_idx == 0:
                        await on_log(
                            f"Transient HTTP {resp.status_code} on '{model}', retrying in 0.5s..."
                        )
                        await asyncio.sleep(0.5)
                        continue
                    if (
                        use_tools_for_call
                        and resp.status_code in (400, 422)
                        and retry_idx == 0
                    ):
                        await on_log(
                            f"Model '{model}' rejected native tools (HTTP {resp.status_code}); retrying with JSON prompt mode..."
                        )
                        payload.pop("tools", None)
                        payload.pop("tool_choice", None)
                        use_tools_for_call = False
                        continue
                    break
                assert resp is not None
                resp.raise_for_status()
                data = resp.json()
                choices = data.get("choices") or []
                msg = (choices[0].get("message") or {}) if choices else {}
                content = (
                    msg.get("content")
                    or msg.get("reasoning_content")
                    or ""
                ).strip()
                usage = data.get("usage", {})
                tokens = int(
                    usage.get("total_tokens", max(1, (len(str(messages)) + len(content)) // 4))
                )
                return True, msg, content, tokens, ""
            except Exception as exc:
                last_error = f"Model '{model}' failed: {exc}"
                if idx < len(candidates) - 1:
                    await on_log(f"{last_error} — falling back to '{candidates[idx + 1]}'...")
                continue
        return False, {}, "", 0, last_error

    async def run(
        self,
        prompt: str,
        cwd: str,
        system_prompt: str,
        on_log: LogCallback,
        *,
        stage: str = "code",
        test_command: str = "",
        **_: object,
    ) -> AgentRunResult:
        if not self.api_key:
            msg = "API key is not configured. Open Settings -> FreeLLMAPI to paste your key."
            return AgentRunResult(success=False, output="", summary=msg, error=msg)

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        candidates = self._model_candidates(stage)
        use_tools = stage in ("plan", "code", "review") and bool(cwd and os.path.isdir(cwd))

        if not use_tools:
            messages = [
                {
                    "role": "system",
                    "content": system_prompt or "You are an expert software engineer at Sarwar Digital.",
                },
                {"role": "user", "content": prompt},
            ]
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                ok, _, content, tokens, err = await self._post_completion(
                    client, headers, candidates, messages, on_log
                )
            if not ok:
                return AgentRunResult(success=False, output="", summary=err, error=err)
            await on_log(content[:300] + ("..." if len(content) > 300 else ""))
            return AgentRunResult(
                success=True,
                output=content,
                summary=content.splitlines()[0][:240] if content else "Completed.",
                tokens_used=tokens,
            )

        max_steps = 30 if stage == "code" else (8 if stage == "plan" else 6)
        toolset = WorkspaceToolset(
            cwd,
            allow_writes=(stage == "code"),
            test_command=test_command if stage == "code" else "",
        )
        initial_prompt = prompt
        if stage in ("plan", "code"):
            primer = build_repo_primer(cwd)
            if primer:
                initial_prompt = f"{primer}\n\n=== TASK ===\n{prompt}"

        openai_tools = get_openai_tools(stage, has_tests=bool(test_command and stage == "code"))
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self._tool_system_prompt(stage, system_prompt, test_command)},
            {"role": "user", "content": initial_prompt},
        ]
        total_tokens = 0
        last_content = ""
        nudge_sent = False

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for step in range(1, max_steps + 1):
                req_messages = _compact_messages(messages, keep_tail=6)
                ok, msg_obj, content, tokens, err = await self._post_completion(
                    client, headers, candidates, req_messages, on_log, tools=openai_tools
                )
                total_tokens += tokens
                if not ok:
                    return AgentRunResult(
                        success=False,
                        output=last_content,
                        summary=err,
                        tokens_used=total_tokens,
                        error=err,
                    )
                last_content = content
                calls = extract_tool_calls(content, msg_obj)

                if not calls:
                    # For plan stage, check if model returned final tasks JSON directly.
                    if stage == "plan":
                        parsed_tasks = self._try_parse_tasks_json(content)
                        if parsed_tasks:
                            await on_log(f"[Plan] Decomposed into {len(parsed_tasks)} tasks.")
                            return AgentRunResult(
                                success=True,
                                output=content,
                                summary=f"Planned {len(parsed_tasks)} tasks.",
                                tokens_used=total_tokens,
                                data={"tasks": parsed_tasks},
                            )
                    # Backwards-compatible single-turn fallback on step 1 or completion
                    await on_log(content[:300] + ("..." if len(content) > 300 else ""))
                    return AgentRunResult(
                        success=True,
                        output=content,
                        summary=content.splitlines()[0][:240] if content else "Completed.",
                        tokens_used=total_tokens,
                    )

                native_tool_calls = msg_obj.get("tool_calls") if isinstance(msg_obj, dict) else None
                use_native_replies = bool(
                    isinstance(native_tool_calls, list)
                    and native_tool_calls
                    and all(bool(c.get("id")) for c in calls)
                )
                if use_native_replies:
                    messages.append(
                        {
                            "role": "assistant",
                            "content": content or "",
                            "tool_calls": native_tool_calls,
                        }
                    )
                else:
                    messages.append(
                        {"role": "assistant", "content": content or json.dumps({"calls": calls})}
                    )

                observations: list[str] = []
                tool_replies: list[dict[str, Any]] = []
                for call in calls:
                    tool_name = call["tool"]
                    args = call["args"]
                    call_id = call.get("id")
                    if tool_name == "finish":
                        summary = str(args.get("summary") or "Completed.").strip()
                        if stage == "review":
                            verdict = str(args.get("verdict") or "approve").strip().lower()
                            approved = verdict != "request_changes"
                            await on_log(f"[Review] {verdict}: {summary[:180]}")
                            return AgentRunResult(
                                success=approved,
                                output=summary,
                                summary=summary[:240],
                                tokens_used=total_tokens,
                            )
                        if stage == "code" and toolset.modified_files and step < max_steps:
                            syn_ok, syn_msg = check_syntax(
                                cwd, toolset.modified_files, test_command=test_command
                            )
                            if not syn_ok:
                                err_obs = (
                                    f"SYNTAX CHECK FAILED before finish. Fix these errors and retry finish:\n{syn_msg}"
                                )
                                await on_log(f"[Syntax] FAILED: {syn_msg[:180]}")
                                if use_native_replies and call_id:
                                    tool_replies.append(
                                        {"role": "tool", "tool_call_id": call_id, "content": err_obs[:6000]}
                                    )
                                else:
                                    observations.append(err_obs)
                                continue
                            await on_log("[Syntax] OK")
                        await on_log(f"[Finish] {summary[:220]}")
                        return AgentRunResult(
                            success=True,
                            output=summary,
                            summary=summary[:240],
                            tokens_used=total_tokens,
                            data={"modified_files": list(toolset.modified_files)},
                        )

                    arg_preview = str(args.get("path") or args.get("query") or args.get("filter_expr") or "")[:60]
                    await on_log(f"[Tool {step}/{max_steps}] {tool_name}({arg_preview!r})")
                    obs = await toolset.dispatch(tool_name, args)
                    if tool_name == "run_tests":
                        first_line = obs.splitlines()[0] if obs else ""
                        await on_log(f"[Test] {first_line}")
                    if use_native_replies and call_id:
                        tool_replies.append(
                            {"role": "tool", "tool_call_id": call_id, "content": obs[:6000]}
                        )
                    else:
                        observations.append(f"Tool '{tool_name}' result:\n{obs[:6000]}")

                if use_native_replies:
                    messages.extend(tool_replies)
                elif observations:
                    messages.append({"role": "user", "content": "\n\n".join(observations)})

                if (
                    stage == "code"
                    and not nudge_sent
                    and step >= int(max_steps * 0.6)
                    and not toolset.modified_files
                ):
                    nudge_sent = True
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "Reminder: you have used over 60% of your tool steps without modifying any files. "
                                "Stop exploring and start implementing changes with write_file or edit_file now."
                            ),
                        }
                    )

        summary = (
            f"Reached max tool steps ({max_steps}). Modified files: {', '.join(toolset.modified_files) or 'none'}."
        )
        await on_log(summary)
        return AgentRunResult(
            success=bool(toolset.modified_files) if stage == "code" else True,
            output=last_content or summary,
            summary=summary[:240],
            tokens_used=total_tokens,
            data={"modified_files": list(toolset.modified_files)},
        )


class DemoDriver:
    """Interactive simulation driver that creates real git-diffable artifacts."""

    def __init__(self, step_delay: float = 0.35):
        self.step_delay = step_delay

    async def run(
        self,
        prompt: str,
        cwd: str,
        system_prompt: str,
        on_log: LogCallback,
        *,
        stage: str = "code",
        task_id: str = "task-1",
        task_title: str = "Implement feature",
        requirement: str = "",
        attempt: int = 1,
        diff_text: str = "",
        agent_name: str = "Agent",
        agent_role: str = "Engineer",
        **_: object,
    ) -> AgentRunResult:
        if stage == "plan":
            await on_log(f"[{agent_name}] Analyzing requirement in War & Meeting Room...")
            await asyncio.sleep(self.step_delay)
            short_req = (requirement or prompt).strip()
            req_lower = short_req.lower()
            snippet = short_req[:72]
            third_role = "UI/UX"
            third_label = "UI/UX design & responsive polish"
            if any(k in req_lower for k in ("deploy", "docker", "ci", "server", "secret", "credential")):
                third_role = "DevOps"
                third_label = "Deployment & security configuration"
            elif any(k in req_lower for k in ("database", "sql", "schema", "migration")):
                third_role = "Database"
                third_label = "Database schema & index tuning"
            elif any(k in req_lower for k in ("mobile", "android", "ios", "app")):
                third_role = "Mobile"
                third_label = "Mobile client integration"
            elif any(k in req_lower for k in ("ai", "llm", "ml", "rag")):
                third_role = "AI/ML"
                third_label = "AI/ML pipeline & evaluation"

            tasks = [
                {
                    "title": f"Backend API & logic for: {snippet}",
                    "description": (
                        f"Design and implement backend logic, validation, and data persistence "
                        f"for requirement: {short_req}"
                    ),
                    "role": "Backend",
                    "priority": "high",
                },
                {
                    "title": f"Frontend components & flow for: {snippet}",
                    "description": (
                        f"Build responsive UI components and wire them to backend endpoints "
                        f"for requirement: {short_req}"
                    ),
                    "role": "Frontend",
                    "priority": "medium",
                },
                {
                    "title": f"{third_label} for: {snippet}",
                    "description": (
                        f"Deliver {third_label.lower()} and handover notes for requirement: {short_req}"
                    ),
                    "role": third_role,
                    "priority": "medium",
                },
            ]
            plan_json = json.dumps({"tasks": tasks}, indent=2)
            await on_log(f"[{agent_name}] Created {len(tasks)} tasks across departments and assigned owners.")
            return AgentRunResult(
                success=True,
                output=plan_json,
                summary=f"Planned {len(tasks)} tasks for '{snippet}'",
                tokens_used=120,
                data={"tasks": tasks},
            )

        if stage == "chat":
            await asyncio.sleep(self.step_delay * 0.5)
            reply = (
                f"Understood, Sojol! As {agent_role}, I'll factor \"{prompt[:120]}\" "
                f"into my work. (Currently in Demo Mode — paste your FreeLLMAPI key in Settings to switch live.)"
            )
            await on_log(reply)
            return AgentRunResult(
                success=True,
                output=reply,
                summary=reply[:180],
                tokens_used=35,
            )

        if stage == "code":
            await on_log(f"[{agent_name}] Opening workspace: {cwd}")
            await asyncio.sleep(self.step_delay)
            deliverable_dir = os.path.join(cwd, "virtual_office_deliverables")
            os.makedirs(deliverable_dir, exist_ok=True)
            file_path = os.path.join(deliverable_dir, f"{task_id}.md")
            content = (
                f"# {task_title}\n\n"
                f"- **Task ID:** `{task_id}`\n"
                f"- **Owner:** {agent_name} ({agent_role})\n"
                f"- **Attempt:** {attempt}\n\n"
                f"## Implementation Notes (Demo Mode)\n"
                f"Drafted solution plan and code scaffold for:\n\n"
                f"> {prompt[:400]}\n\n"
                f"### Next Steps\n"
                f"- Review diff against repository conventions.\n"
                f"- Run automated verification tests.\n"
            )
            if attempt > 1:
                content += f"\n### Retry Fix (Attempt {attempt})\nAddressed review/QA feedback and tightened edge-case handling.\n"
            with open(file_path, "w", encoding="utf-8") as fh:
                fh.write(content)
            await on_log(f"[{agent_name}] Wrote deliverable virtual_office_deliverables/{task_id}.md (attempt {attempt})")
            await asyncio.sleep(self.step_delay)
            return AgentRunResult(
                success=True,
                output=f"Updated virtual_office_deliverables/{task_id}.md",
                summary=f"Implemented {task_title} (attempt {attempt})",
                tokens_used=180,
            )

        if stage == "review":
            await on_log(f"[{agent_name}] Inspecting git diff ({len(diff_text)} bytes)...")
            await asyncio.sleep(self.step_delay)
            # Demonstrate a realistic catch-and-fix cycle on the very first attempt of a task
            # containing "fix" or "bug" or ending with "-1" when it hasn't retried yet.
            needs_revision = (attempt == 1 and task_id.endswith("-1"))
            if needs_revision:
                note = (
                    f"Changes requested: add explicit edge-case note and verify error "
                    f"handling in {task_title}."
                )
                await on_log(f"[{agent_name}] {note}")
                return AgentRunResult(success=False, output=note, summary=note, tokens_used=90)
            note = f"Code review approved for {task_title}. Clean minimal diff, no regressions spotted."
            await on_log(f"[{agent_name}] {note}")
            return AgentRunResult(success=True, output=note, summary=note, tokens_used=85)

        if stage == "qa":
            await on_log(f"[{agent_name}] Running automated checks for {task_title}...")
            await asyncio.sleep(self.step_delay)
            req_lower = (requirement or prompt).lower()
            if any(k in req_lower for k in ("secret", "credential", "api_key", "prod deploy")) and attempt == 1:
                note = (
                    "QA blocked: task requires production credentials or secret "
                    "configuration that only a human can confirm."
                )
                await on_log(f"[{agent_name}] {note}")
                return AgentRunResult(
                    success=False,
                    output=note,
                    summary=note,
                    tokens_used=60,
                    data={"escalate": True},
                )
            note = f"QA passed for {task_title}: all checks green on attempt {attempt}."
            await on_log(f"[{agent_name}] {note}")
            return AgentRunResult(success=True, output=note, summary=note, tokens_used=75)

        return AgentRunResult(success=True, output="Done", summary="Done", tokens_used=20)


def build_driver(
    driver_mode: str,
    settings: dict[str, str],
    agent: Optional[dict] = None,
    step_delay: float = 0.35,
):
    """Instantiate the appropriate driver for an agent/project."""
    agent_driver = (agent or {}).get("driver", "auto")
    effective = driver_mode if driver_mode and driver_mode != "auto" else agent_driver
    if effective == "auto":
        effective = detect_available_drivers(settings)["resolved_mode"]
    if effective == "cli":
        return CLIDriver(
            settings=settings,
            command_template=(agent or {}).get("cli_command", ""),
        )
    if effective == "api":
        return OpenAICompatDriver(
            settings=settings,
            model=(agent or {}).get("model", ""),
        )
    return DemoDriver(step_delay=step_delay)
