"""Sandboxed workspace toolset for real agentic file editing and test runs.

All paths are strictly confined to ``workspace_root``. Access to ``.git``,
``.worktrees``, and ``.env`` secrets (except reading ``.env.example``) is
blocked so autonomous AI employees can safely inspect, edit, and test real
code repositories inside isolated git worktrees.
"""

from __future__ import annotations

import asyncio
import json
import os
import py_compile
import re
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Any, Optional

IGNORED_DIRS = {
    ".git",
    ".worktrees",
    "vendor",
    "node_modules",
    "storage",
    "__pycache__",
    ".pytest_cache",
    "dist",
    "build",
}

FILTER_SAFE_RE = re.compile(r"^[A-Za-z0-9_:\\-]+$")


def _is_env_secret(rel_parts: tuple[str, ...], for_write: bool) -> bool:
    for part in rel_parts:
        low = part.lower()
        if low == ".env.example":
            if for_write:
                return True
            continue
        if low == ".env" or low.startswith(".env."):
            return True
    return False


def _resolve_safe_path(
    workspace_root: Path,
    rel_path: str,
    *,
    for_write: bool = False,
) -> Path:
    root = workspace_root.resolve()
    raw = (rel_path or ".").strip().replace("\\", "/")
    if not raw:
        raw = "."
    # Reject absolute paths outside root cleanly
    candidate = Path(raw)
    target = (candidate if candidate.is_absolute() else root / candidate).resolve()
    if not target.is_relative_to(root):
        raise ValueError(f"Path '{rel_path}' escapes workspace root.")

    rel = target.relative_to(root)
    parts = rel.parts
    if parts and parts[0].lower() in (".git", ".worktrees"):
        raise ValueError(f"Access to '{parts[0]}' is blocked.")
    if _is_env_secret(parts, for_write=for_write):
        raise ValueError(f"Access to secret file '{rel_path}' is blocked.")
    if for_write and parts and parts[0].lower() in ("vendor", "node_modules"):
        raise ValueError(f"Writes inside '{parts[0]}/' are blocked.")
    return target


