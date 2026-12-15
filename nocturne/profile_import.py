"""Strict parser for player-supplied NOCTURNE game profile exports."""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from typing import Any

MAX_EXPORT_BYTES = 512_000
MAX_COLLECTION_ITEMS = 200
MAX_NESTING_DEPTH = 6
MAX_TOTAL_NODES = 5_000
SENSITIVE_KEY_RE = re.compile(
    r"(?:password|passwd|cookie|token|secret|authorization|auth|"
    r"session|account[_-]?id|user[_-]?id|email|phone|credential)",
    re.IGNORECASE,
)
ALLOWED_TOP_LEVEL = {
    "schema_version",
    "server",
    "region",
    "level",
    "focus",
    "goal",
    "warden",
    "blood",
    "event",
    "resources",
    "wardens",
    "lovers",
    "items",
    "updated_at",
    "field_updated_at",
}
PROFILE_DATA_FIELDS = {
    "server", "region", "level", "focus", "goal", "warden", "blood",
    "event", "resources", "wardens", "lovers", "items",
}


class ProfileImportError(ValueError):
    """Raised when an uploaded game profile is not safe or does not match schema."""


def _clean_value(value: Any, *, depth: int, budget: list[int]) -> Any:
    budget[0] += 1
    if budget[0] > MAX_TOTAL_NODES:
        raise ProfileImportError("Файл содержит слишком много элементов.")
    if depth > MAX_NESTING_DEPTH:
        raise ProfileImportError("Слишком глубокая вложенность JSON.")

    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        if abs(value) > 10**18:
            raise ProfileImportError("Числовое значение выходит за допустимые пределы.")
        return value
    if isinstance(value, float):
        if not math.isfinite(value) or abs(value) > 10**18:
            raise ProfileImportError("Недопустимое числовое значение.")
        return value
    if isinstance(value, str):
        return value.strip()[:500]
    if isinstance(value, list):
        if len(value) > MAX_COLLECTION_ITEMS:
            raise ProfileImportError("Слишком большая коллекция в профиле.")
        return [
            _clean_value(item, depth=depth + 1, budget=budget)
            for item in value
        ]
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        if len(value) > 200:
            raise ProfileImportError("Слишком много полей в объекте.")
        for raw_key, item in value.items():
            key = str(raw_key).strip()
            if not key or len(key) > 80:
                raise ProfileImportError("Недопустимое имя поля.")
            if SENSITIVE_KEY_RE.search(key):
                raise ProfileImportError(
                    f"В файле обнаружено чувствительное поле «{key}». "
                    "Удаляй данные авторизации и личные идентификаторы; они не нужны профилю."
                )
            cleaned[key] = _clean_value(item, depth=depth + 1, budget=budget)
        return cleaned
    raise ProfileImportError(f"Неподдерживаемый тип данных: {type(value).__name__}.")


