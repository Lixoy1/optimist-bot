#!/usr/bin/env python3
"""Run the pinned NOCTURNE player-answer QA safely on the production VPS.

This helper is intentionally argument-free. It runs a fixed, reviewed source
commit in a transient systemd unit as the restricted nocturne-ops user. The live
bot unit, its process, and its SQLite database are never touched.
"""
from __future__ import annotations

import base64
import fcntl
import io
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import uuid
from pathlib import Path
from typing import Iterable

REPOSITORY_URL = "https://github.com/Lixoy1/optimist-bot.git"
QA_COMMIT = "b48f40f080cc748e7d54c2da77ea0ba4f1430d72"
OPS_USER = "nocturne-ops"
SERVICE_UNIT = "nocturne.service"
TEMP_PARENT = Path("/var/tmp")
LOCK_PATH = Path("/run/lock/nocturne-player-answer-qa.lock")
DUMMY_TELEGRAM_TOKEN = "123456789:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
SYSTEMD_RUN = Path("/usr/bin/systemd-run")
SYSTEMCTL = Path("/usr/bin/systemctl")
JOURNALCTL = Path("/usr/bin/journalctl")
GIT = Path("/usr/bin/git")
FALLBACK_PYTHON = Path("/usr/bin/python3.12")
CURRENT_STAGE = "startup"
CURRENT_DETAIL = "none"


def _set_stage(stage: str, detail: str = "none") -> None:
    """Expose only fixed, non-sensitive diagnostic labels in the helper stderr."""
    global CURRENT_STAGE, CURRENT_DETAIL
    CURRENT_STAGE = re.sub(r"[^a-z0-9_-]", "", str(stage).casefold())[:48] or "unknown"
    CURRENT_DETAIL = re.sub(r"[^a-z0-9_-]", "", str(detail).casefold())[:64] or "none"

ENV_OVERRIDES = {
    "NOCTURNE_BOT_TOKEN": DUMMY_TELEGRAM_TOKEN,
    "NOCTURNE_CORE_V2_ENABLED": "true",
    "NOCTURNE_CORE_V2_AUTO_MIGRATE": "false",
    "NOCTURNE_SYNC_ENABLED": "false",
    "NOCTURNE_SYNC_ON_START": "false",
    "NOCTURNE_COMMUNITY_FEEDS_ENABLED": "false",
    "NOCTURNE_WEB_SEARCH_ENABLED": "false",
    "NOCTURNE_LISTEN_GROUP_HISTORY": "false",
    "NOCTURNE_AMBIENT_GROUP_REPLIES": "false",
    "NOCTURNE_PURGE_INACTIVE_GROUP_HISTORY_ON_START": "false",
    "NOCTURNE_POLINA_MEMORY_ENABLED": "false",
    "NOCTURNE_PRIVATE_MEMORY_OWNER_IDS": "",
    "NOCTURNE_EASTER_EGGS_ENABLED": "false",
    "NOCTURNE_EASTER_EGGS_IN_GROUPS": "false",
    "NOCTURNE_AUTO_TRANSLATE_APPROVED_GUIDES": "false",
    "NOCTURNE_EXPERT_VALIDATION_ENABLED": "true",
    "NOCTURNE_EXPERT_REPAIR_ATTEMPTS": "1",
    "NOCTURNE_TAVILY_API_KEY": "",
    "OPENROUTER_API_KEY": "",
    "OPENROUTER_MODEL": "",
    "GROQ_API_KEY": "",
}


class QaError(RuntimeError):
    """Expected, safely reportable QA setup or execution failure."""


def _read_transient_unit_diagnostics(unit: str) -> str:
    """Read bounded systemd metadata/journal text for one generated QA unit only.

    The text is consumed only by the allow-listed classifier below. It is never
    printed, archived, or sent to GitHub, because journal messages can contain
    paths, exception values, or provider response details.
    """
    if not re.fullmatch(r"nocturne-player-qa-[0-9a-f]{12}", unit):
        return ""
    commands = (
        [
            str(SYSTEMCTL), "show", f"{unit}.service",
            "--property=Result", "--property=ExecMainCode",
            "--property=ExecMainStatus", "--property=StatusErrno",
            "--no-pager",
        ],
        [
            str(JOURNALCTL), "--no-pager", "--output=cat",
            "-n", "80", "-u", f"{unit}.service",
        ],
    )
    chunks: list[str] = []
    for command in commands:
        try:
            result = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                timeout=10,
                env={
                    "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                    "LANG": "C.UTF-8",
                    "LC_ALL": "C.UTF-8",
                },
            )
        except (OSError, subprocess.SubprocessError):
            continue
        chunks.extend((result.stdout or "", result.stderr or ""))
    return "\n".join(chunk for chunk in chunks if chunk)


