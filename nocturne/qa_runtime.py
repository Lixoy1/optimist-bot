"""Run real NOCTURNE dialogue turns offline from Telegram, using an isolated QA DB."""
from __future__ import annotations

import argparse
import asyncio
import html
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from aiogram.types import Message

from . import bot as bot_module
from .bot import NocturneApplication
from .config import Settings
from .core_v2 import CoreKnowledgeAdapter, apply_core_schema, installed_schema_version
from .core_v2.catalog_ingest import import_local_catalog
from .core_v2.events import import_event_catalog
from .core_v2.knowledge_package import import_knowledge_package
from .expert.evaluation import load_cases


DUMMY_TELEGRAM_TOKEN = "123456789:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"


def validate_qa_isolation(settings, runner_temp: str | Path) -> None:
    """Refuse to start unless the token is fake and SQLite lives in runner temp."""
    if settings.telegram_token != DUMMY_TELEGRAM_TOKEN:
        raise RuntimeError("QA requires the fixed dummy Telegram token; real bot tokens are refused.")

    temp_root = Path(runner_temp).expanduser().resolve()
    database_path = Path(settings.database_path).expanduser().resolve()
    if database_path == temp_root or temp_root not in database_path.parents:
        raise RuntimeError("QA database must be a file strictly inside RUNNER_TEMP.")

    forbidden_flags = (
        "sync_enabled",
        "sync_on_start",
        "community_feeds_enabled",
        "web_search_enabled",
        "listen_group_history",
        "ambient_group_replies",
        "polina_memory_enabled",
        "easter_eggs_enabled",
        "purge_inactive_group_history_on_start",
    )
    enabled = [name for name in forbidden_flags if bool(getattr(settings, name, False))]
    if enabled:
        raise RuntimeError("QA isolation flags must be disabled: " + ", ".join(enabled))


def build_qa_message(question: str, index: int) -> Message:
    """Create an isolated private-message-shaped update without contacting Telegram."""
    identity = 910_000_000 + int(index)
    return Message.model_validate({
        "message_id": int(index),
        "date": int(time.time()),
        "chat": {
            "id": identity,
            "type": "private",
            "first_name": "NOCTURNE QA",
        },
        "from": {
            "id": identity,
            "is_bot": False,
            "first_name": "NOCTURNE QA",
        },
        "text": question,
    })


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


