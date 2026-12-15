"""Deterministic, evidence-labelled player roster and resource report."""
from __future__ import annotations

import html
import json
import time
from typing import Any

from .game.calculator import GameCalculator
from .knowledge import ATTRIBUTE_NAMES, GameKnowledge


FOCUS_ALIASES = {
    "сила": "strength",
    "strength": "strength",
    "харизма": "allure",
    "обаяние": "allure",
    "allure": "allure",
    "интеллект": "intellect",
    "intellect": "intellect",
    "воля": "spirit",
    "дух": "spirit",
    "spirit": "spirit",
}


def _nonnegative_number(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value) if value >= 0 else None
    if isinstance(value, str):
        normalized = value.replace(" ", "").replace(",", "").strip()
        if normalized.isdigit():
            return int(normalized)
    return None


def _profile_extra(profile: dict[str, Any]) -> dict[str, Any]:
    try:
        extra = json.loads(profile.get("profile_json") or "{}")
    except (ValueError, TypeError):
        return {}
    return extra if isinstance(extra, dict) else {}



def _field_timestamp(profile: dict[str, Any], extra: dict[str, Any], field: str) -> float | None:
    stamps = extra.get("_field_updated_at")

    # An import's local upload time is not the time when the game data was
    # captured. Respect only source-confirmed per-field dates or a legacy
    # export-wide updated_at value.
    if extra.get("import_source") == "user_supplied_json":
        known_fields = extra.get("_import_timestamp_fields")
        if isinstance(known_fields, list):
            if field in known_fields:
                value = stamps.get(field) if isinstance(stamps, dict) else None
                if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
                    return float(value)
                return None
        source_updated = extra.get("updated_at")
        if isinstance(source_updated, str):
            try:
                from datetime import datetime
                parsed = datetime.fromisoformat(source_updated.replace("Z", "+00:00"))
                if parsed.tzinfo is not None and parsed.utcoffset() is not None:
                    return parsed.timestamp()
            except ValueError:
                pass
        return None

    if isinstance(stamps, dict):
        value = stamps.get(field)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
            return float(value)
    imported = extra.get("imported_at")
    if isinstance(imported, str):
        try:
            from datetime import datetime
            parsed = datetime.fromisoformat(imported.replace("Z", "+00:00"))
            if parsed.tzinfo is not None and parsed.utcoffset() is not None:
                return parsed.timestamp()
        except ValueError:
            pass
    legacy = profile.get("updated_at")
    if isinstance(legacy, (int, float)) and legacy > 0:
        return float(legacy)
    return None


def _age_label(age_seconds: float) -> str:
    age = max(0, int(age_seconds))
    if age < 3600:
        return f"{max(1, age // 60)} мин. назад"
    if age < 48 * 3600:
        return f"{age // 3600} ч. назад"
    return f"{age // 86400} дн. назад"

def _resolve_owned_warden(
    record: dict[str, Any],
    knowledge: GameKnowledge,
) -> dict[str, Any] | None:
    entity_id = record.get("id")
    if entity_id is not None:
        match = knowledge.find_entity("wardens", str(entity_id))
        if match:
            return match
    for key in ("name_ru", "name", "warden", "title"):
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            match = knowledge.find_entity("wardens", value.strip())
            if match:
                return match
    return None


def _talent_stars(entity: dict[str, Any]) -> dict[str, int]:
    totals = {key: 0 for key in ATTRIBUTE_NAMES}
    for talent in entity.get("talents") or []:
        if not isinstance(talent, dict):
            continue
        attribute = str(talent.get("attribute") or "").casefold()
        if attribute in totals:
            try:
                stars = int(talent.get("stars") or 0)
            except (TypeError, ValueError):
                continue
            if stars > 0:
                totals[attribute] += stars
    return totals