def _safe_process_failure_detail(result: subprocess.CompletedProcess[str]) -> str:
    """Classify subprocess failures without exposing stderr, paths, or credentials."""
    diagnostic = f"{result.stderr or ''}\n{result.stdout or ''}".casefold()
    patterns = (
        ("modulenotfounderror", "python-module-not-found"),
        ("importerror", "python-import-error"),
        ("syntaxerror", "python-syntax-error"),
        ("permission denied", "permission-denied"),
        ("failed to connect to bus", "systemd-bus-unavailable"),
        ("failed to start transient service unit", "systemd-unit-start-failed"),
        ("interactive authentication required", "systemd-authorization-denied"),
        ("failed at step user", "systemd-user-switch-failed"),
        ("failed at step chdir", "systemd-working-directory-failed"),
        ("failed at step exec", "systemd-exec-failed"),
        ("failed at step environment", "systemd-environment-failed"),
        ("failed to set up mount namespacing", "systemd-sandbox-setup-failed"),
        ("no such file or directory", "path-not-found"),
        ("timed out", "process-timeout"),
        ("failed with result 'oom-kill'", "systemd-out-of-memory"),
        ("failed with result 'timeout'", "systemd-unit-timeout"),
        ("main process exited, code=killed", "systemd-process-killed"),
    )
    for needle, label in patterns:
        if needle in diagnostic:
            return label

    exception_labels = {
        "attributeerror": "python-attribute-error",
        "assertionerror": "python-assertion-error",
        "importerror": "python-import-error",
        "indexerror": "python-index-error",
        "keyerror": "python-key-error",
        "modulenotfounderror": "python-module-not-found",
        "nameerror": "python-name-error",
        "oserror": "python-os-error",
        "runtimeerror": "python-runtime-error",
        "syntaxerror": "python-syntax-error",
        "systemexit": "python-system-exit",
        "typeerror": "python-type-error",
        "valueerror": "python-value-error",
        "permissionerror": "permission-denied",
        "filenotfounderror": "path-not-found",
        "timeouterror": "process-timeout",
    }
    if "traceback (most recent call last)" in diagnostic:
        for line in reversed(diagnostic.splitlines()):
            match = re.search(r"\b([a-z][a-z0-9_]*(?:error|exception|exit))(?::|$)", line)
            if match and match.group(1) in exception_labels:
                return exception_labels[match.group(1)]
        return "python-traceback"
    if not diagnostic.strip():
        return "process-no-summary-empty-output"

    # systemd's Result property is useful even when journald has no traceback.
    if "result=exit-code" in diagnostic:
        return "systemd-process-exit"
    if "result=signal" in diagnostic:
        return "systemd-process-signal"
    return "process-no-summary"


def _run_checked(command: list[str], *, timeout: int = 30) -> str:
    result = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
        env={
            "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
        },
    )
    if result.returncode:
        raise QaError("A required system inspection or setup command failed.")
    return result.stdout.strip()


def parse_environment_files(value: str) -> list[Path]:
    """Parse systemd's EnvironmentFiles display without evaluating shell text."""
    tokens = re.findall(r'(?<!\S)-?("[^"]+"|/[^\s;()]*)', value or "")
    paths: list[Path] = []
    for token in tokens:
        raw = token.strip('"')
        path = Path(raw)
        if not path.is_absolute():
            raise QaError("The active NOCTURNE environment file path is not absolute.")
        if path.is_symlink() or not path.is_file():
            raise QaError("An active NOCTURNE environment file is missing or unsafe.")
        if path not in paths:
            paths.append(path)
    if not paths:
        raise QaError("No readable systemd EnvironmentFile is configured for NOCTURNE.")
    return paths