def parse_player_export(raw: bytes) -> dict[str, Any]:
    """Parse and normalize a JSON profile with an explicit, limited game-data schema."""
    if not raw:
        raise ProfileImportError("Файл пуст.")
    if len(raw) > MAX_EXPORT_BYTES:
        raise ProfileImportError("Максимальный размер файла профиля — 512 КБ.")
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProfileImportError("Не удалось прочитать JSON в кодировке UTF-8.") from exc
    if not isinstance(payload, dict):
        raise ProfileImportError("Корневой элемент JSON должен быть объектом.")

    unknown = sorted(set(payload) - ALLOWED_TOP_LEVEL)
    if unknown:
        raise ProfileImportError(
            "Неизвестные верхнеуровневые поля: " + ", ".join(str(item) for item in unknown[:8])
        )
    version = payload.get("schema_version", 1)
    if version != 1:
        raise ProfileImportError(f"Версия схемы {version!r} не поддерживается.")

    cleaned = _clean_value(payload, depth=0, budget=[0])
    cleaned["schema_version"] = 1

    for key in ("server", "region", "focus", "goal", "warden", "event", "updated_at"):
        if key in cleaned and cleaned[key] is not None and not isinstance(cleaned[key], str):
            raise ProfileImportError(f"Поле {key} должно быть текстом.")

    if "level" in cleaned and cleaned["level"] is not None:
        level = cleaned["level"]
        if isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= 100_000:
            raise ProfileImportError("Уровень должен быть целым числом от 1 до 100000.")

    if cleaned.get("updated_at") is not None:
        parse_snapshot_timestamp(cleaned["updated_at"])

    if "field_updated_at" in cleaned:
        stamps = cleaned["field_updated_at"]
        if not isinstance(stamps, dict):
            raise ProfileImportError("Поле field_updated_at должно быть объектом.")
        if len(stamps) > len(PROFILE_DATA_FIELDS):
            raise ProfileImportError("Слишком много временных меток профиля.")
        unknown_fields = sorted(set(stamps) - PROFILE_DATA_FIELDS)
        if unknown_fields:
            raise ProfileImportError(
                "Неизвестные поля в field_updated_at: " + ", ".join(unknown_fields[:8])
            )
        for field, stamp in stamps.items():
            parse_snapshot_timestamp(stamp, field=field)

    if "blood" in cleaned and cleaned["blood"] is not None:
        blood = cleaned["blood"]
        if isinstance(blood, bool) or not isinstance(blood, (int, float)) or blood < 0:
            raise ProfileImportError("Запас крови должен быть неотрицательным числом.")

    if "resources" in cleaned:
        resources = cleaned["resources"]
        if not isinstance(resources, dict):
            raise ProfileImportError("Поле resources должно быть объектом.")
        if len(resources) > 30:
            raise ProfileImportError("В resources допускается не более 30 типов ресурсов.")
        for name, amount in resources.items():
            if isinstance(amount, bool) or not isinstance(amount, (int, float, str)):
                raise ProfileImportError(f"Недопустимое значение ресурса: {name}.")
            if isinstance(amount, (int, float)) and amount < 0:
                raise ProfileImportError(f"Количество ресурса {name} не может быть отрицательным.")

    for key in ("wardens", "lovers", "items"):
        if key in cleaned:
            collection = cleaned[key]
            if not isinstance(collection, list):
                raise ProfileImportError(f"Поле {key} должно быть массивом.")
            if any(not isinstance(item, dict) for item in collection):
                raise ProfileImportError(f"Все элементы {key} должны быть объектами.")

    return cleaned



def parse_snapshot_timestamp(value: Any, *, field: str = "updated_at") -> float:
    """Parse an explicit timezone-aware ISO-8601 timestamp from a profile export."""
    if not isinstance(value, str) or not value.strip():
        raise ProfileImportError(f"Временная метка {field} должна быть ISO-датой с часовым поясом.")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ProfileImportError(
            f"Некорректная дата в поле {field}; используй ISO-8601 с часовым поясом."
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ProfileImportError(
            f"В поле {field} должен быть указан часовой пояс, например Z или +03:00."
        )
    return parsed.timestamp()


def build_player_export(profile_row: dict[str, Any]) -> bytes:
    """Build a safe, round-trippable JSON export of game data, excluding private notes and internals."""
    if not isinstance(profile_row, dict):
        raise ProfileImportError("Игровой профиль не найден.")

    payload: dict[str, Any] = {"schema_version": 1}
    for key in ("server", "region", "level"):
        value = profile_row.get(key)
        if value is not None:
            payload[key] = str(value) if key in {"server", "region"} else value

    try:
        extra = json.loads(profile_row.get("profile_json") or "{}")
    except (TypeError, ValueError) as exc:
        raise ProfileImportError("Сохранённый профиль повреждён и не может быть экспортирован.") from exc
    if not isinstance(extra, dict):
        raise ProfileImportError("Сохранённый профиль имеет неверный формат.")

    for key in ("focus", "goal", "warden", "blood", "event", "resources", "wardens", "lovers", "items"):
        if key in extra and extra[key] is not None:
            payload[key] = extra[key]

    raw_timestamps = extra.get("_field_updated_at")
    if isinstance(raw_timestamps, dict):
        exported_timestamps: dict[str, str] = {}
        for field, stamp in raw_timestamps.items():
            if field not in PROFILE_DATA_FIELDS:
                continue
            if isinstance(stamp, bool) or not isinstance(stamp, (int, float)) or stamp <= 0:
                continue
            try:
                exported_timestamps[field] = (
                    datetime.fromtimestamp(float(stamp), tz=timezone.utc)
                    .replace(microsecond=0)
                    .isoformat()
                    .replace("+00:00", "Z")
                )
            except (OverflowError, OSError, ValueError):
                continue
        if exported_timestamps:
            payload["field_updated_at"] = exported_timestamps

    # Reuse the same strict schema and nested sensitive-key checks as the importer.
    normalized = parse_player_export(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    data = json.dumps(normalized, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    if len(data) > MAX_EXPORT_BYTES:
        raise ProfileImportError("Профиль слишком большой для безопасного экспорта (лимит 512 КБ).")
    return data
