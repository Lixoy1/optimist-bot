"""Evidence-backed event templates and immutable schedule observations for NOCTURNE."""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .db import transaction
from .fact_store import add_evidence_snapshot, register_source
from .normalization import canonical_json, check_confidence, normalize_name, now_iso, sha256_text

EVENT_TEMPLATE_STATUSES = {
    "official", "confirmed", "community", "forecast", "hypothesis", "outdated",
}
EVENT_SCHEDULE_KINDS = {
    "in_game_screen", "official_announcement", "user_report",
    "community_forecast", "historical_archive",
}
EVENT_OBSERVATION_STATUSES = {"observed", "announced", "forecast", "expired", "disputed"}
EVENT_EVIDENCE_STANCES = {"supports", "contradicts", "qualifies", "context_only"}
EVENT_ALIAS_TYPES = {
    "canonical", "localized", "transliteration", "community_name", "historical_spelling",
}
EVENT_ALIAS_STATUSES = {"confirmed", "unresolved", "deprecated"}

# These source types describe the provenance of the observation. They do not
# promote the event template to official/confirmed status automatically.
_REQUIRED_OBSERVATION_STATUS = {
    "in_game_screen": {"observed", "expired", "disputed"},
    "official_announcement": {"announced", "expired", "disputed"},
    "community_forecast": {"forecast", "expired", "disputed"},
}


