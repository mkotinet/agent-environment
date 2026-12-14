#!/usr/bin/env python3
"""Antigravity lifecycle hook for Telegram notifications on long code-dev tasks.

Sends a sendMessage-only alert via @danmin_dl_bot when a code development,
modification, or deployment turn takes >= 5 minutes (default 300s) and finishes
(normal completion or error/limit stop, excluding USER_CANCELED).
"""

from __future__ import annotations

import collections
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

KST = dt.timezone(dt.timedelta(hours=9))
DEFAULT_ENV_FILE = Path.home() / ".gemini" / "config" / "telegram-notify.env"
DEFAULT_LOG_FILE = Path.home() / ".gemini" / "config" / "logs" / "dev-telegram-notify.log"
FALLBACK_STATE_DIR = Path.home() / ".gemini" / "config" / "state" / "dev-notify"
MAX_LOG_BYTES = 512 * 1024

WRITE_TOOLS = frozenset(
    {
        "edit_file",
        "write_file",
        "replace_file_content",
        "multi_replace_file_content",
        "write_to_file",
    }
)

DELEGATE_TOOLS = frozenset({"invoke_subagent", "run_workflow", "swarm"})

DEV_CMD_RE = re.compile(
    r"\b("
    r"git\s+(?:commit|push|merge|rebase|cherry-pick|tag|am|apply)"
    r"|cargo\s+(?:build|test|run|check|clippy|install|publish)"
    r"|pytest|python3?\s+-m\s+(?:pytest|unittest|build|pip\s+install)"
    r"|npm\s+(?:run|test|build|install|ci|publish)"
    r"|pnpm\s+(?:run|test|build|install|build)"
    r"|yarn\s+(?:build|test|install)"
    r"|uv\s+(?:run|sync|build|pip)"
    r"|docker(?:\s+compose)?\s+(?:build|up|push|restart|deploy)"
    r"|make\b|go\s+(?:build|test|install)|rustc\b|tsc\b|vite\s+build|next\s+build"
    r")\b",
    re.IGNORECASE,
)

MCP_DEV_OPS = {
    "portainer": frozenset(
        {
            "deploy_stack",
            "update_stack",
            "delete_stack",
            "restart_container",
            "start_container",
            "stop_container",
            "pull_image",
        }
    ),
    "portainer_ds920": frozenset(
        {
            "deploy_stack",
            "update_stack",
            "delete_stack",
            "restart_container",
            "start_container",
            "stop_container",
            "pull_image",
        }
    ),
    "github": frozenset(
        {
            "create_or_update_file",
            "push_files",
            "create_pull_request",
            "merge_pull_request",
            "create_branch",
        }
    ),
}

NORMAL_REASONS = frozenset({"NO_TOOL_CALL", "TERMINAL_STEP_TYPE", "INJECTED_RESPONSE"})
ERROR_REASONS = frozenset(
    {
        "ERROR",
        "MAX_INVOCATIONS",
        "MAX_FORCED_INVOCATIONS",
        "MAX_TOKEN_BUDGET_EXCEEDED",
        "TERMINAL_CUSTOM_HOOK",
    }
)

REASON_LABELS = {
    "NO_TOOL_CALL": "정상 완료",
    "TERMINAL_STEP_TYPE": "정상 완료",
    "INJECTED_RESPONSE": "정상 완료",
    "ERROR": "오류로 중단",
    "MAX_INVOCATIONS": "호출 한도 도달",
    "MAX_FORCED_INVOCATIONS": "강제 계속 한도 도달",
    "MAX_TOKEN_BUDGET_EXCEEDED": "토큰 예산 초과",
    "TERMINAL_CUSTOM_HOOK": "훅 정책에 의한 중단",
}

SENSITIVE_PATTERNS = [
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]{12,}", re.IGNORECASE),
    re.compile(r"((?:token|api[_-]?key|secret|password|passwd)\s*[=:]\s*)[^\s,;\"']{8,}", re.IGNORECASE),
    re.compile(r"\b\d{8,12}:[A-Za-z0-9_\-]{30,}\b"),
]


def now_kst_str(epoch: float | None = None) -> str:
    ts = dt.datetime.fromtimestamp(epoch if epoch is not None else time.time(), tz=KST)
    return ts.strftime("%Y-%m-%d %H:%M:%S KST")