class WorkspaceToolset:
    """File exploration, editing, and test execution tools bound to one workspace."""

    def __init__(
        self,
        workspace_root: str,
        *,
        allow_writes: bool = False,
        test_command: str = "",
    ):
        self.root = Path(workspace_root).resolve()
        self.allow_writes = allow_writes
        self.test_command = (test_command or "").strip()
        self.modified_files: list[str] = []

    def _record_modified(self, target: Path) -> str:
        rel = target.relative_to(self.root).as_posix()
        if rel not in self.modified_files:
            self.modified_files.append(rel)
        return rel

    def list_files(self, path: str = ".", max_entries: int = 160) -> str:
        target = _resolve_safe_path(self.root, path, for_write=False)
        if not target.exists():
            return f"Error: Directory '{path}' does not exist."
        if target.is_file():
            return target.relative_to(self.root).as_posix()

        cap = max(1, min(int(max_entries or 160), 400))
        results: list[str] = []
        for dirpath, dirnames, filenames in os.walk(target):
            rel_dir = Path(dirpath).resolve().relative_to(self.root)
            dirnames[:] = sorted(
                d
                for d in dirnames
                if d not in IGNORED_DIRS
                and not (rel_dir.parts == ("bootstrap",) and d == "cache")
            )
            for fn in sorted(filenames):
                if fn.lower() == ".env" or (
                    fn.lower().startswith(".env.") and fn.lower() != ".env.example"
                ):
                    continue
                full = Path(dirpath) / fn
                results.append(full.relative_to(self.root).as_posix())
                if len(results) >= cap:
                    results.append(f"... (truncated at {cap} entries)")
                    return "\n".join(results)
        return "\n".join(results) if results else "(no files found)"

    def search_text(self, query: str, path: str = ".") -> str:
        if not query or not str(query).strip():
            return "Error: 'query' cannot be empty."
        target = _resolve_safe_path(self.root, path, for_write=False)
        if not target.exists():
            return f"Error: Path '{path}' does not exist."

        q = str(query)
        try:
            pattern = re.compile(q, re.IGNORECASE)
        except re.error:
            pattern = re.compile(re.escape(q), re.IGNORECASE)

        matches: list[str] = []
        file_iter = [target] if target.is_file() else []
        if target.is_dir():
            for dirpath, dirnames, filenames in os.walk(target):
                rel_dir = Path(dirpath).resolve().relative_to(self.root)
                dirnames[:] = sorted(
                    d
                    for d in dirnames
                    if d not in IGNORED_DIRS
                    and not (rel_dir.parts == ("bootstrap",) and d == "cache")
                )
                for fn in sorted(filenames):
                    file_iter.append(Path(dirpath) / fn)

        for fpath in file_iter:
            try:
                rel = fpath.resolve().relative_to(self.root)
            except ValueError:
                continue
            if _is_env_secret(rel.parts, for_write=False):
                continue
            try:
                if fpath.stat().st_size > 512 * 1024:
                    continue
                text = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for idx, line in enumerate(text.splitlines(), start=1):
                if pattern.search(line):
                    matches.append(f"{rel.as_posix()}:{idx}: {line.strip()[:180]}")
                    if len(matches) >= 50:
                        matches.append("... (truncated at 50 matches)")
                        return "\n".join(matches)
        return "\n".join(matches) if matches else f"(no matches for {q!r})"

    def read_file(self, path: str, start_line: int = 1, end_line: int = 220) -> str:
        target = _resolve_safe_path(self.root, path, for_write=False)
        if not target.exists() or not target.is_file():
            return f"Error: File '{path}' does not exist."
        try:
            lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as exc:
            return f"Error reading '{path}': {exc}"
        total = len(lines)
        start = max(1, int(start_line or 1))
        end = max(start, min(int(end_line or (start + 219)), start + 399, total if total > 0 else 1))
        if total == 0:
            return f"({path}: empty file, 0 lines)"
        snippet = "\n".join(f"{i}: {lines[i - 1]}" for i in range(start, end + 1))
        return f"=== {path} (lines {start}-{end} of {total}) ===\n{snippet}"

    def write_file(self, path: str, content: str) -> str:
        if not self.allow_writes:
            return "Error: write_file is disabled in read-only stage."
        target = _resolve_safe_path(self.root, path, for_write=True)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(str(content), encoding="utf-8")
        except OSError as exc:
            return f"Error writing '{path}': {exc}"
        rel = self._record_modified(target)
        return f"OK: wrote {len(str(content))} chars to {rel}"

    def edit_file(self, path: str, target: str, replacement: str) -> str:
        if not self.allow_writes:
            return "Error: edit_file is disabled in read-only stage."
        if not target:
            return "Error: 'target' cannot be empty."
        file_path = _resolve_safe_path(self.root, path, for_write=True)
        if not file_path.exists() or not file_path.is_file():
            return f"Error: File '{path}' does not exist."
        try:
            text = file_path.read_text(encoding="utf-8")
        except OSError as exc:
            return f"Error reading '{path}': {exc}"
        count = text.count(target)
        if count == 0:
            return f"Error: Target snippet not found in '{path}'."
        updated = text.replace(target, replacement)
        try:
            file_path.write_text(updated, encoding="utf-8")
        except OSError as exc:
            return f"Error writing '{path}': {exc}"
        rel = self._record_modified(file_path)
        return f"OK: replaced {count} occurrence(s) in {rel}"

    async def run_tests(self, filter_expr: str = "") -> str:
        if not self.allow_writes:
            return "Error: run_tests is disabled in read-only stage."
        if not self.test_command:
            return "Error: No test_command configured for this project."
        cmd = self.test_command
        filt = (filter_expr or "").strip()
        if filt:
            if not FILTER_SAFE_RE.match(filt):
                return f"Error: Unsafe filter_expr '{filt}'."
            low = cmd.lower()
            if "artisan" in low or "phpunit" in low:
                cmd = f"{cmd} --filter {filt}"
            elif "pytest" in low:
                cmd = f"{cmd} -k {filt}"

        proc = None
        try:
            proc = await asyncio.create_subprocess_shell(
                cmd,
                cwd=str(self.root),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            out_bytes, _ = await asyncio.wait_for(proc.communicate(), timeout=120)
            out = out_bytes.decode("utf-8", errors="replace").strip()
            tail = "\n".join(out.splitlines()[-70:])
            return f"EXIT_CODE: {proc.returncode}\n{tail}"
        except asyncio.TimeoutError:
            if proc is not None and proc.returncode is None:
                try:
                    proc.kill()
                    await proc.wait()
                except Exception:
                    pass
            return "EXIT_CODE: TIMEOUT\nTest command timed out after 120s."
        except Exception as exc:
            return f"EXIT_CODE: ERROR\n{exc}"

    async def dispatch(self, tool_name: str, args: dict[str, Any]) -> str:
        name = (tool_name or "").strip()
        try:
            if name == "list_files":
                return self.list_files(
                    path=str(args.get("path", ".")),
                    max_entries=int(args.get("max_entries", 160)),
                )
            if name == "search_text":
                return self.search_text(
                    query=str(args.get("query", "")),
                    path=str(args.get("path", ".")),
                )
            if name == "read_file":
                return self.read_file(
                    path=str(args.get("path", "")),
                    start_line=int(args.get("start_line", 1)),
                    end_line=int(args.get("end_line", 220)),
                )
            if name == "write_file":
                return self.write_file(
                    path=str(args.get("path", "")),
                    content=str(args.get("content", "")),
                )
            if name == "edit_file":
                return self.edit_file(
                    path=str(args.get("path", "")),
                    target=str(args.get("target", "")),
                    replacement=str(args.get("replacement", "")),
                )
            if name == "run_tests":
                return await self.run_tests(filter_expr=str(args.get("filter_expr", "")))
            return f"Error: Unknown tool '{name}'."
        except ValueError as exc:
            return f"Error: {exc}"
        except Exception as exc:
            return f"Error executing '{name}': {exc}"


def _extract_from_obj(obj: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if not isinstance(obj, dict):
        return found
    if isinstance(obj.get("calls"), list):
        for item in obj["calls"]:
            if isinstance(item, dict) and isinstance(item.get("tool"), str):
                args = item.get("args") if isinstance(item.get("args"), dict) else {}
                found.append({"tool": item["tool"], "args": args})
        return found
    if isinstance(obj.get("tool"), str):
        args = obj.get("args") if isinstance(obj.get("args"), dict) else {}
        found.append({"tool": obj["tool"], "args": args})
    return found


def extract_tool_calls(
    content: str,
    message_obj: Optional[dict[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Extract tool calls from native OpenAI tool_calls or JSON blocks in text."""
    if isinstance(message_obj, dict) and isinstance(message_obj.get("tool_calls"), list):
        native: list[dict[str, Any]] = []
        for tc in message_obj["tool_calls"]:
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") or {}
            name = fn.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            raw_args = fn.get("arguments", "{}")
            if isinstance(raw_args, dict):
                args = raw_args
            else:
                try:
                    parsed = json.loads(raw_args or "{}")
                    args = parsed if isinstance(parsed, dict) else {}
                except json.JSONDecodeError:
                    args = {}
            entry: dict[str, Any] = {"tool": name.strip(), "args": args}
            if tc.get("id"):
                entry["id"] = str(tc["id"])
            native.append(entry)
        if native:
            return native

    if not content:
        return []



    # 1. Check fenced ```json ... ``` blocks first
    for m in re.finditer(r"```(?:json)?\s*([\s\S]*?)```", content, re.IGNORECASE):
        block = m.group(1).strip()
        try:
            obj = json.loads(block)
        except json.JSONDecodeError:
            continue
        calls = _extract_from_obj(obj)
        if calls:
            return calls

    # 2. Scan raw JSON objects in prose
    decoder = json.JSONDecoder()
    idx = 0
    while idx < len(content):
        brace = content.find("{", idx)
        if brace == -1:
            break
        try:
            obj, end_idx = decoder.raw_decode(content, brace)
        except json.JSONDecodeError:
            idx = brace + 1
            continue
        calls = _extract_from_obj(obj)
        if calls:
            return calls
        idx = max(brace + 1, end_idx)
    return []


def get_openai_tools(stage: str, has_tests: bool = False) -> list[dict[str, Any]]:
    """Return OpenAI function-calling tool schemas for the given stage."""
    tools: list[dict[str, Any]] = [
        {
            "type": "function",
            "function": {
                "name": "list_files",
                "description": "List files inside the repository workspace (relative path).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Relative directory path, default '.'."},
                        "max_entries": {"type": "integer", "description": "Maximum files to return (default 160)."},
                    },
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "search_text",
                "description": "Search for a text or regex pattern across workspace files.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Search string or regex pattern."},
                        "path": {"type": "string", "description": "Relative directory or file path."},
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": "Read a line range from a file inside the workspace.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Relative file path."},
                        "start_line": {"type": "integer", "description": "1-indexed start line."},
                        "end_line": {"type": "integer", "description": "1-indexed end line (inclusive)."},
                    },
                    "required": ["path"],
                },
            },
        },
    ]

    if stage == "code":
        tools.extend(
            [
                {
                    "type": "function",
                    "function": {
                        "name": "write_file",
                        "description": "Create or overwrite a file in the workspace with full content.",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "path": {"type": "string", "description": "Relative file path."},
                                "content": {"type": "string", "description": "Complete file contents."},
                            },
                            "required": ["path", "content"],
                        },
                    },
                },
                {
                    "type": "function",
                    "function": {
                        "name": "edit_file",
                        "description": "Replace an exact snippet in an existing file.",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "path": {"type": "string", "description": "Relative file path."},
                                "target": {"type": "string", "description": "Exact existing text to replace."},
                                "replacement": {"type": "string", "description": "Replacement text."},
                            },
                            "required": ["path", "target", "replacement"],
                        },
                    },
                },
            ]
        )
        if has_tests:
            tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": "run_tests",
                        "description": "Run the project's configured test command.",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "filter_expr": {
                                    "type": "string",
                                    "description": "Optional test filter (e.g. ProductTest).",
                                },
                            },
                        },
                    },
                }
            )
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": "finish",
                    "description": "Finish the coding task after writing changes and checking syntax/tests.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "summary": {"type": "string", "description": "Concise summary of changes and test result."},
                        },
                        "required": ["summary"],
                    },
                },
            }
        )
    elif stage == "review":
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": "finish",
                    "description": "Complete the code review with a verdict.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "verdict": {
                                "type": "string",
                                "enum": ["approve", "request_changes"],
                                "description": "Approve or request changes.",
                            },
                            "summary": {"type": "string", "description": "Concise review summary."},
                        },
                        "required": ["verdict", "summary"],
                    },
                },
            }
        )
    return tools


def build_repo_primer(workspace_root: str) -> str:
    """Build a compact read-only repo context primer to reduce initial exploration steps."""
    root = Path(workspace_root)
    if not root.is_dir():
        return ""
    stacks: list[str] = []
    if (root / "artisan").is_file():
        stacks.append("Laravel / PHP")
    if (root / "package.json").is_file():
        stacks.append("Node / JS")
    if (root / "pyproject.toml").is_file() or (root / "requirements.txt").is_file():
        stacks.append("Python")
    stack_label = ", ".join(stacks) if stacks else "General"

    ts = WorkspaceToolset(str(root), allow_writes=False)
    files_list = ts.list_files(".", max_entries=60)
    parts = [
        f"=== REPO PRIMER ({stack_label}) ===",
        "Top files:",
        files_list,
    ]
    routes_file = root / "routes" / "web.php"
    if routes_file.is_file():
        try:
            route_lines = routes_file.read_text(encoding="utf-8", errors="replace").splitlines()[:65]
            numbered = "\n".join(f"{i}: {ln}" for i, ln in enumerate(route_lines, start=1))
            parts.append("=== routes/web.php (first 65 lines) ===\n" + numbered)
        except OSError:
            pass
    primer = "\n\n".join(parts)
    return primer[:2600]


def _resolve_php_binary(test_command: str = "") -> Optional[str]:
    cmd = (test_command or "").strip()
    if cmd:
        try:
            tokens = shlex.split(cmd, posix=(os.name != "nt"))
        except ValueError:
            tokens = cmd.split()
        for tok in tokens[:2]:
            clean = tok.strip('"').strip("'")
            if clean.lower().endswith(("php", "php.exe")) and os.path.isfile(clean):
                return clean
    return shutil.which("php")


def check_syntax(
    workspace_root: str,
    modified_files: list[str],
    test_command: str = "",
) -> tuple[bool, str]:
    """Run lightweight syntax checks on modified PHP, Python, and JSON files."""
    root = Path(workspace_root).resolve()
    errors: list[str] = []
    php_bin = _resolve_php_binary(test_command)

    for rel in modified_files:
        try:
            full = _resolve_safe_path(root, rel, for_write=False)
        except ValueError:
            continue
        if not full.is_file():
            continue
        suffix = full.suffix.lower()
        if suffix == ".php":
            if not php_bin:
                continue
            try:
                proc = subprocess.run(
                    [php_bin, "-l", str(full)],
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                if proc.returncode != 0:
                    detail = (proc.stderr or proc.stdout or "PHP syntax error").strip()
                    errors.append(f"{rel}: {detail}")
            except Exception as exc:
                errors.append(f"{rel}: PHP lint failed ({exc})")
        elif suffix == ".py":
            try:
                py_compile.compile(str(full), doraise=True)
            except py_compile.PyCompileError as exc:
                errors.append(f"{rel}: {exc.msg}")
        elif suffix == ".json":
            try:
                json.loads(full.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(f"{rel}: invalid JSON ({exc})")

    if errors:
        return False, "\n".join(errors)
    return True, "Syntax OK"
