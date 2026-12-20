"""Deterministic game calculators ported from the user's Vampire Dominion engine.

Only explicitly observed API values are labelled exact. Historical workbook costs are
kept separate and are always labelled estimates. No cost interpolation is performed.
"""
from __future__ import annotations

import html
import json
import math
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


def calc_warden_power_estimate(
    warden_level: int,
    total_strength_talents: float,
    strength_book_bonus: float,
) -> dict[str, float | int | str]:
    """Estimate individual Warden Power with the community guide equation.

    Model: level * 20 * Total Strength Talents + 100 * sqrt(Strength Book Bonus).
    Source: World of Geek Stuff Resources Guide (updated 2025-04-09), credited to
    EUs56 Khena / a Discord contributor. Inputs are intentionally explicit:
    talent multipliers are not the same as the Warden's total Strength attribute.
    """
    try:
        numeric_level = float(warden_level)
    except (TypeError, ValueError):
        raise ValueError("Уровень Смотрителя должен быть целым числом.") from None
    if not math.isfinite(numeric_level) or not numeric_level.is_integer():
        raise ValueError("Уровень Смотрителя должен быть целым числом, без дробной части.")
    level = int(numeric_level)
    talent_multipliers = float(total_strength_talents)
    book_bonus = float(strength_book_bonus)
    if level < 1:
        raise ValueError("Уровень Смотрителя должен быть не меньше 1.")
    if not math.isfinite(talent_multipliers) or talent_multipliers < 0:
        raise ValueError("Сумма множителей талантов Силы не может быть отрицательной.")
    if not math.isfinite(book_bonus) or book_bonus < 0:
        raise ValueError("Бонус книг Силы не может быть отрицательным.")

    talent_component = level * 20 * talent_multipliers
    book_component = 100 * math.sqrt(book_bonus)
    total = talent_component + book_component
    return {
        "warden_level": level,
        "total_strength_talents": talent_multipliers,
        "strength_book_bonus": book_bonus,
        "talent_component": talent_component,
        "book_component": book_component,
        "estimated_power": total,
        "rounded_power": round(total),
        "model": "community_guide_estimate",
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


def _finite_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _whole_level(value: Any) -> int | None:
    number = _finite_number(value)
    if number is None or not number.is_integer():
        return None
    return int(number)


def calc_aura_percent(aura: dict[str, Any], level: int) -> float | None:
    """Return a known aura percentage, or None when required source data is absent."""
    numeric_level = _whole_level(level)
    if numeric_level is None:
        return None
    start = _finite_number(aura.get("start_percent"))
    if start is None:
        return None
    if aura.get("aura_type") == "not_updatable":
        return start

    step = _finite_number(aura.get("upgrade_percent_step"))
    minimum = _whole_level(aura.get("min_lvl", 0))
    maximum = _whole_level(aura.get("max_lvl", numeric_level))
    if step is None or minimum is None or maximum is None:
        return None
    clamped = min(max(numeric_level, minimum), maximum)
    if clamped <= 0:
        return 0.0
    return start + clamped * step


def build_presence_curves_map(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {f"{row.get('curve')}:{row.get('lvl')}": row for row in rows}


def calc_presence_percents(
    presence: dict[str, Any],
    level: int,
    curves: dict[str, dict[str, Any]],
) -> dict[str, float] | None:
    """Return percentages only when the selected level has complete source data."""
    attributes = ("strength", "allure", "intellect", "spirit")
    numeric_level = _whole_level(level)
    if numeric_level is None:
        return None

    minimum = _whole_level(presence.get("min_lvl", 0))
    maximum = _whole_level(presence.get("max_lvl", numeric_level))
    if minimum is None or maximum is None:
        return None
    clamped = min(max(numeric_level, minimum), maximum)

    if presence.get("presence_type") == "updatable":
        curve = presence.get("level_curve")
        row = curves.get(f"{curve}:{clamped}") if curve is not None else None
        if not row:
            return None
        percentages = {
            attribute: _finite_number(row.get(f"{attribute}_percent"))
            for attribute in attributes
        }
        if any(value is None for value in percentages.values()):
            return None
        return {attribute: float(value) for attribute, value in percentages.items()}

    start = _finite_number(presence.get("start_percent"))
    steps = presence.get("upgrade_percent_step")
    if not isinstance(steps, (list, tuple)) or not steps:
        return None
    step = _finite_number(steps[0])
    if start is None or step is None:
        return None
    if clamped <= 0:
        return {attribute: 0.0 for attribute in attributes}
    value = start + clamped * step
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

    def blood_cost_range(self, start_level: int, target_level: int) -> dict[str, Any] | None:
        """Sum every transition from start_level up to target_level (target excluded)."""
        start_level = int(start_level)
        target_level = int(target_level)
        if start_level < 1 or target_level <= start_level or target_level - start_level > 100:
            return None

        steps = []
        missing_levels = []
        for level in range(start_level, target_level):
            result = self.blood_cost(level)
            if result is None:
                missing_levels.append(level)
            else:
                steps.append(result)

        subtotal = sum(int(step["cost"]) for step in steps)
        return {
            "from_level": start_level,
            "to_level": target_level,
            "steps": steps,
            "missing_levels": missing_levels,
            "known_subtotal": subtotal,
            "total_cost": subtotal if not missing_levels else None,
            "complete": not missing_levels,
            "confidence_counts": {
                "exact_api_observation": sum(
                    step["confidence"] == "exact_api_observation" for step in steps
                ),
                "historical_workbook_estimate": sum(
                    step["confidence"] == "historical_workbook_estimate" for step in steps
                ),
            },
        }

    def context_for_question(self, text: str) -> str:
        """Attach deterministic Blood calculations or an explicit community Power estimate."""
        lowered = (text or "").casefold()
        if re.search(r"(боев\w*\s*мощ\w*|warden\s*power|\bpower\b)", lowered):
            params = {}
            for key, pattern in {
                "level": r"(?:level|уровень)\s*(?:=|:)?\s*(\d+)",
                "strength_talents": r"(?:strength_talents|strength_stars|множители_талантов_силы|таланты_силы|сумма\s+множителей\s+талантов\s+силы|множители\s+талантов\s+силы|таланты\s+силы)\s*(?:=|:)?\s*(\d+(?:[.,]\d+)?)",
                "strength_book_bonus": r"(?:strength_book_bonus|book_bonus|бонус_книг_силы|бонус\s+книг\s+силы)\s*(?:=|:)?\s*(\d+(?:[.,]\d+)?)",
            }.items():
                match = re.search(pattern, lowered)
                if match:
                    params[key] = match.group(1).replace(",", ".")
            if len(params) == 3:
                return self.execute(["power", *(f"{key}={value}" for key, value in params.items())])
        if not re.search(r"(кров|blood)", lowered):
            return ""
        if not re.search(r"(стоим|цен|сколько|уров|прокач|переход|до\s+\d|cost)", lowered):
            return ""

        range_match = re.search(
            r"(?:с|от)\s*(?:уров(?:ня|ень)\s*)?(\d{1,3})\s*"
            r"(?:до|по|[-–—→])\s*(?:уров(?:ня|ень)\s*)?(\d{1,3})",
            lowered,
        )
        if not range_match:
            range_match = re.search(r"(\d{1,3})\s*(?:до|по|[-–—→])\s*(\d{1,3})", lowered)

        if range_match:
            start_level, target_level = map(int, range_match.groups())
            result = self.blood_cost_range(start_level, target_level)
            if result is None:
                return (
                    f"КАЛЬКУЛЯТОР КРОВИ: диапазон {start_level} → {target_level} "
                    "некорректен или слишком велик для одного расчёта."
                )

            breakdown = []
            for step in result["steps"]:
                marker = "=" if step["confidence"] == "exact_api_observation" else "≈"
                cost = f"{int(step['cost']):,}".replace(",", " ")
                breakdown.append(f"{step['level']}→{step['level'] + 1}: {marker}{cost}")
            counts = result["confidence_counts"]
            provenance = (
                f"{counts['exact_api_observation']} точных наблюдений API, "
                f"{counts['historical_workbook_estimate']} исторических оценок"
            )
            if result["complete"]:
                total = f"{int(result['total_cost']):,}".replace(",", " ")
                return (
                    "ГОТОВЫЙ РАСЧЁТ КАЛЬКУЛЯТОРА КРОВИ: "
                    f"{start_level} → {target_level}; "
                    f"{target_level - start_level} переходов; ИТОГО {total}. "
                    f"Покрытие: {provenance}. "
                    "Разбивка: " + "; ".join(breakdown) + ". "
                    "Используй этот рассчитанный итог в ответе. Не утверждай, что данных "
                    "не хватает, и не проси игрока складывать значения вручную."
                )

            missing = ", ".join(
                f"{level}→{level + 1}" for level in result["missing_levels"]
            )
            subtotal = f"{int(result['known_subtotal']):,}".replace(",", " ")
            return (
                f"НЕПОЛНЫЙ РАСЧЁТ КАЛЬКУЛЯТОРА КРОВИ: {start_level} → {target_level}. "
                f"Из {target_level - start_level} переходов найдены {len(result['steps'])}. "
                f"Сумма известных строк: {subtotal}; "
                f"нет данных только по переходам: {missing}. "
                f"Покрытие найденных строк: {provenance}. "
                "Найденные переходы: " + "; ".join(breakdown) + ". "
                "Не называй промежуточную сумму полной стоимостью и не интерполируй пропуски."
            )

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
            f"достоверность: {label}. {result['note']}"
        )

    def execute(self, args: list[str]) -> str:
        """Supported: guild, intimacy, attraction, blood, talent, power."""
        if not args:
            return (
                "Использование:\n"
                "/calc guild days=3 4005=1 4002=2 4821=5\n"
                "/calc intimacy 4211=5 4230=2\n"
                "/calc attraction 4221=5 4235=1\n"
                "/calc blood level=350\n"
                "/calc blood from=143 to=150\n"
                "/calc talent warden=10010 cap=40 exp=20000\n"
                "/calc мощь уровень=450 множители_талантов_силы=35 бонус_книг_силы=900 (power)"
            )
        mode = args[0].casefold()
        if mode in {"мощь", "боевая_мощь", "power"}:
            mode = "power"
        values: dict[str, int | float] = {}
        invalid_fractional_keys: list[str] = []
        for token in args[1:]:
            if "=" not in token:
                continue
            key, raw = token.split("=", 1)
            normalized = raw.strip().replace(" ", "")
            if "," in normalized and "." not in normalized:
                whole, separator, fraction = normalized.partition(",")
                normalized = (
                    whole + "." + fraction
                    if separator and 1 <= len(fraction) <= 2
                    else whole + fraction
                )
            else:
                normalized = normalized.replace(",", "")
            try:
                number = float(normalized)
            except ValueError:
                continue
            if not math.isfinite(number):
                return "Не могу рассчитать: все входные значения должны быть конечными числами."
            parsed_value: int | float = int(number) if number.is_integer() else number
            key = key.casefold()
            if mode != "power" and isinstance(parsed_value, float):
                invalid_fractional_keys.append(key)
            values[key] = parsed_value

        if invalid_fractional_keys:
            return (
                "Не могу рассчитать: количество предметов, дней и уровней должно быть целым числом. "
                "Дробные значения разрешены только для множителей талантов и бонусов в расчёте мощи."
            )

        def fmt(value: float | int) -> str:
            return f"{value:,.2f}".replace(",", " ") if isinstance(value, float) and not value.is_integer() else f"{int(value):,}".replace(",", " ")

        if mode == "power":
            level = values.get("level", values.get("уровень"))
            strength_talents = values.get(
                "strength_talents",
                values.get(
                    "strength_stars",
                    values.get(
                        "множители_талантов_силы",
                        values.get("таланты_силы", values.get("talents")),
                    ),
                ),
            )
            book_bonus = values.get(
                "strength_book_bonus",
                values.get(
                    "book_bonus",
                    values.get("бонус_книг_силы", values.get("books")),
                ),
            )
            if level is None or strength_talents is None or book_bonus is None:
                return (
                    "Укажи три входных значения: уровень Смотрителя, сумму множителей "
                    "талантов Силы и бонус книг Силы.\n"
                    "<code>/calc мощь уровень=450 множители_талантов_силы=35 бонус_книг_силы=900</code>"
                )
            try:
                result = calc_warden_power_estimate(level, strength_talents, book_bonus)
            except (TypeError, ValueError) as exc:
                return f"Не могу рассчитать: {html.escape(str(exc))}"
            return (
                "⚔️ <b>Оценка Боевой мощи Смотрителя</b>\n"
                f"Уровень: <b>{fmt(result['warden_level'])}</b>\n"
                f"Множители талантов Силы: <b>{fmt(result['total_strength_talents'])}</b>\n"
                f"Бонус книг Силы: <b>{fmt(result['strength_book_bonus'])}</b>\n"
                f"Вклад уровня и талантов: <b>{fmt(result['talent_component'])}</b>\n"
                f"Вклад книг: <b>{fmt(result['book_component'])}</b>\n"
                f"<b>Итоговая оценка: {fmt(result['rounded_power'])}</b>\n"
                "<i>Расчёт по рабочей модели сообщества. Множители талантов Силы "
                "и бонус книг Силы — разные входные значения; не подменяй их общим "
                "атрибутом Сила.</i>"
            )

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
            start_level = values.get("from", values.get("start"))
            target_level = values.get("to", values.get("end"))
            if start_level is not None or target_level is not None:
                if start_level is None or target_level is None:
                    return (
                        "Укажи оба уровня: "
                        "<code>/calc blood from=143 to=150</code>."
                    )
                result = self.blood_cost_range(start_level, target_level)
                if result is None:
                    return "Диапазон должен идти вверх и содержать не более 100 переходов."
                lines = [
                    f"🩸 <b>Кровь · {start_level} → {target_level}</b>",
                    f"Переходов: {target_level - start_level}",
                ]
                for step in result["steps"]:
                    label = "✅" if step["confidence"] == "exact_api_observation" else "≈"
                    lines.append(
                        f"• {step['level']} → {step['level'] + 1}: "
                        f"{label} <b>{fmt(step['cost'])}</b>"
                    )
                if result["complete"]:
                    lines.append(f"\n<b>Итого: {fmt(result['total_cost'])}</b>")
                else:
                    missing = ", ".join(
                        f"{level}→{level + 1}" for level in result["missing_levels"]
                    )
                    lines.append(
                        f"\nНеполная сумма известных строк: <b>{fmt(result['known_subtotal'])}</b>"
                    )
                    lines.append(f"Нет данных: {html.escape(missing)}")
                counts = result["confidence_counts"]
                lines.append(
                    "<i>Источники: "
                    f"{counts['exact_api_observation']} наблюдений API, "
                    f"{counts['historical_workbook_estimate']} исторических оценок.</i>"
                )
                return "\n".join(lines)

            level = values.get("level")
            if level is None or level < 1:
                return (
                    "Укажи один уровень или диапазон, например "
                    "<code>/calc blood level=350</code> или "
                    "<code>/calc blood from=143 to=150</code>."
                )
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
                f"🩸 <b>Кровь · {level} → {level + 1}</b>\n"
                f"{label}: <b>{fmt(result['cost'])}</b>\n"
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

        return "Неизвестный тип расчёта. Доступны: guild, intimacy, attraction, blood, talent, power."