def _nonempty(value: Any, field: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{field} must be a non-empty string")
    return text


def _json_object(value: Any, field: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be a JSON object")
    # Reject NaN/Infinity and make sure nested values can be represented safely.
    canonical_json(value)
    return value


def _normalise_temporal(value: Any, field: str, *, required: bool = False) -> str | None:
    """Preserve date-only precision; normalize timezone-aware datetimes to UTC."""
    if value is None or str(value).strip() == "":
        if required:
            raise ValueError(f"{field} is required")
        return None
    raw = str(value).strip()
    if len(raw) == 10:
        try:
            return date.fromisoformat(raw).isoformat()
        except ValueError:
            pass
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO date or timezone-aware ISO datetime") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} datetime must include a timezone offset")
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _source(conn: sqlite3.Connection, source_id: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT source_id, title FROM sources WHERE source_id=?", (source_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"Unknown event source_id: {source_id}")
    return dict(row)


def _evidence(conn: sqlite3.Connection, evidence_id: str) -> dict[str, Any]:
    row = conn.execute(
        """SELECT evidence_id, source_id, evidence_kind, captured_at, review_status
           FROM evidence_snapshots WHERE evidence_id=?""",
        (evidence_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Unknown event evidence_id: {evidence_id}")
    return dict(row)


def _normalise_aliases(
    aliases: Any,
    *,
    canonical_name: str,
    default_source_id: str,
    default_evidence_id: str,
) -> list[dict[str, Any]]:
    if aliases is None:
        aliases = []
    if not isinstance(aliases, list):
        raise ValueError("aliases must be a list")
    result = [{
        "alias_text": canonical_name,
        "language": "",
        "alias_type": "canonical",
        "resolution_status": "confirmed",
        "source_id": default_source_id,
        "evidence_id": default_evidence_id,
        "confidence": None,
    }]
    for entry in aliases:
        item = {"alias_text": entry} if isinstance(entry, str) else dict(entry)
        alias_text = _nonempty(item.get("alias_text") or item.get("alias"), "alias_text")
        alias_type = str(item.get("alias_type") or "localized")
        resolution_status = str(item.get("resolution_status") or "confirmed")
        if alias_type not in EVENT_ALIAS_TYPES:
            raise ValueError(f"Unsupported event alias_type: {alias_type}")
        if resolution_status not in EVENT_ALIAS_STATUSES:
            raise ValueError(f"Unsupported event alias resolution_status: {resolution_status}")
        result.append({
            "alias_text": alias_text,
            "language": str(item.get("language") or ""),
            "alias_type": alias_type,
            "resolution_status": resolution_status,
            "source_id": str(item.get("source_id") or default_source_id),
            "evidence_id": str(item.get("evidence_id") or default_evidence_id),
            "confidence": check_confidence(item.get("confidence")),
        })
    # Deduplicate without losing first occurrence or source/evidence provenance.
    unique: dict[tuple[str, str], dict[str, Any]] = {}
    for item in result:
        key = (normalize_name(item["alias_text"]), item["language"])
        unique.setdefault(key, item)
    return list(unique.values())


def upsert_event_template(conn: sqlite3.Connection, template: dict[str, Any]) -> dict[str, Any]:
    """Version an event template and append its supporting/contradicting evidence.

    Event evidence is mandatory. A status such as 'confirmed' is never inferred
    from a source type or an AI-generated summary; callers must supply that label.
    """
    event_id = _nonempty(template.get("event_id"), "event_id")
    canonical_name = _nonempty(template.get("canonical_name") or template.get("name"), "canonical_name")
    event_type = _nonempty(template.get("event_type"), "event_type")
    status = str(template.get("status") or "community")
    if status not in EVENT_TEMPLATE_STATUSES:
        raise ValueError(f"Unsupported event template status: {status}")

    duration = template.get("duration_days")
    if duration is not None:
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration <= 0:
            raise ValueError("duration_days must be a positive number or null")

    timezone_name = template.get("timezone")
    if timezone_name:
        try:
            ZoneInfo(str(timezone_name))
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Unknown IANA timezone: {timezone_name}") from exc

    access_conditions = _json_object(template.get("access_conditions"), "access_conditions")
    rules = _json_object(template.get("rules"), "rules")
    notes = str(template.get("notes") or "")
    evidence_links = template.get("evidence") or []
    if not isinstance(evidence_links, list) or not evidence_links:
        raise ValueError(f"Event {event_id} requires at least one evidence link")

    checked_evidence: list[tuple[dict[str, Any], str, str]] = []
    for link in evidence_links:
        if isinstance(link, str):
            item = {"evidence_id": link}
        else:
            item = dict(link)
        evidence_id = _nonempty(item.get("evidence_id"), "evidence_id")
        stance = str(item.get("stance") or "supports")
        if stance not in EVENT_EVIDENCE_STANCES:
            raise ValueError(f"Unsupported event evidence stance: {stance}")
        evidence = _evidence(conn, evidence_id)
        checked_evidence.append((evidence, stance, str(item.get("note") or "")))

    source_id = str(template.get("source_id") or checked_evidence[0][0]["source_id"])
    _source(conn, source_id)
    aliases = _normalise_aliases(
        template.get("aliases"),
        canonical_name=canonical_name,
        default_source_id=source_id,
        default_evidence_id=checked_evidence[0][0]["evidence_id"],
    )
    for alias in aliases:
        _source(conn, alias["source_id"])
        alias_evidence = _evidence(conn, alias["evidence_id"])
        if alias["source_id"] != alias_evidence["source_id"]:
            raise ValueError("Event alias source_id must match its evidence source_id")

    payload = {
        "event_id": event_id,
        "canonical_name": canonical_name,
        "event_type": event_type,
        "duration_days": duration,
        "recurrence_text": template.get("recurrence_text"),
        "timezone": str(timezone_name) if timezone_name else None,
        "access_conditions": access_conditions,
        "rules": rules,
        "status": status,
        "source_id": source_id,
        "notes": notes,
        "aliases": aliases,
    }
    template_json = canonical_json(payload)
    content_hash = sha256_text(template_json)
    stamp = now_iso()

    with transaction(conn):
        old = conn.execute(
            "SELECT * FROM event_templates WHERE event_id=?", (event_id,)
        ).fetchone()
        latest = conn.execute(
            """SELECT version,content_hash FROM event_template_versions
               WHERE event_id=? ORDER BY version DESC LIMIT 1""",
            (event_id,),
        ).fetchone()

        if latest and latest["content_hash"] == content_hash:
            version = int(latest["version"])
            change_kind = "unchanged"
        else:
            version = int(latest["version"]) + 1 if latest else 1
            change_kind = "initial" if latest is None else "template_changed"
            conn.execute(
                """INSERT INTO event_templates(
                     event_id,canonical_name,event_type,duration_days,recurrence_text,timezone,
                     access_conditions_json,rules_json,status,source_id,notes,updated_at
                   ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(event_id) DO UPDATE SET
                     canonical_name=excluded.canonical_name,
                     event_type=excluded.event_type,
                     duration_days=excluded.duration_days,
                     recurrence_text=excluded.recurrence_text,
                     timezone=excluded.timezone,
                     access_conditions_json=excluded.access_conditions_json,
                     rules_json=excluded.rules_json,
                     status=excluded.status,
                     source_id=excluded.source_id,
                     notes=excluded.notes,
                     updated_at=excluded.updated_at""",
                (
                    event_id, canonical_name, event_type, duration,
                    payload["recurrence_text"], payload["timezone"],
                    canonical_json(access_conditions), canonical_json(rules),
                    status, source_id, notes, stamp,
                ),
            )
            conn.execute(
                """INSERT INTO event_template_versions(
                     event_id,version,source_id,status,template_json,content_hash,change_kind,captured_at
                   ) VALUES(?,?,?,?,?,?,?,?)""",
                (event_id, version, source_id, status, template_json, content_hash, change_kind, stamp),
            )

        # Evidence can be added later without creating a fake template revision.
        for evidence, stance, note in checked_evidence:
            conn.execute(
                """INSERT OR IGNORE INTO event_template_evidence(
                     event_id,event_version,evidence_id,stance,note
                   ) VALUES(?,?,?,?,?)""",
                (event_id, version, evidence["evidence_id"], stance, note),
            )

        for alias in aliases:
            conn.execute(
                """INSERT OR IGNORE INTO event_aliases(
                     event_id,alias_text,normalized_alias,language,alias_type,
                     resolution_status,source_id,evidence_id,confidence,created_at
                   ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (
                    event_id, alias["alias_text"], normalize_name(alias["alias_text"]),
                    alias["language"], alias["alias_type"], alias["resolution_status"],
                    alias["source_id"], alias["evidence_id"], alias["confidence"], stamp,
                ),
            )

    return {"event_id": event_id, "version": version, "change_kind": change_kind}


def add_event_observation(conn: sqlite3.Connection, observation: dict[str, Any]) -> dict[str, Any]:
    """Append an immutable schedule observation; a reused ID cannot silently change."""
    observation_id = _nonempty(observation.get("observation_id"), "observation_id")
    event_id = _nonempty(observation.get("event_id"), "event_id")
    if conn.execute("SELECT 1 FROM event_templates WHERE event_id=?", (event_id,)).fetchone() is None:
        raise ValueError(f"Unknown event_id: {event_id}")

    schedule_kind = str(observation.get("schedule_kind") or "")
    status = str(observation.get("status") or "")
    if schedule_kind not in EVENT_SCHEDULE_KINDS:
        raise ValueError(f"Unsupported event schedule_kind: {schedule_kind}")
    if status not in EVENT_OBSERVATION_STATUSES:
        raise ValueError(f"Unsupported event observation status: {status}")
    required_statuses = _REQUIRED_OBSERVATION_STATUS.get(schedule_kind)
    if required_statuses and status not in required_statuses:
        raise ValueError(
            f"{schedule_kind} observations must use one of: {', '.join(sorted(required_statuses))}"
        )

    evidence_id = _nonempty(observation.get("evidence_id"), "evidence_id")
    evidence = _evidence(conn, evidence_id)
    source_id = str(observation.get("source_id") or evidence["source_id"])
    _source(conn, source_id)
    if source_id != evidence["source_id"]:
        raise ValueError("Observation source_id must match its evidence source_id")

    observed_at = _normalise_temporal(observation.get("observed_at"), "observed_at", required=True)
    starts_at = _normalise_temporal(observation.get("starts_at"), "starts_at")
    ends_at = _normalise_temporal(observation.get("ends_at"), "ends_at")
    if starts_at and ends_at and starts_at > ends_at:
        raise ValueError("starts_at must be earlier than or equal to ends_at")
    details = _json_object(observation.get("details"), "details")
    server_scope = observation.get("server_scope")
    region = observation.get("region")
    payload = {
        "event_id": event_id,
        "server_scope": str(server_scope) if server_scope else None,
        "region": str(region) if region else None,
        "starts_at": starts_at,
        "ends_at": ends_at,
        "observed_at": observed_at,
        "schedule_kind": schedule_kind,
        "status": status,
        "source_id": source_id,
        "evidence_id": evidence_id,
        "details_json": canonical_json(details),
    }

    with transaction(conn):
        old = conn.execute(
            "SELECT * FROM event_observations WHERE observation_id=?", (observation_id,)
        ).fetchone()
        if old is not None:
            current = {key: old[key] for key in payload}
            if current != payload:
                raise ValueError(
                    f"Observation {observation_id} is immutable; use a new observation_id for a correction"
                )
            return {"observation_id": observation_id, "change_kind": "unchanged"}
        conn.execute(
            """INSERT INTO event_observations(
                 observation_id,event_id,server_scope,region,starts_at,ends_at,observed_at,
                 schedule_kind,status,source_id,evidence_id,details_json
               ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                observation_id, event_id, payload["server_scope"], payload["region"],
                starts_at, ends_at, observed_at, schedule_kind, status,
                source_id, evidence_id, payload["details_json"],
            ),
        )
    return {"observation_id": observation_id, "change_kind": "created"}


def import_event_catalog(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    """Import a normalized event catalogue. Re-imports are idempotent."""
    if not isinstance(data, dict):
        raise ValueError("Event catalogue root must be a JSON object")
    sources = data.get("sources") or []
    evidence_records = data.get("evidence") or []
    events = data.get("events") or []
    if not all(isinstance(part, list) for part in (sources, evidence_records, events)):
        raise ValueError("sources, evidence and events must be JSON arrays")
    if not events:
        raise ValueError("Event catalogue contains no event templates")

    report = {
        "sources_registered": 0,
        "evidence_registered": 0,
        "event_templates_created": 0,
        "event_templates_updated": 0,
        "event_templates_unchanged": 0,
        "observations_created": 0,
        "observations_unchanged": 0,
    }
    with transaction(conn):
        for source in sources:
            register_source(conn, dict(source))
            report["sources_registered"] += 1
        for item in evidence_records:
            evidence = dict(item)
            add_evidence_snapshot(conn, evidence)
            report["evidence_registered"] += 1
        for raw_event in events:
            event = dict(raw_event)
            result = upsert_event_template(conn, event)
            key = {
                "initial": "event_templates_created",
                "template_changed": "event_templates_updated",
                "unchanged": "event_templates_unchanged",
            }[result["change_kind"]]
            report[key] += 1
            for raw_observation in event.get("observations") or []:
                observation = dict(raw_observation)
                observation.setdefault("event_id", result["event_id"])
                obs_result = add_event_observation(conn, observation)
                report[
                    "observations_created" if obs_result["change_kind"] == "created"
                    else "observations_unchanged"
                ] += 1
    return report


def event_stats(conn: sqlite3.Connection) -> dict[str, int]:
    return {
        "event_templates": int(conn.execute("SELECT COUNT(*) FROM event_templates").fetchone()[0]),
        "event_template_versions": int(conn.execute("SELECT COUNT(*) FROM event_template_versions").fetchone()[0]),
        "event_aliases": int(conn.execute("SELECT COUNT(*) FROM event_aliases").fetchone()[0]),
        "event_observations": int(conn.execute("SELECT COUNT(*) FROM event_observations").fetchone()[0]),
        "forecast_observations": int(conn.execute(
            "SELECT COUNT(*) FROM event_observations WHERE schedule_kind='community_forecast'"
        ).fetchone()[0]),
    }


def _format_event_observation(row: sqlite3.Row) -> list[str]:
    details = json.loads(row["details_json"] or "{}")
    label = f"{row['schedule_kind']} / {row['status']}"
    lines = [f"  • Наблюдение: {label}; зафиксировано {row['observed_at']}."]
    if row["starts_at"]:
        if len(str(row["starts_at"])) == 10:
            lines.append(f"    Дата по источнику (без точного времени): {row['starts_at']}.")
        else:
            lines.append(f"    Дата/начало: {row['starts_at']}.")
    if row["ends_at"]:
        lines.append(f"    Окончание: {row['ends_at']}.")
    if row["region"]:
        lines.append(f"    Регион: {row['region']}.")
    if row["server_scope"]:
        lines.append(f"    Сервер: {row['server_scope']}.")
    time_start = details.get("local_start_time")
    time_end = details.get("local_end_time")
    timezone_name = details.get("timezone")
    if time_start:
        time_label = str(time_start)
        if time_end:
            time_label += f"–{time_end}"
        if timezone_name:
            time_label += f" ({timezone_name})"
        lines.append(f"    Время по записи источника: {time_label}.")
    target_date = details.get("target_date")
    publication_date = details.get("publication_date")
    if target_date:
        lines.append(f"    Дата, указанная в прогнозе: {target_date}.")
    if publication_date:
        lines.append(f"    Дата публикации прогноза: {publication_date}.")
    if details.get("note"):
        lines.append(f"    Примечание: {details['note']}")
    if row["source_title"]:
        lines.append(f"    Источник: {row['source_title']} ({row['source_type']}).")
    if row["evidence_excerpt"]:
        excerpt = str(row["evidence_excerpt"]).replace("\n", " ").strip()
        if len(excerpt) > 220:
            excerpt = excerpt[:217].rstrip() + "..."
        lines.append(f"    Основание: {excerpt}")
    return lines


def format_event_context(
    conn: sqlite3.Connection,
    query: str,
    *,
    max_events: int = 6,
    max_observations_per_event: int = 3,
    max_chars: int = 3000,
) -> str:
    """Render event records without turning forecasts or old reports into live facts."""
    import re

    event_terms = re.compile(
        r"(событи|ивент|рейтинг|календар|расписан|прогноз|ивнт|event|ranking|schedule)",
        re.IGNORECASE,
    )
    if not query:
        return ""

    normalized_query = normalize_name(query)
    alias_rows = conn.execute(
        """SELECT DISTINCT event_id FROM event_aliases
           WHERE resolution_status='confirmed'
             AND length(normalized_alias)>=3
             AND instr(?,normalized_alias)>0
           ORDER BY event_id""",
        (normalized_query,),
    ).fetchall()
    matched_ids = [str(row["event_id"]) for row in alias_rows]
    if not matched_ids and not event_terms.search(query):
        return ""

    if matched_ids:
        placeholders = ",".join("?" for _ in matched_ids)
        templates = conn.execute(
            f"""SELECT * FROM event_templates WHERE event_id IN ({placeholders})
                ORDER BY CASE status
                  WHEN 'official' THEN 0 WHEN 'confirmed' THEN 1 WHEN 'community' THEN 2
                  WHEN 'forecast' THEN 3 WHEN 'hypothesis' THEN 4 ELSE 5 END,
                  updated_at DESC LIMIT ?""",
            (*matched_ids, max_events),
        ).fetchall()
    else:
        templates = conn.execute(
            """SELECT * FROM event_templates
               ORDER BY CASE status
                 WHEN 'official' THEN 0 WHEN 'confirmed' THEN 1 WHEN 'community' THEN 2
                 WHEN 'forecast' THEN 3 WHEN 'hypothesis' THEN 4 ELSE 5 END,
                 updated_at DESC LIMIT ?""",
            (max_events,),
        ).fetchall()

    if not templates:
        return (
            "КАТАЛОГ СОБЫТИЙ NOCTURNE: подходящей карточки пока нет. "
            "Не восстанавливай календарь по памяти; нужен свежий игровой экран или анонс."
        )

    lines = [
        "СТРУКТУРИРОВАННЫЕ ДАННЫЕ СОБЫТИЙ NOCTURNE:",
        "Статус шаблона, тип наблюдения и статус расписания независимы. "
        "Прогноз не является анонсом; старые записи не переносятся на будущие даты.",
    ]
    for event in templates:
        lines.append(
            f"\nСобытие: {event['canonical_name']} "
            f"[тип={event['event_type']}; статус={event['status']}; id={event['event_id']}]"
        )
        if event["status"] == "outdated":
            lines.append("  • Архивная карточка: не использовать как текущее расписание и не экстраполировать.")
        if event["duration_days"] is not None:
            lines.append(f"  • Длительность по источнику: {event['duration_days']} дн.")
        if event["recurrence_text"]:
            lines.append(f"  • Повторяемость по источнику: {event['recurrence_text']}.")
        if event["timezone"]:
            lines.append(f"  • Часовой пояс карточки: {event['timezone']}.")

        template_version = conn.execute(
            """SELECT MAX(version) FROM event_template_versions WHERE event_id=?""",
            (event["event_id"],),
        ).fetchone()[0]
        template_evidence = conn.execute(
            """SELECT te.stance,te.note,e.evidence_id,e.review_status,e.excerpt,
                      s.title AS source_title,s.source_type AS source_type
               FROM event_template_evidence te
               JOIN evidence_snapshots e ON e.evidence_id=te.evidence_id
               JOIN sources s ON s.source_id=e.source_id
               WHERE te.event_id=? AND te.event_version=?
               ORDER BY s.title,e.evidence_id""",
            (event["event_id"], template_version),
        ).fetchall()
        for item in template_evidence:
            lines.append(
                f"  • Основание шаблона: {item['source_title']} ({item['source_type']}; "
                f"{item['stance']}; {item['review_status']}; evidence={item['evidence_id']})."
            )
            if item["note"]:
                lines.append(f"    Связь с тезисом: {item['note']}")
            if item["excerpt"]:
                excerpt = str(item["excerpt"]).replace("\n", " ").strip()
                if len(excerpt) > 180:
                    excerpt = excerpt[:177].rstrip() + "..."
                lines.append(f"    Выдержка: {excerpt}")

        for field, label in (
            ("access_conditions_json", "Условия участия"),
            ("rules_json", "Правила"),
        ):
            value = json.loads(event[field] or "{}")
            if value:
                rendered = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
                lines.append(f"  • {label}: {rendered[:500]}")

        observations = conn.execute(
            """SELECT o.*, s.title AS source_title, s.source_type AS source_type,
                      e.excerpt AS evidence_excerpt
               FROM event_observations o
               LEFT JOIN sources s ON s.source_id=o.source_id
               LEFT JOIN evidence_snapshots e ON e.evidence_id=o.evidence_id
               WHERE o.event_id=?
               ORDER BY o.observed_at DESC, o.observation_id
               LIMIT ?""",
            (event["event_id"], max_observations_per_event),
        ).fetchall()
        if not observations:
            lines.append("  • Данных о датах/времени пока нет.")
        else:
            for observation in observations:
                lines.extend(_format_event_observation(observation))

        if event["notes"]:
            lines.append(f"  • Ограничение источника: {event['notes']}")

    rendered = "\n".join(lines)
    return rendered if len(rendered) <= max_chars else rendered[:max_chars - 24].rstrip() + "\n[контекст событий обрезан]"