def hm_kst_str(epoch: float) -> str:
    return dt.datetime.fromtimestamp(epoch, tz=KST).strftime("%H:%M")


def format_duration(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}시간 {minutes}분 {secs}초"
    return f"{minutes}분 {secs}초"


def sanitize_text(text: str, max_len: int = 110) -> str:
    cleaned = " ".join((text or "").split())
    for pat in SENSITIVE_PATTERNS:
        if pat.groups:
            cleaned = pat.sub(r"\1[REDACTED]", cleaned)
        else:
            cleaned = pat.sub("[REDACTED]", cleaned)
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def load_config() -> dict[str, str]:
    cfg: dict[str, str] = {}
    env_path = Path(os.environ.get("DEV_NOTIFY_ENV_FILE", str(DEFAULT_ENV_FILE))).expanduser()
    if env_path.is_file():
        try:
            for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                cfg[key.strip()] = val.strip().strip('"').strip("'")
        except OSError:
            pass

    for override_key in (
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_CHAT_ID",
        "DEV_NOTIFY_MIN_SECONDS",
        "DEV_NOTIFY_ENABLED",
        "DEV_NOTIFY_INCLUDE_ERRORS",
        "DEV_NOTIFY_HOST_LABEL",
        "DEV_NOTIFY_LOG_FILE",
        "DEV_NOTIFY_API_BASE",
    ):
        if override_key in os.environ and os.environ[override_key] != "":
            cfg[override_key] = os.environ[override_key]
    return cfg


def log_line(cfg: dict[str, str], level: str, message: str) -> None:
    log_path = Path(cfg.get("DEV_NOTIFY_LOG_FILE", str(DEFAULT_LOG_FILE))).expanduser()
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        if log_path.exists() and log_path.stat().st_size > MAX_LOG_BYTES:
            rotated = log_path.with_suffix(".log.1")
            os.replace(log_path, rotated)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(f"[{now_kst_str()}] [{level}] {message}\n")
    except OSError:
        pass


def get_state_path(payload: dict[str, Any]) -> Path:
    artifact_dir = str(payload.get("artifactDirectoryPath") or "").strip()
    if artifact_dir:
        base = Path(artifact_dir) / "scratch"
        base.mkdir(parents=True, exist_ok=True)
        return base / ".dev_notify_state.json"
    conv_id = re.sub(r"[^A-Za-z0-9_.-]", "_", str(payload.get("conversationId") or "default"))
    FALLBACK_STATE_DIR.mkdir(parents=True, exist_ok=True)
    return FALLBACK_STATE_DIR / f"{conv_id}.json"


def find_git_root(path_str: str) -> str:
    if not path_str:
        return ""
    p = Path(path_str).expanduser()
    cur = p if p.is_dir() else p.parent
    home = Path.home()
    for _ in range(12):
        if (cur / ".git").exists():
            return str(cur)
        if cur == cur.parent or cur == home:
            break
        cur = cur.parent
    return ""