def active_environment_files() -> list[Path]:
    output = _run_checked([
        str(SYSTEMCTL), "show", SERVICE_UNIT,
        "--property=EnvironmentFiles", "--value",
    ])
    return parse_environment_files(output)


def python_from_systemd_execstart(output: str) -> Path | None:
    """Resolve the executable from systemd's authoritative ExecStart property."""
    match = re.search(r"(?:^|[;{]\\s*)path=(/[^ ;}]+)", output or "")
    if not match:
        return None
    candidate = Path(match.group(1))
    if (
        candidate.is_absolute()
        and candidate.is_file()
        and os.access(candidate, os.X_OK)
        and "python" in candidate.name.casefold()
    ):
        return candidate
    return None


def production_python(main_pid: int) -> Path:
    # systemd exposes the exact executable configured for the running service.
    # /proc/<pid>/cmdline is not reliable here: Python may report argv[0] as
    # "python" even while its executable is inside the application's venv.
    try:
        exec_start = _run_checked([
            str(SYSTEMCTL), "show", SERVICE_UNIT,
            "--property=ExecStart", "--value",
        ])
    except QaError:
        exec_start = ""
    configured = python_from_systemd_execstart(exec_start)
    if configured is not None:
        return configured

    # Fallback for non-systemd wrappers: inspect argv[0] only when absolute.
    if main_pid > 1:
        cmdline = Path(f"/proc/{main_pid}/cmdline")
        try:
            argv0 = cmdline.read_bytes().split(b"\\0", 1)[0].decode("utf-8")
        except (OSError, UnicodeDecodeError):
            argv0 = ""
        candidate = Path(argv0) if argv0.startswith("/") else Path()
        if (
            candidate.is_absolute()
            and candidate.is_file()
            and os.access(candidate, os.X_OK)
            and "python" in candidate.name.casefold()
        ):
            return candidate

    # Do not silently fall back to the system interpreter: it may lack the
    # dependencies installed in NOCTURNE's production virtual environment.
    raise QaError("Could not resolve the Python interpreter configured for the running NOCTURNE service.")


def _demote(uid: int, gid: int, home: str):
    def apply() -> None:
        os.setgid(gid)
        os.setuid(uid)
        os.environ["HOME"] = home
    return apply


def _git(command: list[str], *, uid: int, gid: int, home: str, timeout: int = 180) -> str:
    result = subprocess.run(
        [str(GIT), *command],
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
        env={
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": home,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_OPTIONAL_LOCKS": "0",
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
        },
        preexec_fn=_demote(uid, gid, home),
    )
    if result.returncode:
        raise QaError("Could not prepare the pinned NOCTURNE QA source checkout.")
    return result.stdout.strip()


def clone_pinned_source(workspace: Path, account: pwd.struct_passwd) -> None:
    if not re.fullmatch(r"[0-9a-f]{40}", QA_COMMIT):
        raise QaError("The pinned QA source commit is invalid.")
    if not GIT.is_file() or not os.access(GIT, os.X_OK):
        raise QaError("Git is not installed at the expected system path.")
    _git(
        ["clone", "--quiet", "--filter=blob:none", "--no-checkout", "--no-tags",
         REPOSITORY_URL, str(workspace)],
        uid=account.pw_uid, gid=account.pw_gid, home=account.pw_dir,
    )
    _git(
        ["-C", str(workspace), "fetch", "--quiet", "--depth=1", "origin", QA_COMMIT],
        uid=account.pw_uid, gid=account.pw_gid, home=account.pw_dir,
    )
    _git(
        ["-C", str(workspace), "checkout", "--quiet", "--detach", "FETCH_HEAD"],
        uid=account.pw_uid, gid=account.pw_gid, home=account.pw_dir,
    )
    actual = _git(
        ["-C", str(workspace), "rev-parse", "HEAD"],
        uid=account.pw_uid, gid=account.pw_gid, home=account.pw_dir,
    )
    if actual != QA_COMMIT:
        raise QaError("The QA source checkout does not match the pinned commit.")