async def _run_cases(cases_path: Path, answers_path: Path, summary_path: Path) -> int:
    cases = load_cases(cases_path)
    if not cases:
        raise ValueError("The answer-quality fixture contains no cases.")

    settings = Settings.from_env()
    runner_temp = os.environ.get("RUNNER_TEMP")
    if not runner_temp:
        raise RuntimeError("RUNNER_TEMP is required; the QA runner is intended for an isolated Actions workspace.")
    validate_qa_isolation(settings, runner_temp)
    if not (
        settings.deepseek_api_key
        or settings.groq_api_key
        or (settings.openrouter_api_key and settings.openrouter_model)
    ):
        raise RuntimeError("No usable NOCTURNE LLM provider key/model was configured.")

    app = NocturneApplication(settings)
    answer_rows: list[dict[str, str]] = []
    scenario_reports: list[dict] = []
    started = time.monotonic()

    async def no_image_download(_message: Message) -> None:
        return None

    async def no_photo_reply(*_args, **_kwargs) -> None:
        return None

    async def no_sticker_reply(*_args, **_kwargs) -> None:
        return None

    try:
        # Build the same Core v2 evidence layer as the application, but exclusively
        # inside the disposable SQLite file supplied by the workflow.
        migration = apply_core_schema(app.store.connection)
        if installed_schema_version(app.store.connection) != 7:
            raise RuntimeError("The isolated QA database did not reach Core v2 schema version 7.")

        data_dir = settings.data_dir
        catalogue_report = import_local_catalog(app.store.connection, data_dir)
        event_payload = json.loads((data_dir / "events.json").read_text(encoding="utf-8"))
        event_report = import_event_catalog(app.store.connection, event_payload)
        package_report = import_knowledge_package(
            app.store.connection,
            data_dir / "knowledge_base",
            dry_run=False,
        )
        app.core_knowledge = CoreKnowledgeAdapter(app.store.connection)

        seeded_calendar = 0
        for item in bot_module.initial_in_game_calendar_observations():
            seeded_calendar += int(app.store.upsert_game_calendar_item(item))

        # Mirror production's four read-only guide-ingestion roots and namespace
        # separation. No user database or production path is mounted in this job.
        roots = (
            (data_dir / "guides", "user_guides"),
            (Path(__file__).resolve().parent / "guides", "bundled_guides"),
            (data_dir / "knowledge_base", "wiki_synthesis"),
            (Path(__file__).resolve().parents[1] / "knowledge", "research_corpus"),
        )
        ingestion = {}
        for root, namespace in roots:
            ingestion[namespace] = app.knowledge.ingest_guides(
                root,
                source_namespace=namespace,
            )

        captured: list[str] = []

        async def capture_reply(_message: Message, text: str, *, reply_markup=None) -> None:
            del reply_markup
            captured.append(html.unescape(str(text or "")))

        app._reply_message = capture_reply
        app._reply_photo = no_photo_reply
        app._maybe_send_context_sticker = no_sticker_reply
        app._download_image_data_url = no_image_download

        with patch.object(bot_module, "resolve_media_target", return_value=None):
            for index, case in enumerate(cases, start=1):
                question = str(case.get("question") or "").strip()
                if not question:
                    raise ValueError(f"QA case {case.get('id')} has no question.")
                captured.clear()
                app.llm.last_provider = "none"
                app.llm.last_model = "none"
                app.llm.last_error = ""
                message = build_qa_message(question, index)
                case_started = time.monotonic()
                await app._handle_dialogue(message)

                answer = captured[0] if captured else ""
                provider_error = app.llm.last_error
                provider = app.llm.last_provider
                model = app.llm.last_model
                answer_rows.append({
                    "case_id": str(case["id"]),
                    "answer": answer,
                })
                scenario_reports.append({
                    "case_id": str(case["id"]),
                    "question": question,
                    "provider": provider,
                    "model": model,
                    "elapsed_seconds": round(time.monotonic() - case_started, 2),
                    "answer_captured": bool(answer),
                    "provider_error": provider_error or None,
                })

                print(
                    f"NOCTURNE_QA_CASE case_id={case['id']} "
                    f"provider={provider} model={model} "
                    f"captured={bool(answer)}"
                )
                if not answer:
                    print(f"NOCTURNE_QA_WARNING no textual reply captured for {case['id']}", file=sys.stderr)

        answers_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_answers = answers_path.with_suffix(answers_path.suffix + ".tmp")
        temporary_answers.write_text(
            "".join(
                json.dumps(row, ensure_ascii=False) + "\n"
                for row in answer_rows
            ),
            encoding="utf-8",
        )
        temporary_answers.replace(answers_path)

        conn = app.store.connection
        integrity = str(conn.execute("PRAGMA integrity_check").fetchone()[0])
        foreign_key_violations = len(conn.execute("PRAGMA foreign_key_check").fetchall())
        if integrity != "ok" or foreign_key_violations:
            raise RuntimeError(
                f"QA database validation failed: integrity={integrity}, "
                f"foreign_key_violations={foreign_key_violations}"
            )

        report = {
            "status": "generated",
            "case_count": len(cases),
            "answers_file": str(answers_path),
            "elapsed_seconds": round(time.monotonic() - started, 2),
            "core_schema_version": installed_schema_version(conn),
            "core_migration_applied": migration.applied,
            "knowledge_package": {
                key: package_report.get(key)
                for key in ("snapshot_date", "sources", "entities", "facts", "relations")
            },
            "catalogue_import": catalogue_report,
            "event_import": event_report,
            "calendar_observations_seeded": seeded_calendar,
            "guide_ingestion": ingestion,
            "sqlite_integrity": integrity,
            "foreign_key_violations": foreign_key_violations,
            "telegram_api_used": False,
            "production_database_used": False,
            "production_service_touched": False,
            "scenarios": scenario_reports,
        }
        _write_json(summary_path, report)
        print(
            f"NOCTURNE_QA_GENERATION_COMPLETE cases={len(cases)} "
            f"elapsed_seconds={report['elapsed_seconds']}"
        )
        return 0
    finally:
        app.store.close()
        await app.bot.session.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate real NOCTURNE answers through the private dialogue handler on an isolated database."
    )
    parser.add_argument("--cases", type=Path, default=(
        Path(__file__).resolve().parents[1]
        / "tests" / "fixtures" / "nocturne_answer_quality_cases.json"
    ))
    parser.add_argument("--answers", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        return asyncio.run(_run_cases(args.cases, args.answers, args.summary))
    except Exception as exc:
        _write_json(args.summary, {
            "status": "error",
            "error_type": type(exc).__name__,
            "error": str(exc)[:1200],
            "telegram_api_used": False,
            "production_database_used": False,
            "production_service_touched": False,
        })
        print(f"NOCTURNE_QA_GENERATION_FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
