"""Offline quality checks for sampled NOCTURNE player answers.

This is a deterministic first-pass linter, not an LLM judge. It catches known
regressions in mode-specific mechanics, practical next steps, unsupported numbers
and bloated/boilerplate answers. A human still reviews meaning and usefulness.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence


_NUMBER_RE = re.compile(r"(?<![\w])\d+(?:[.,]\d+)*(?:\s\d{3})*(?:%|％)?")
_BOILERPLATE_OPENINGS = (
    "давай разберем",
    "давай разберём",
    "разберем ваш вопрос",
    "разберём ваш вопрос",
    "как искусственный интеллект",
    "согласно предоставленным материалам",
    "я проанализировал ваш вопрос",
    "начну с того, что",
)


def _normalize(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").casefold().replace("ё", "е")).strip()


def _contains_any(text: str, phrases: Sequence[str]) -> bool:
    return any(_normalize(phrase) in text for phrase in phrases if str(phrase).strip())


def extract_numeric_tokens(answer: str) -> list[str]:
    """Return unique literal numeric tokens, preserving decimal/version notation."""
    return list(dict.fromkeys(match.group(0) for match in _NUMBER_RE.finditer(answer or "")))


def score_answer(case: Mapping[str, Any], answer: str) -> dict[str, Any]:
    """Score one sampled answer against a transparent, case-specific rubric."""
    text = _normalize(answer)
    if not text:
        return {
            "case_id": str(case.get("id") or ""),
            "passed": False,
            "score": 0,
            "dimensions": {
                "mechanics": {"score": 0, "issues": ["Пустой ответ."]},
                "actionability": {"score": 0, "issues": ["Нет практического шага."]},
                "numeric_integrity": {"score": 0, "issues": ["Невозможно проверить числа."]},
                "style": {"score": 0, "issues": ["Пустой ответ."]},
            },
            "numeric_tokens": [],
        }

    mechanics_issues: list[str] = []
    required_any = case.get("required_any") or []
    for group in required_any:
        phrases = group if isinstance(group, list) else [group]
        if not _contains_any(text, phrases):
            mechanics_issues.append("Не раскрыт обязательный смысл: " + " / ".join(map(str, phrases)))

    required_all = case.get("required_all") or []
    for phrase in required_all:
        if _normalize(phrase) not in text:
            mechanics_issues.append(f"Нет обязательного элемента: {phrase}")

    must_mention_any = case.get("must_mention_any") or []
    for group in must_mention_any:
        phrases = group if isinstance(group, list) else [group]
        if not _contains_any(text, phrases):
            mechanics_issues.append("Не обозначено важное условие: " + " / ".join(map(str, phrases)))

    forbidden_hits = [
        str(phrase) for phrase in (case.get("forbidden_any") or [])
        if _normalize(phrase) and _normalize(phrase) in text
    ]
    mechanics_issues.extend(f"Запрещённое утверждение: {phrase}" for phrase in forbidden_hits)

    mechanic_checks = (
        len(required_any) + len(required_all) + len(must_mention_any)
        + len(case.get("forbidden_any") or [])
    )
    mechanic_failures = len(mechanics_issues)
    mechanics_score = round(100 * max(0, mechanic_checks - mechanic_failures) / mechanic_checks) if mechanic_checks else 100

    action_groups = case.get("action_any") or []
    action_issues: list[str] = []
    for group in action_groups:
        phrases = group if isinstance(group, list) else [group]
        if not _contains_any(text, phrases):
            action_issues.append("Нет практического шага: " + " / ".join(map(str, phrases)))
    action_score = round(100 * (len(action_groups) - len(action_issues)) / len(action_groups)) if action_groups else 100

    numeric_tokens = extract_numeric_tokens(answer)
    allowed_numbers = {_normalize(token) for token in (case.get("allowed_numbers") or [])}
    unsupported_numbers = [token for token in numeric_tokens if _normalize(token) not in allowed_numbers]
    numeric_issues = (
        [f"Число не разрешено материалами кейса: {token}" for token in unsupported_numbers]
    )
    numeric_score = 0 if numeric_issues else 100

    style_issues: list[str] = []
    opening = text[:120]
    if any(opening.startswith(prefix) for prefix in _BOILERPLATE_OPENINGS):
        style_issues.append("Шаблонное вступление вместо прямого ответа.")
    max_chars = int(case.get("max_chars") or 1600)
    if len(answer.strip()) > max_chars:
        style_issues.append(f"Ответ длиннее целевого лимита: {len(answer.strip())} > {max_chars} символов.")
    # Each style issue reduces the score, but style alone does not hide a factual failure.
    style_score = max(0, 100 - 50 * len(style_issues))

    score = round(
        mechanics_score * 0.35
        + action_score * 0.25
        + numeric_score * 0.25
        + style_score * 0.15
    )
    passed = (
        not mechanics_issues
        and not action_issues
        and not numeric_issues
        and score >= 85
    )
    return {
        "case_id": str(case.get("id") or ""),
        "title": str(case.get("title") or ""),
        "domain": str(case.get("domain") or ""),
        "passed": passed,
        "score": score,
        "dimensions": {
            "mechanics": {"score": mechanics_score, "issues": mechanics_issues},
            "actionability": {"score": action_score, "issues": action_issues},
            "numeric_integrity": {"score": numeric_score, "issues": numeric_issues},
            "style": {"score": style_score, "issues": style_issues},
        },
        "numeric_tokens": numeric_tokens,
    }


def load_cases(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("Evaluation cases must be a JSON array.")
    cases: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in payload:
        if not isinstance(item, dict) or not str(item.get("id") or "").strip():
            raise ValueError("Every evaluation case must be an object with a non-empty id.")
        case_id = str(item["id"]).strip()
        if case_id in seen:
            raise ValueError(f"Duplicate evaluation case id: {case_id}")
        seen.add(case_id)
        cases.append(item)
    return cases


def load_answers(path: Path) -> dict[str, str]:
    answers: dict[str, str] = {}
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw_line.strip():
            continue
        try:
            item = json.loads(raw_line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSONL at line {line_number}: {exc}") from exc
        if not isinstance(item, dict):
            raise ValueError(f"Answer row {line_number} must be a JSON object.")
        case_id = str(item.get("case_id") or "").strip()
        answer = item.get("answer")
        if not case_id or not isinstance(answer, str):
            raise ValueError(f"Answer row {line_number} requires string case_id and answer.")
        if case_id in answers:
            raise ValueError(f"Duplicate answer for case_id: {case_id}")
        answers[case_id] = answer
    return answers


def evaluate_batch(
    cases: Sequence[Mapping[str, Any]], answers: Mapping[str, str]
) -> dict[str, Any]:
    case_ids = {str(case.get("id") or "") for case in cases}
    unknown = sorted(set(answers) - case_ids)
    missing = sorted(case_ids - set(answers))
    results = [
        score_answer(case, answers[str(case["id"])])
        for case in cases
        if str(case.get("id") or "") in answers
    ]
    passed = sum(1 for result in results if result["passed"])
    average = round(sum(result["score"] for result in results) / len(results), 1) if results else 0.0
    return {
        "total_cases": len(cases),
        "answered_cases": len(results),
        "passed_cases": passed,
        "failed_cases": len(results) - passed,
        "missing_case_ids": missing,
        "unknown_case_ids": unknown,
        "average_score": average,
        "passed": not missing and not unknown and len(results) == len(cases) and passed == len(cases),
        "results": results,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Lint a JSONL sample of real NOCTURNE answers against a transparent quality rubric."
    )
    parser.add_argument("--answers", required=True, type=Path, help="JSONL: one {case_id, answer} object per line.")
    parser.add_argument(
        "--cases",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "nocturne_answer_quality_cases.json",
        help="Case rubric JSON array (defaults to the repository fixture).",
    )
    parser.add_argument("--json-output", type=Path, help="Optional path for the full machine-readable report.")
    args = parser.parse_args(argv)

    try:
        cases = load_cases(args.cases)
        answers = load_answers(args.answers)
        report = evaluate_batch(cases, answers)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"Evaluation input error: {exc}", file=sys.stderr)
        return 2

    for result in report["results"]:
        status = "PASS" if result["passed"] else "FAIL"
        print(f"{status:4} {result['score']:3}/100  {result['case_id']}  {result.get('title', '')}")
        for dimension, detail in result["dimensions"].items():
            for issue in detail["issues"]:
                print(f"     - {dimension}: {issue}")
    print(
        f"\nИТОГ: {report['passed_cases']}/{report['answered_cases']} пройдено; "
        f"средний балл {report['average_score']}/100."
    )
    if report["missing_case_ids"]:
        print("Нет ответов для кейсов: " + ", ".join(report["missing_case_ids"]))
    if report["unknown_case_ids"]:
        print("Неизвестные case_id: " + ", ".join(report["unknown_case_ids"]))

    if args.json_output:
        args.json_output.parent.mkdir(parents=True, exist_ok=True)
        args.json_output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
