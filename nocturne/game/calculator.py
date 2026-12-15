"""Deterministic game calculators ported from the user's Vampire Dominion engine.

Only explicitly observed API values are labelled exact. Historical workbook costs are
kept separate and are always labelled estimates. No cost interpolation is performed.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


EXP_PER_TALENT_POINT = 200

LOVER_ITEMS_POINTS: dict[int, dict[str, float]] = {
    # Intimacy
    4211: {"min": 1, "avg": 1, "max": 1},
    4212: {"min": 2, "avg": 2, "max": 2},
    4213: {"min": 5, "avg": 5, "max": 5},
    4230: {"min": 4, "avg": 10, "max": 50},
    4231: {"min": 1, "avg": 2.5, "max": 4},
    4232: {"min": 5, "avg": 6, "max": 8},
    30005: {"min": 1, "avg": 1, "max": 1},
    30006: {"min": 2, "avg": 2, "max": 2},
    30007: {"min": 5, "avg": 5, "max": 5},
    30008: {"min": 25, "avg": 25, "max": 25},
    # Attraction
    4221: {"min": 1, "avg": 1, "max": 1},
    4222: {"min": 2, "avg": 2, "max": 2},
    4223: {"min": 5, "avg": 5, "max": 5},
    4235: {"min": 4, "avg": 10, "max": 50},
    4236: {"min": 1, "avg": 2.5, "max": 4},
    4237: {"min": 5, "avg": 6, "max": 8},
    30009: {"min": 1, "avg": 1, "max": 1},
    30010: {"min": 2, "avg": 2, "max": 2},
    30011: {"min": 5, "avg": 5, "max": 5},
    30012: {"min": 25, "avg": 25, "max": 25},
}

GUILD_EXP_ITEMS: dict[int, dict[str, Any]] = {
    4002: {"exp": 200, "donation": True},
    4005: {"exp": 1000, "donation": True},
    4821: {"exp": 20, "donation": False},
    4822: {"exp": 40, "donation": False},
    4823: {"exp": 100, "donation": False},
    4824: {"exp": 500, "donation": False},
    30021: {"exp": 20, "donation": False},
    30022: {"exp": 40, "donation": False},
    30023: {"exp": 100, "donation": False},
    30024: {"exp": 500, "donation": False},
}


def calc_bag_points(
    bag_counts: dict[int | str, int],
    item_ids: list[int],
) -> dict[str, Any]:
    """Return minimum/expected/maximum intimacy or attraction points."""
    minimum = expected = maximum = 0.0
    details = []
    for item_id in item_ids:
        count = max(0, int(bag_counts.get(item_id, bag_counts.get(str(item_id), 0)) or 0))
        if not count:
            continue
        meta = LOVER_ITEMS_POINTS.get(int(item_id), {"min": 0, "avg": 0, "max": 0})
        low, avg, high = count * meta["min"], count * meta["avg"], count * meta["max"]
        minimum += low
        expected += avg
        maximum += high
        details.append({
            "item_id": int(item_id),
            "count": count,
            "minimum": low,
            "expected": avg,
            "maximum": high,
        })
    return {
        "minimum": minimum,
        "expected": expected,
        "maximum": maximum,
        "items": details,
    }


def calc_guild_exp(
    bag_counts: dict[int | str, int],
    donation_days: int = 3,
) -> dict[str, Any]:
    """Calculate Guild capital. One donation per event day; large donations first."""
    days_left = max(0, int(donation_days))
    total = 0
    details = []

    for item_id in (4005, 4002):
        count = max(0, int(bag_counts.get(item_id, bag_counts.get(str(item_id), 0)) or 0))
        if not count:
            continue
        counted = min(count, days_left)
        days_left -= counted
        points = counted * GUILD_EXP_ITEMS[item_id]["exp"]
        total += points
        details.append({
            "item_id": item_id,
            "count": count,
            "counted": counted,
            "exp": points,
            "unused": count - counted,
        })

    for item_id, meta in GUILD_EXP_ITEMS.items():
        if meta["donation"]:
            continue
        count = max(0, int(bag_counts.get(item_id, bag_counts.get(str(item_id), 0)) or 0))
        if not count:
            continue
        points = count * int(meta["exp"])
        total += points
        details.append({
            "item_id": item_id,
            "count": count,
            "counted": count,
            "exp": points,
            "unused": 0,
        })

    return {"donation_days": max(0, int(donation_days)), "total_exp": total, "items": details}


def calc_aura_percent(aura: dict[str, Any], level: int) -> float:
    start = float(aura.get("start_percent", 0) or 0)
    if aura.get("aura_type") == "not_updatable":
        return start
    minimum = int(aura.get("min_lvl", 0) or 0)
    maximum = int(aura.get("max_lvl", level) or level)
    clamped = min(max(int(level), minimum), maximum)
    if clamped <= 0:
        return 0.0
    return start + clamped * float(aura.get("upgrade_percent_step", 0) or 0)


def build_presence_curves_map(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {f"{row.get('curve')}:{row.get('lvl')}": row for row in rows}


def calc_presence_percents(
    presence: dict[str, Any],
    level: int,
    curves: dict[str, dict[str, Any]],
) -> dict[str, float]:
    attributes = ("strength", "allure", "intellect", "spirit")
    zero = {attribute: 0.0 for attribute in attributes}
    minimum = int(presence.get("min_lvl", 0) or 0)
    maximum = int(presence.get("max_lvl", level) or level)
    clamped = min(max(int(level), minimum), maximum)

    if presence.get("presence_type") == "updatable":
        curve = presence.get("level_curve")
        row = curves.get(f"{curve}:{clamped}") if curve is not None else None
        if not row:
            return zero
        return {
            attribute: float(row.get(f"{attribute}_percent", 0) or 0)
            for attribute in attributes
        }

    if clamped <= 0:
        return zero
    value = float(presence.get("start_percent", 0) or 0) + clamped * float(
        (presence.get("upgrade_percent_step") or [0])[0] or 0
    )
    main_attribute = presence.get("main_attribute")
    return {
        attribute: value if main_attribute is None or main_attribute == attribute else 0.0
        for attribute in attributes
    }


def calc_achievable_exp_talent_points(
    warden: dict[str, Any],
    max_talent_level: int,
    exp: int,
) -> int:
    """Bounded subset-sum: highest spendable star-points for the given EXP/cap."""
    max_talent_level = max(1, int(max_talent_level))
    max_points = max(0, int(exp)) // EXP_PER_TALENT_POINT
    slots: dict[int, int] = {}
    for talent in warden.get("talents") or []:
        stars = max(0, int(talent.get("stars", 0) or 0))
        if stars and max_talent_level > 1:
            slots[stars] = slots.get(stars, 0) + max_talent_level - 1
    max_possible = sum(stars * count for stars, count in slots.items())
    cap = min(max_points, max_possible)
    if cap <= 0:
        return 0

    reachable = 1
    mask = (1 << (cap + 1)) - 1
    for stars, count in slots.items():
        # Binary decomposition preserves bounded item counts while reducing iterations.
        remaining = count
        chunk = 1
        while remaining:
            take = min(chunk, remaining)
            reachable |= reachable << (stars * take)
            reachable &= mask
            remaining -= take
            chunk *= 2
    return reachable.bit_length() - 1


class GameCalculator:
    def __init__(self, data_dir: Path, knowledge: Any):
        self.data_dir = data_dir
        self.knowledge = knowledge
        try:
            self.blood_costs = json.loads((data_dir / "blood_costs.json").read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            self.blood_costs = {}

    def blood_cost(self, level: int) -> dict[str, Any] | None:
        key = str(int(level))
        exact = self.blood_costs.get("exact_api_observations", {})
        historical = self.blood_costs.get("historical_workbook_estimates", {})
        if key in exact:
            return {
                "level": int(level),
                "cost": int(exact[key]),
                "confidence": "exact_api_observation",
                "note": "Прямое значение next_cost из успешного HAR-ответа.",
            }
        if key in historical:
            return {
                "level": int(level),
                "cost": int(historical[key]),
                "confidence": "historical_workbook_estimate",
                "note": "Историческая оценка из книги от 09.08.2026; не точная текущая цена сервера.",
            }
        return None

    def context_for_question(self, text: str) -> str:
        """Attach only a directly requested, known blood cost to a natural-language turn."""
        lowered = (text or "").casefold()
        if not re.search(r"(кров|blood)", lowered):
            return ""
        if not re.search(r"(стоим|цен|сколько|уров|прокач|переход|cost)", lowered):
            return ""

        match = re.search(
            r"(?:уров(?:ень|ня|не|ню)?|level|lvl)\s*(?:№|#|:|=)?\s*(\d{1,3})",
            lowered,
        )
        if not match:
            match = re.search(r"(\d{1,3})\s*(?:уров|level|lvl)", lowered)
        if not match:
            return ""
        level = int(match.group(1))
        result = self.blood_cost(level)
        if not result:
            return (
                "КАЛЬКУЛЯТОР: для перехода "
                f"{level} → {level + 1} сохранённой цены нет. "
                "Не интерполировать и не выдумывать стоимость."
            )
        label = "точное наблюдение API" if result["confidence"] == "exact_api_observation" else "историческая оценка"
        return (
            "КАЛЬКУЛЯТОР КРОВИ: переход "
            f"{level} → {level + 1}: {int(result['cost'])} единиц; "
            f"достоверность: {label}. {result['note']} "
            "Не распространяй это значение на другие уровни."
        )

    def execute(self, args: list[str]) -> str:
        """Supported: guild, intimacy, attraction, blood, talent."""
        if not args:
            return (
                "Использование:\\n"
                "/calc guild days=3 4005=1 4002=2 4821=5\\n"
                "/calc intimacy 4211=5 4230=2\\n"
                "/calc attraction 4221=5 4235=1\\n"
                "/calc blood level=350\\n"
                "/calc talent warden=10010 cap=40 exp=20000"
            )
        mode = args[0].casefold()
        values: dict[str, int] = {}
        for token in args[1:]:
            if "=" not in token:
                continue
            key, raw = token.split("=", 1)
            try:
                values[key.casefold()] = int(raw.replace(",", "").replace(" ", ""))
            except ValueError:
                continue

        def fmt(value: float | int) -> str:
            return f"{value:,.2f}".replace(",", " ") if isinstance(value, float) and not value.is_integer() else f"{int(value):,}".replace(",", " ")

        if mode == "guild":
            days = max(0, min(30, values.get("days", 3)))
            bag = {key: value for key, value in values.items() if key.isdigit()}
            result = calc_guild_exp(bag, donation_days=days)
            lines = [
                "🏰 <b>Опыт Гильдии</b>",
                f"Расчётное вложение: <b>{fmt(result['total_exp'])}</b> опыта",
                f"Учтено дней для ежедневных вкладов: {days}",
            ]
            for item in result["items"]:
                lines.append(
                    f"• ID {item['item_id']}: использовано {item['counted']} из {item['count']}, "
                    f"+{fmt(item['exp'])}"
                )
            return "\\n".join(lines)

        if mode in {"intimacy", "attraction"}:
            allowed = (
                [4211, 4212, 4213, 4230, 4231, 4232, 30005, 30006, 30007, 30008]
                if mode == "intimacy"
                else [4221, 4222, 4223, 4235, 4236, 4237, 30009, 30010, 30011, 30012]
            )
            bag = {key: value for key, value in values.items() if key.isdigit()}
            result = calc_bag_points(bag, allowed)
            title = "Близость" if mode == "intimacy" else "Влечение"
            return (
                f"💞 <b>{title}</b>\\n"
                f"Минимум: <b>{fmt(result['minimum'])}</b>\\n"
                f"Ожидание: <b>{fmt(result['expected'])}</b>\\n"
                f"Максимум: <b>{fmt(result['maximum'])}</b>\\n"
                "<i>Диапазон учитывает случайные предметы по их минимуму, ожиданию и максимуму.</i>"
            )

        if mode == "blood":
            level = values.get("level")
            if level is None or level < 1:
                return "Укажи целевой переход, например <code>/calc blood level=350</code>."
            result = self.blood_cost(level)
            if not result:
                return (
                    f"Для перехода {level} → {level + 1} нет сохранённой цены. "
                    "Я не буду придумывать и интерполировать число."
                )
            if result["confidence"] == "exact_api_observation":
                label = "✅ Наблюдение API"
            else:
                label = "⚠️ Историческая оценка"
            return (
                f"🩸 <b>Кровь · {level} → {level + 1}</b>\\n"
                f"{label}: <b>{fmt(result['cost'])}</b>\\n"
                f"<i>{result['note']}</i>"
            )

        if mode == "talent":
            warden_id = values.get("warden")
            cap = values.get("cap", 40)
            exp = values.get("exp", 0)
            warden = next(
                (row for row in self.knowledge._data["wardens"] if int(row.get("id", 0)) == warden_id),
                None,
            )
            if not warden:
                return "Не нашёл Смотрителя. Укажи его ID: <code>/calc talent warden=10010 cap=40 exp=20000</code>."
            points = calc_achievable_exp_talent_points(warden, cap, exp)
            return (
                f"📚 <b>{self.knowledge._display_name('wardens', warden)}</b>\\n"
                f"Доступный опыт: {fmt(exp)} EXP\\n"
                f"Потолок таланта: {cap}\\n"
                f"Достижимо: <b>{points}</b> очков талантов\\n"
                f"Стоимость этих очков: {fmt(points * EXP_PER_TALENT_POINT)} EXP"
            )

        return "Неизвестный тип расчёта. Доступны: guild, intimacy, attraction, blood, talent."
