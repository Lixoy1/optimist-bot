"""Public, safe name-based Easter egg triggers for Optimist."""
from __future__ import annotations

import re

# Russian case forms plus common Latin spelling. Keep this explicit to avoid
# accidentally triggering on unrelated words that merely share a prefix.
_POLINA_PATTERN = re.compile(
    r"(?<![\w])(?:полина|полины|полине|полину|полиной|полинeю|"
    r"полинка|полинки|полинке|полинку|полинкой|полинкою|polina)(?![\w])",
    flags=re.IGNORECASE,
)

POLINA_EASTER_EGG_CONTEXT = """
ПУБЛИЧНАЯ ПАСХАЛКА НА ИМЯ «ПОЛИНА»:
Если имя Полина или его обычная русская форма явно встречается в текущем сообщении,
можно вставить один короткий узнаваемый wink/callback в характере Optimist.
Срабатывание одинаково для владельца и остальных пользователей, в личных и групповых
чатах. Это только игровая пасхалка: не угадывай, кто такая Полина, не связывай её
с владельцем, не раскрывай чужих историй, не приписывай ей отношения или чувства и
не направляй на реального человека романтическое давление. Не превращай каждый
ответ в историю о Полине; достаточно лёгкого намёка, когда это уместно.
В серьёзном контексте, разговоре о здоровье, горе, угрозах или кризисе пасхалку
не активируй. Не повторяй одинаковую формулировку при каждом упоминании.
""".strip()


def mentions_polina(text: str | None) -> bool:
    """Return True for explicit mentions of Polina's name, not private identity."""
    return bool(_POLINA_PATTERN.search((text or "").casefold()))