def git_status_hash(git_root: str) -> str:
    if not git_root:
        return ""
    try:
        proc = subprocess.run(
            ["git", "-C", git_root, "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if proc.returncode != 0:
            return ""
        return hashlib.sha256(proc.stdout.encode("utf-8", errors="ignore")).hexdigest()[:16]
    except Exception:
        return ""


def is_ignored_path(path_str: str, artifact_dir: str) -> bool:
    if not path_str:
        return True
    norm = os.path.normpath(os.path.expanduser(path_str))
    if artifact_dir:
        art_norm = os.path.normpath(os.path.expanduser(artifact_dir))
        if norm == art_norm or norm.startswith(art_norm + os.sep):
            return True
    if "/.gemini/antigravity/brain/" in norm:
        return True
    if norm.startswith("/tmp/") or norm.startswith("/private/tmp/"):
        return True
    return False


def with_locked_state(state_path: Path, mutator) -> Any:
    lock_path = state_path.with_suffix(".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            state: dict[str, Any] = {}
            if state_path.is_file():
                try:
                    state = json.loads(state_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    state = {}
            result, updated = mutator(state)
            if updated is not None:
                tmp_path = state_path.with_suffix(f".tmp.{os.getpid()}")
                tmp_path.write_text(
                    json.dumps(updated, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                os.replace(tmp_path, state_path)
            return result
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)


def read_stdin_json() -> dict[str, Any]:
    raw = sys.stdin.read()
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def handle_pre_invocation(payload: dict[str, Any]) -> dict[str, Any]:
    invocation_num = payload.get("invocationNum", 0)
    if invocation_num != 0:
        return {}

    state_path = get_state_path(payload)
    cwd = str(payload.get("cwd") or "")
    git_root = find_git_root(cwd)
    now = time.time()

    new_state = {
        "conversationId": str(payload.get("conversationId") or ""),
        "turnId": f"{int(now * 1000)}_{os.getpid()}",
        "turnStartEpoch": now,
        "cwd": cwd,
        "workspacePaths": payload.get("workspacePaths") or [],
        "lastUserInput": str(payload.get("lastUserInput") or ""),
        "isCodeDev": False,
        "touchedFiles": [],
        "projectRoots": [],
        "devCommands": [],
        "mcpOps": [],
        "delegated": False,
        "gitRoot": git_root,
        "gitBaselineHash": git_status_hash(git_root) if git_root else "",
        "notified": False,
    }

    with_locked_state(state_path, lambda _old: (None, new_state))
    return {}


def handle_post_tool_use(payload: dict[str, Any]) -> dict[str, Any]:
    tool_call = payload.get("toolCall") or {}
    tool_name = str(tool_call.get("name") or "").strip()
    args = tool_call.get("args") or {}
    if not isinstance(args, dict):
        args = {}

    artifact_dir = str(payload.get("artifactDirectoryPath") or "")
    touched_file = ""
    project_root = ""
    dev_cmd = ""
    mcp_op = ""
    delegated = False

    if tool_name in WRITE_TOOLS:
        target = str(args.get("Path") or args.get("TargetFile") or args.get("path") or "").strip()
        if target and not is_ignored_path(target, artifact_dir):
            touched_file = target
            project_root = find_git_root(target)
    elif tool_name == "run_command":
        cmd = str(args.get("CommandLine") or args.get("command") or "").strip()
        if cmd and DEV_CMD_RE.search(cmd):
            dev_cmd = sanitize_text(cmd, max_len=60)
    elif tool_name == "call_mcp_tool":
        server = str(args.get("ServerName") or "").strip()
        mcp_tool = str(args.get("ToolName") or "").strip()
        if mcp_tool in MCP_DEV_OPS.get(server, frozenset()):
            mcp_op = f"{server}.{mcp_tool}"
    elif tool_name in DELEGATE_TOOLS:
        delegated = True

    if not (touched_file or dev_cmd or mcp_op or delegated):
        return {}

    state_path = get_state_path(payload)

    def mutate(state: dict[str, Any]):
        if not state:
            now = time.time()
            state = {
                "conversationId": str(payload.get("conversationId") or ""),
                "turnId": f"{int(now * 1000)}_{os.getpid()}",
                "turnStartEpoch": now,
                "cwd": str(payload.get("cwd") or ""),
                "workspacePaths": payload.get("workspacePaths") or [],
                "lastUserInput": str(payload.get("lastUserInput") or ""),
                "isCodeDev": False,
                "touchedFiles": [],
                "projectRoots": [],
                "devCommands": [],
                "mcpOps": [],
                "delegated": False,
                "gitRoot": "",
                "gitBaselineHash": "",
                "notified": False,
            }
        if touched_file:
            state["isCodeDev"] = True
            files = list(state.get("touchedFiles") or [])
            if touched_file not in files and len(files) < 50:
                files.append(touched_file)
            state["touchedFiles"] = files
            if project_root:
                roots = list(state.get("projectRoots") or [])
                roots.append(project_root)
                state["projectRoots"] = roots[-50:]
        if dev_cmd:
            state["isCodeDev"] = True
            cmds = list(state.get("devCommands") or [])
            if dev_cmd not in cmds and len(cmds) < 10:
                cmds.append(dev_cmd)
            state["devCommands"] = cmds
        if mcp_op:
            state["isCodeDev"] = True
            ops = list(state.get("mcpOps") or [])
            if mcp_op not in ops and len(ops) < 10:
                ops.append(mcp_op)
            state["mcpOps"] = ops
        if delegated:
            state["delegated"] = True
        return None, state

    with_locked_state(state_path, mutate)
    return {}


def detect_project_name(state: dict[str, Any], payload: dict[str, Any]) -> tuple[str, str]:
    roots = [r for r in (state.get("projectRoots") or []) if r]
    if roots:
        most_common_root = collections.Counter(roots).most_common(1)[0][0]
        return Path(most_common_root).name, most_common_root

    git_root = str(state.get("gitRoot") or "")
    if git_root:
        return Path(git_root).name, git_root

    touched = state.get("touchedFiles") or []
    if touched:
        parent = Path(touched[0]).parent
        return parent.name or str(parent), str(parent)

    cwd = str(payload.get("cwd") or state.get("cwd") or "")
    if cwd:
        return Path(cwd).name or cwd, cwd
    return "Unknown Project", ""


def build_message(
    state: dict[str, Any],
    payload: dict[str, Any],
    cfg: dict[str, str],
    now: float,
    elapsed: float,
    reason: str,
    is_error: bool,
) -> str:
    project_name, project_base = detect_project_name(state, payload)
    start_epoch = float(state.get("turnStartEpoch") or now)
    header = "⚠️ [코드 개발 작업 중단]" if is_error else "✅ [코드 개발 작업 완료]"
    status_label = REASON_LABELS.get(reason, reason or "종료")
    host_label = cfg.get("DEV_NOTIFY_HOST_LABEL") or socket.gethostname()

    user_input = sanitize_text(
        str(payload.get("lastUserInput") or state.get("lastUserInput") or ""),
        max_len=110,
    )

    lines = [
        header,
        f"• 프로젝트: {project_name}",
        f"• 소요 시간: {format_duration(elapsed)} ({hm_kst_str(start_epoch)} ~ {hm_kst_str(now)} KST)",
        f"• 상태: {status_label}",
    ]
    if is_error:
        err_detail = sanitize_text(str(payload.get("error") or ""), max_len=140)
        if err_detail:
            lines.append(f"• 중단 상세: {err_detail}")
    if user_input:
        lines.append(f"• 요청 요약: {user_input}")

    touched = list(state.get("touchedFiles") or [])
    if touched:
        rel_files: list[str] = []
        for fpath in touched:
            if project_base and fpath.startswith(project_base + os.sep):
                rel_files.append(fpath[len(project_base) + 1 :])
            else:
                rel_files.append(Path(fpath).name)
        shown = ", ".join(rel_files[:5])
        extra = f" 외 {len(rel_files) - 5}건" if len(rel_files) > 5 else ""
        lines.append(f"• 변경 파일 ({len(rel_files)}건): {shown}{extra}")

    mcp_ops = list(state.get("mcpOps") or [])
    if mcp_ops:
        lines.append(f"• 배포/형상 작업: {', '.join(mcp_ops[:5])}")
    elif not touched:
        dev_cmds = list(state.get("devCommands") or [])
        if dev_cmds:
            lines.append(f"• 실행 명령: {dev_cmds[0]}" + (f" 외 {len(dev_cmds) - 1}건" if len(dev_cmds) > 1 else ""))

    lines.append(f"• 환경: Antigravity ({host_label})")
    return "\n".join(lines)


def send_telegram_payload(payload_path: Path, cfg: dict[str, str]) -> bool:
    try:
        job = json.loads(payload_path.read_text(encoding="utf-8"))
    except Exception as exc:
        log_line(cfg, "ERROR", f"failed reading payload {payload_path}: {exc}")
        return False
    finally:
        try:
            payload_path.unlink(missing_ok=True)
        except OSError:
            pass

    token = cfg.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = cfg.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        log_line(cfg, "WARN", "missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID; skipped sendMessage")
        return False

    api_base = cfg.get("DEV_NOTIFY_API_BASE", "https://api.telegram.org").rstrip("/")
    url = f"{api_base}/bot{token}/sendMessage"
    body = json.dumps(
        {
            "chat_id": chat_id,
            "text": job.get("text", ""),
            "disable_web_page_preview": True,
        }
    ).encode("utf-8")

    last_err = ""
    for attempt in range(1, 3):
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")
                parsed = json.loads(raw) if raw else {}
                if resp.status == 200 and parsed.get("ok"):
                    msg_id = (parsed.get("result") or {}).get("message_id", "-")
                    log_line(
                        cfg,
                        "INFO",
                        f"sent message_id={msg_id} project={job.get('project')} elapsed={job.get('elapsedSec')}s reason={job.get('reason')}",
                    )
                    return True
                last_err = f"http={resp.status} ok={parsed.get('ok')}"
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            last_err = f"{type(exc).__name__}: {exc}"
        if attempt == 1:
            time.sleep(2)

    log_line(cfg, "ERROR", f"sendMessage failed after retry: {last_err}")
    return False


def handle_stop(payload: dict[str, Any], cfg: dict[str, str]) -> dict[str, Any]:
    result = {"decision": "stop"}
    if cfg.get("DEV_NOTIFY_ENABLED", "true").lower() in ("false", "0", "no", "off"):
        return result

    if payload.get("fullyIdle") is False:
        return result

    reason = str(payload.get("terminationReason") or "NO_TOOL_CALL").strip()
    if reason == "USER_CANCELED":
        return result

    include_errors = cfg.get("DEV_NOTIFY_INCLUDE_ERRORS", "true").lower() not in ("false", "0", "no", "off")
    is_error = reason in ERROR_REASONS
    if is_error and not include_errors:
        return result
    if reason not in NORMAL_REASONS and not is_error:
        return result

    try:
        min_seconds = float(cfg.get("DEV_NOTIFY_MIN_SECONDS", "300"))
    except ValueError:
        min_seconds = 300.0

    state_path = get_state_path(payload)
    now = time.time()

    def decide_and_mark(state: dict[str, Any]):
        if not state or state.get("notified"):
            return None, None

        start_epoch = float(state.get("turnStartEpoch") or 0)
        if start_epoch <= 0:
            return None, None

        elapsed = now - start_epoch
        if elapsed < min_seconds:
            return None, None

        is_code_dev = bool(state.get("isCodeDev"))
        if not is_code_dev and state.get("delegated"):
            git_root = str(state.get("gitRoot") or find_git_root(str(payload.get("cwd") or "")))
            if git_root:
                cur_hash = git_status_hash(git_root)
                if cur_hash and cur_hash != str(state.get("gitBaselineHash") or ""):
                    is_code_dev = True
                    state["isCodeDev"] = True

        if not is_code_dev:
            return None, None

        state["notified"] = True
        state["notifiedAt"] = now
        state["notifiedReason"] = reason
        return (dict(state), elapsed), state

    decision = with_locked_state(state_path, decide_and_mark)
    if not decision:
        return result

    final_state, elapsed = decision
    project_name, _ = detect_project_name(final_state, payload)
    text = build_message(final_state, payload, cfg, now, elapsed, reason, is_error)

    turn_id = re.sub(r"[^A-Za-z0-9_.-]", "_", str(final_state.get("turnId") or int(now)))
    job_path = state_path.parent / f".dev_notify_job_{turn_id}.json"
    job_path.write_text(
        json.dumps(
            {
                "text": text,
                "project": project_name,
                "elapsedSec": int(round(elapsed)),
                "reason": reason,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    if os.environ.get("DEV_NOTIFY_SYNC") == "1":
        send_telegram_payload(job_path, cfg)
    else:
        subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "send", str(job_path)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )

    return result


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    cfg = load_config()

    if mode == "send":
        if len(sys.argv) >= 3:
            send_telegram_payload(Path(sys.argv[2]), cfg)
        return

    default_out: dict[str, Any] = {"decision": "stop"} if mode == "stop" else {}
    try:
        payload = read_stdin_json()
        if mode == "pre-invocation":
            out = handle_pre_invocation(payload)
        elif mode == "post-tool-use":
            out = handle_post_tool_use(payload)
        elif mode == "stop":
            out = handle_stop(payload, cfg)
        else:
            out = default_out
    except Exception as exc:
        log_line(cfg, "ERROR", f"hook mode={mode} failed open: {type(exc).__name__}: {exc}")
        out = default_out

    sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