def write_systemd_environment_file(path: Path, overrides: dict[str, str]) -> Path:
    """Write a minimal root-only EnvironmentFile; no secret values are copied here."""
    rows: list[str] = []
    for name, value in overrides.items():
        if not re.fullmatch(r"[A-Z_][A-Z0-9_]*", name):
            raise QaError("An isolated QA environment override has an invalid name.")
        if not isinstance(value, str) or any(char in value for char in "\r\n\0"):
            raise QaError("An isolated QA environment override has an invalid value.")
        if any(char.isspace() for char in value):
            raise QaError("Isolated QA environment override values must not contain whitespace.")
        rows.append(f"{name}={value}")
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write("\n".join(rows) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    return path


def systemd_run(
    *,
    python: Path,
    workspace: Path,
    environment_files: Iterable[Path],
    module_args: list[str],
    uid: int,
    gid: int,
    timeout: int,
) -> subprocess.CompletedProcess[str]:
    unit = "nocturne-player-qa-" + uuid.uuid4().hex[:12]
    command = [
        str(SYSTEMD_RUN), "--quiet", "--wait", "--pipe", "--collect",
        f"--unit={unit}",
        "--property=Type=exec",
        f"--property=RuntimeMaxSec={timeout}s",
        f"--property=User={uid}",
        f"--property=Group={gid}",
        f"--property=WorkingDirectory={workspace}",
    ]
    env_files = [Path(path) for path in environment_files]
    if env_files:
        if any(not path.is_absolute() or any(char.isspace() for char in str(path)) for path in env_files):
            raise QaError("A systemd EnvironmentFile path is not safe for the transient QA unit.")
        # EnvironmentFile is an array property. A single space-separated assignment
        # preserves source order, so the final isolated override file wins over prod env.
        command.append("--property=EnvironmentFile=" + " ".join(str(path) for path in env_files))
    command.extend([str(python), *module_args])
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout + 60,
            env={
                "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                "LANG": "C.UTF-8",
                "LC_ALL": "C.UTF-8",
            },
        )
        if result.returncode:
            # systemd-run can return only the unit exit code while the useful
            # startup traceback remains in journald. Keep the extra text in
            # memory for classification; never echo it to stdout/stderr.
            journal_text = _read_transient_unit_diagnostics(unit)
            if journal_text:
                return subprocess.CompletedProcess(
                    result.args,
                    result.returncode,
                    result.stdout or "",
                    (result.stderr or "") + "\n" + journal_text,
                )
        return result
    except subprocess.TimeoutExpired as exc:
        # The transient unit has its own RuntimeMaxSec, but explicitly stop it
        # as well before the temporary source/database tree is removed.
        stop = subprocess.run(
            [str(SYSTEMCTL), "stop", f"{unit}.service"],
            check=False,
            capture_output=True,
            text=True,
            timeout=90,
        )
        if stop.returncode:
            subprocess.run(
                [str(SYSTEMCTL), "kill", "--kill-whom=all", "--signal=SIGKILL", f"{unit}.service"],
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )
        raise QaError("The isolated NOCTURNE QA run exceeded its time limit.") from exc


def _public_generation_report(source: dict) -> dict:
    scenarios = []
    for item in source.get("scenarios", []):
        scenarios.append({
            "case_id": item.get("case_id"),
            "provider": item.get("provider"),
            "model": item.get("model"),
            "elapsed_seconds": item.get("elapsed_seconds"),
            "answer_captured": bool(item.get("answer_captured")),
        })
    return {
        "status": source.get("status"),
        "case_count": source.get("case_count"),
        "elapsed_seconds": source.get("elapsed_seconds"),
        "core_schema_version": source.get("core_schema_version"),
        "knowledge_package": source.get("knowledge_package"),
        "catalogue_import": source.get("catalogue_import"),
        "event_import": source.get("event_import"),
        "guide_ingestion": source.get("guide_ingestion"),
        "sqlite_integrity": source.get("sqlite_integrity"),
        "foreign_key_violations": source.get("foreign_key_violations"),
        "telegram_api_used": source.get("telegram_api_used"),
        "production_database_used": source.get("production_database_used"),
        "production_service_touched": source.get("production_service_touched"),
        "scenarios": scenarios,
    }


def _write_archive(files: dict[str, bytes]) -> None:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, content in files.items():
            entry = tarfile.TarInfo(name=name)
            entry.size = len(content)
            entry.mode = 0o600
            archive.addfile(entry, io.BytesIO(content))
    sys.stdout.write(base64.b64encode(buffer.getvalue()).decode("ascii") + "\n")
    sys.stdout.flush()