def build_player_plan(
    profile: dict[str, Any] | None,
    knowledge: GameKnowledge,
    calculator: GameCalculator,
    *,
    now: float | None = None,
) -> str:
    """Create an evidence-labelled snapshot; never claims archived potential is live power."""
    if not profile:
        return (
            "Пока нет игрового профиля. Заполни его командой /setprofile "
            "или пришли JSON-экспорт в личный чат."
        )

    extra = _profile_extra(profile)
    now = time.time() if now is None else float(now)
    server = str(profile.get("server") or "не указан")
    region = str(profile.get("region") or "не указан")
    level = _nonnegative_number(profile.get("level"))
    focus_raw = str(extra.get("focus") or "").strip()
    focus = FOCUS_ALIASES.get(focus_raw.casefold())
    blood_field = "blood"
    blood = _nonnegative_number(extra.get("blood"))
    resources = extra.get("resources")
    if blood is None and isinstance(resources, dict):
        blood = _nonnegative_number(resources.get("blood"))
        blood_field = "resources"
    blood_updated_at = _field_timestamp(profile, extra, blood_field) if blood is not None else None
    blood_age_seconds = max(0.0, now - blood_updated_at) if blood_updated_at else None
    blood_is_stale = blood_age_seconds is not None and blood_age_seconds > 24 * 3600

    lines = [
        "<b>🦇 ПЕРСОНАЛЬНЫЙ ПЛАН · NOCTURNE</b>",
        f"Сервер: <b>{html.escape(server)}</b> · регион: <b>{html.escape(region)}</b>",
        f"Уровень аккаунта: <b>{level if level is not None else 'не указан'}</b>",
    ]
    if focus:
        lines.append(f"Основной атрибут: <b>{ATTRIBUTE_NAMES[focus]}</b>")
    elif focus_raw:
        lines.append(f"Указанный фокус: <b>{html.escape(focus_raw)}</b> (не распознан в архивном справочнике).")
    else:
        lines.append("Основной атрибут: не указан.")

    owned = extra.get("wardens")
    owned = owned if isinstance(owned, list) else []
    resolved: list[tuple[str, dict[str, int]]] = []
    unknown: list[str] = []
    seen_ids: set[int] = set()
    for item in owned[:200]:
        if not isinstance(item, dict):
            continue
        entity = _resolve_owned_warden(item, knowledge)
        if not entity:
            name = str(item.get("name_ru") or item.get("name") or item.get("id") or "без названия")
            unknown.append(name[:80])
            continue
        try:
            entity_id = int(entity.get("id") or 0)
        except (TypeError, ValueError):
            entity_id = 0
        if entity_id and entity_id in seen_ids:
            continue
        if entity_id:
            seen_ids.add(entity_id)
        display = knowledge._display_name("wardens", entity)
        resolved.append((display, _talent_stars(entity)))

    lines.append("")
    lines.append(
        f"<b>Смотрители в импорте:</b> {len(owned)} · "
        f"распознано по архивному каталогу: {len(resolved)}"
    )
    if resolved:
        aggregate = {key: 0 for key in ATTRIBUTE_NAMES}
        for _name, stars in resolved:
            for attribute, amount in stars.items():
                aggregate[attribute] += amount
        if focus:
            ranked = sorted(
                resolved,
                key=lambda pair: pair[1].get(focus, 0),
                reverse=True,
            )
            ranked = [item for item in ranked if item[1].get(focus, 0) > 0]
            lines.append(
                f"Архивные таланты по {ATTRIBUTE_NAMES[focus].casefold()}: "
                f"<b>{aggregate[focus]}★</b> суммарно по распознанному составу."
            )
            if ranked:
                lines.append("<b>Смотрители с наибольшим архивным набором по этому атрибуту:</b>")
                for name, stars in ranked[:5]:
                    lines.append(
                        f"• {html.escape(name)} — {stars[focus]}★ "
                        f"(Сила {stars['strength']} · Харизма {stars['allure']} · "
                        f"Интеллект {stars['intellect']} · Воля {stars['spirit']})"
                    )
            else:
                lines.append("В распознанном составе нет архивных талантов по выбранному атрибуту.")
        else:
            lines.append("<b>Архивные таланты по составу:</b>")
            for attribute, amount in aggregate.items():
                lines.append(f"• {ATTRIBUTE_NAMES[attribute]}: {amount}★")
        lines.append(
            "<i>Это сумма звёзд талантов в статическом каталоге, а не текущий уровень "
            "прокачки и не рейтинг эффективности Смотрителей.</i>"
        )
    else:
        lines.append(
            "Состав Смотрителей пока не удалось связать с архивом. "
            "Проверь ID или имена в JSON-экспорте."
        )

    if unknown:
        preview = ", ".join(html.escape(name) for name in unknown[:6])
        lines.append(f"Не распознаны: {preview}" + ("…" if len(unknown) > 6 else ""))

    if level is not None and level >= 1:
        cost = calculator.blood_cost(level)
        if cost:
            amount = int(cost["cost"])
            confidence = cost["confidence"]
            label = (
                "наблюдение API"
                if confidence == "exact_api_observation"
                else "историческая оценка"
            )
            lines.append("")
            lines.append(
                f"<b>Следующий переход {level} → {level + 1}:</b> "
                f"{amount:,}".replace(",", " ")
                + f" крови · {label}."
            )
            if blood is not None and blood_age_seconds is not None:
                age_text = _age_label(blood_age_seconds)
                if blood_is_stale:
                    lines.append(
                        f"⚠️ Запас крови в сохранённом снимке: <b>{blood:,}</b> "
                        f"(обновлён {age_text}). Снимок старше 24 часов, "
                        "по нему нельзя надёжно оценить, хватает ли ресурсов. Обнови профиль.".replace(",", " ")
                    )
                else:
                    difference = blood - amount
                    lines.append(f"Запас крови обновлён {age_text}.")
                    if difference >= 0:
                        lines.append(
                            f"По свежему снимку хватит. Остаток после перехода: "
                            f"<b>{difference:,}</b>.".replace(",", " ")
                        )
                    else:
                        lines.append(
                            f"По свежему снимку до перехода не хватает "
                            f"<b>{-difference:,}</b> крови.".replace(",", " ")
                        )
            elif blood is not None:
                lines.append(
                    f"Запас крови в профиле: <b>{blood:,}</b>, но дата снимка неизвестна. "
                    "Не буду утверждать, хватает ли его на переход.".replace(",", " ")
                )
            else:
                lines.append("Запас крови не указан, поэтому дефицит посчитать нельзя.")
            lines.append(f"<i>{html.escape(str(cost['note']))}</i>")
        else:
            lines.append("")
            lines.append(
                f"Для перехода {level} → {level + 1} в архиве нет сохранённой цены. "
                "Не интерполирую её."
            )
    elif level is None:
        lines.append("")
        lines.append("Добавь уровень аккаунта через /setprofile, чтобы проверить ближайшую стоимость крови.")

    if blood is None:
        lines.append("Запас крови не сохранён. Его можно добавить через /setprofile blood=ЧИСЛО.")

    lines += [
        "",
        "<b>Что ещё нужно для точного плана</b>",
        "Актуальные уровни прокачки Смотрителей, их таланты, запас ресурсов и цель игрока. "
        "Сейчас я вижу только то, что есть в профиле.",
        "<i>Источник: локальный архив калькулятора. Баланс текущей версии игры может отличаться.</i>",
    ]
    return "\n".join(lines)[:3900]