def run_qa() -> int:
    _set_stage("preflight")
    if os.geteuid() != 0:
        raise QaError("The fixed QA helper must be invoked through its restricted sudo rule.")
    if LOCK_PATH.parent.is_symlink() or not LOCK_PATH.parent.is_dir():
        raise QaError("The QA lock directory is missing or unsafe.")
    lock_fd = os.open(LOCK_PATH, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        os.close(lock_fd)
        raise QaError("Another NOCTURNE player-answer QA run is already active.") from exc
    if not SYSTEMD_RUN.is_file() or not SYSTEMCTL.is_file():
        raise QaError("Required systemd tools are unavailable.")
    _set_stage("check-live-service")
    active = _run_checked([str(SYSTEMCTL), "is-active", SERVICE_UNIT])
    if active != "active":
        raise QaError("The live NOCTURNE service is not active; QA was not started.")

    try:
        account = pwd.getpwnam(OPS_USER)
    except KeyError as exc:
        raise QaError("The restricted NOCTURNE operations account was not found.") from exc
    if account.pw_uid == 0:
        raise QaError("The QA process must not run as root.")

    _set_stage("resolve-runtime")
    pid_text = _run_checked([
        str(SYSTEMCTL), "show", SERVICE_UNIT, "--property=MainPID", "--value",
    ])
    if not pid_text.isdigit() or int(pid_text) <= 1:
        raise QaError("The live NOCTURNE process ID could not be verified.")
    python = production_python(int(pid_text))
    _set_stage("read-service-environment")
    env_files = active_environment_files()

    _set_stage("create-isolated-workspace")
    TEMP_PARENT.mkdir(parents=True, exist_ok=True)
    if TEMP_PARENT.is_symlink():
        raise QaError("The temporary workspace parent is unsafe.")
    run_root = Path(tempfile.mkdtemp(prefix="nocturne-player-qa-", dir=TEMP_PARENT))
    # Keep the parent root-owned and non-writable so the restricted SSH user
    # cannot replace the root-only environment override between creation and load.
    os.chmod(run_root, 0o711)
    config_dir = run_root / "config"
    config_dir.mkdir(mode=0o700)

    try:
        _set_stage("clone-pinned-source")
        workspace = run_root / "source"
        workspace.mkdir(mode=0o700)
        os.chown(workspace, account.pw_uid, account.pw_gid)
        clone_pinned_source(workspace, account)

        _set_stage("prepare-isolated-environment")
        runner_temp = run_root / "runner"
        runner_temp.mkdir(mode=0o700)
        os.chown(runner_temp, account.pw_uid, account.pw_gid)
        answers = runner_temp / "answers.jsonl"
        generation_path = runner_temp / "generation.json"
        evaluation_path = runner_temp / "evaluation.json"
        cases = workspace / "tests" / "fixtures" / "nocturne_answer_quality_cases.json"

        overrides = dict(ENV_OVERRIDES)
        overrides.update({
            "RUNNER_TEMP": str(runner_temp),
            "NOCTURNE_ROOT": str(workspace),
            "NOCTURNE_DATA_DIR": str(workspace / "nocturne" / "data"),
            "NOCTURNE_ASSETS_DIR": str(workspace / "nocturne" / "assets"),
            "NOCTURNE_DATABASE_PATH": str(runner_temp / "nocturne-qa.sqlite3"),
        })
        override_env_file = write_systemd_environment_file(
            config_dir / "qa-environment-overrides.conf", overrides
        )

        _set_stage("generate-real-answers")
        generation = systemd_run(
            python=python,
            workspace=workspace,
            environment_files=[*env_files, override_env_file],
            module_args=[
                "-m", "nocturne.qa_runtime",
                "--cases", str(cases),
                "--answers", str(answers),
                "--summary", str(generation_path),
            ],
            uid=account.pw_uid,
            gid=account.pw_gid,
            timeout=1200,
        )
        if generation.returncode:
            detail = (
                f"generator-exit-{generation.returncode}-"
                f"{_safe_process_failure_detail(generation)}"
            )
            if generation_path.is_file():
                try:
                    failure_report = json.loads(generation_path.read_text(encoding="utf-8"))
                    error_type = str(failure_report.get("error_type") or "unknown").casefold()
                    safe_type = re.sub(r"[^a-z0-9_-]", "", error_type)[:32] or "unknown"
                    detail = f"{detail}-{safe_type}"
                except (OSError, UnicodeDecodeError, json.JSONDecodeError, AttributeError):
                    detail = f"{detail}-no-report"
            _set_stage("generate-real-answers", detail)
            raise QaError(f"The isolated QA generator exited with status {generation.returncode}.")
        if not generation_path.is_file() or not answers.is_file():
            raise QaError("The isolated QA generator did not produce its report and answer sample.")

        _set_stage("validate-generation-report")
        generation_raw = json.loads(generation_path.read_text(encoding="utf-8"))
        if generation_raw.get("status") != "generated":
            error_type = str(generation_raw.get("error_type") or "unknown").casefold()
            safe_type = re.sub(r"[^a-z0-9_-]", "", error_type)[:32] or "unknown"
            _set_stage("validate-generation-report", safe_type)
            raise QaError("The isolated QA generator did not report a generated status.")
        if (
            generation_raw.get("telegram_api_used") is not False
            or generation_raw.get("production_database_used") is not False
            or generation_raw.get("production_service_touched") is not False
            or generation_raw.get("sqlite_integrity") != "ok"
            or int(generation_raw.get("foreign_key_violations") or 0) != 0
        ):
            raise QaError("The QA generator's isolation or SQLite integrity checks failed.")

        scenario_rows = generation_raw.get("scenarios")
        if not isinstance(scenario_rows, list) or not scenario_rows:
            raise QaError("The QA generator did not report any executed scenarios.")
        if any(str(item.get("provider") or "").casefold() != "deepseek" for item in scenario_rows):
            _set_stage("validate-generation-report", "provider-mismatch")
            raise QaError("At least one scenario did not use the required provider.")
        if any(not item.get("answer_captured") for item in scenario_rows):
            _set_stage("validate-generation-report", "empty-answer")
            raise QaError("At least one scenario did not return a textual answer.")

        _set_stage("evaluate-answers")
        evaluation = systemd_run(
            python=python,
            workspace=workspace,
            environment_files=[],
            module_args=[
                "-m", "nocturne.expert.evaluation",
                "--cases", str(cases),
                "--answers", str(answers),
                "--json-output", str(evaluation_path),
            ],
            uid=account.pw_uid,
            gid=account.pw_gid,
            timeout=180,
        )
        if evaluation.returncode not in (0, 1) or not evaluation_path.is_file():
            raise QaError("The deterministic answer evaluation did not produce a valid report.")
        _set_stage("build-result-archive")
        evaluation_raw = json.loads(evaluation_path.read_text(encoding="utf-8"))
        generation_public = _public_generation_report(generation_raw)
        manifest = {
            "status": "completed",
            "source_commit": QA_COMMIT,
            "provider_required": "deepseek",
            "evaluation_exit_code": evaluation.returncode,
            "production_service_restarted": False,
            "production_database_opened": False,
            "telegram_api_called": False,
        }
        files = {
            "answers.jsonl": answers.read_bytes(),
            "generation-summary.json": (
                json.dumps(generation_public, ensure_ascii=False, indent=2) + "\n"
            ).encode("utf-8"),
            "evaluation.json": (
                json.dumps(evaluation_raw, ensure_ascii=False, indent=2) + "\n"
            ).encode("utf-8"),
            "run-manifest.json": (
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
            ).encode("utf-8"),
        }
        _write_archive(files)
        return 0
    finally:
        shutil.rmtree(run_root, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["--self-test"]:
        print("NOCTURNE_PLAYER_QA_HELPER=ready")
        return 0
    if args:
        print("NOCTURNE_PLAYER_QA_ERROR=arguments_not_allowed", file=sys.stderr)
        return 2
    try:
        return run_qa()
    except Exception as exc:
        # Never echo exception text, process output, environment values, or API credentials.
        code = type(exc).__name__
        stage = CURRENT_STAGE
        detail = CURRENT_DETAIL
        print(
            f"NOCTURNE_PLAYER_QA_ERROR={code} STAGE={stage} DETAIL={detail}",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
