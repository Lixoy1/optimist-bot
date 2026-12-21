"""Safe Telegram HTML message splitting without cutting visible text or markup."""
from __future__ import annotations

import re

TELEGRAM_SAFE_MESSAGE_LIMIT = 3900

_TOKEN_RE = re.compile(
    r"<!--.*?-->|</?[^<>]+>|&(?:#[0-9]+|#x[0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]+);|[^<&]+|[<&]",
    re.DOTALL,
)
_TAG_RE = re.compile(
    r"^<(/?)([A-Za-z][A-Za-z0-9:-]*)(?:\s+[^<>]*?)?\s*(/?)>$",
    re.DOTALL,
)


def _tag_details(token: str) -> tuple[str, str, bool] | None:
    match = _TAG_RE.match(token)
    if not match:
        return None
    closing, name, self_closing = match.groups()
    return ("close" if closing else "open", name.casefold(), bool(self_closing))


def _closing_markup(stack: list[tuple[str, str]]) -> str:
    return "".join(f"</{name}>" for name, _ in reversed(stack))


def _reopening_markup(stack: list[tuple[str, str]]) -> str:
    return "".join(opening for _, opening in stack)


def _text_cut(text: str, capacity: int) -> int:
    """Choose a natural split point, including its delimiter to preserve whitespace."""
    if len(text) <= capacity:
        return len(text)
    if capacity <= 0:
        return 0

    floor = max(1, capacity // 2)
    candidates = [
        text.rfind("\n", 0, capacity + 1),
        text.rfind(" ", 0, capacity + 1),
        text.rfind("\t", 0, capacity + 1),
    ]
    cut = max(candidates)
    if cut >= floor:
        return min(capacity, cut + 1)

    # If there is no useful whitespace, prefer ending after sentence punctuation.
    punctuation = max(
        text.rfind(". ", 0, capacity),
        text.rfind("! ", 0, capacity),
        text.rfind("? ", 0, capacity),
        text.rfind("; ", 0, capacity),
    )
    if punctuation >= floor:
        return punctuation + 1
    return capacity


def split_telegram_html(
    text: str,
    *,
    max_chars: int = TELEGRAM_SAFE_MESSAGE_LIMIT,
) -> list[str]:
    """Split an HTML-formatted Telegram message into balanced, size-safe chunks.

    Formatting tags are closed at the end of each chunk and reopened at the
    beginning of the next. HTML entities and tags remain indivisible. Visible
    text and whitespace are preserved exactly when chunks are concatenated.
    """
    value = str(text or "")
    if not value:
        return [""]
    if max_chars < 64:
        raise ValueError("max_chars must be at least 64")

    stack: list[tuple[str, str]] = []
    chunks: list[str] = []
    current = ""
    has_payload = False

    def flush() -> None:
        nonlocal current, has_payload
        if has_payload:
            chunk = current + _closing_markup(stack)
            if len(chunk) > max_chars:
                raise ValueError("Internal Telegram chunk exceeded its size limit")
            chunks.append(chunk)
        current = _reopening_markup(stack)
        has_payload = False

    for token in _TOKEN_RE.findall(value):
        details = _tag_details(token)

        if details:
            kind, name, self_closing = details
            if kind == "open":
                new_stack = stack if self_closing else [*stack, (name, token)]
                needed = len(current) + len(token) + len(_closing_markup(new_stack))
                if needed > max_chars and has_payload:
                    flush()
                    needed = len(current) + len(token) + len(_closing_markup(new_stack))
                if needed > max_chars:
                    # This can only happen with an extreme nesting/attribute payload.
                    raise ValueError("A Telegram HTML tag cannot fit inside the message limit")
                current += token
                if not self_closing:
                    stack.append((name, token))
                continue

            # Closing tags normally match the top of the stack. Be tolerant of
            # malformed imported markup without allowing an unbalanced chunk.
            matching = next(
                (index for index in range(len(stack) - 1, -1, -1) if stack[index][0] == name),
                None,
            )
            if matching is None:
                # Preserve a stray closing tag as literal text rather than
                # introducing invalid Telegram HTML.
                token = token.replace("<", "&lt;").replace(">", "&gt;")
                details = None
            else:
                new_stack = stack[:matching]
                needed = len(current) + len(token) + len(_closing_markup(new_stack))
                if needed > max_chars and has_payload:
                    flush()
                    needed = len(current) + len(token) + len(_closing_markup(new_stack))
                if needed > max_chars:
                    raise ValueError("A Telegram closing tag cannot fit inside the message limit")
                current += token
                stack = new_stack
                continue

        # Text and entities may be split only between complete tokens. Long
        # text runs are broken at whitespace/sentence boundaries where possible.
        remaining = token
        while remaining:
            capacity = max_chars - len(current) - len(_closing_markup(stack))
            if capacity <= 0:
                if has_payload:
                    flush()
                    continue
                raise ValueError("HTML nesting leaves no room for Telegram message text")

            if len(remaining) <= capacity:
                current += remaining
                has_payload = True
                break

            cut = _text_cut(remaining, capacity)
            if cut <= 0:
                if has_payload:
                    flush()
                    continue
                cut = capacity
            current += remaining[:cut]
            has_payload = True
            remaining = remaining[cut:]
            flush()

    if has_payload:
        final_chunk = current + _closing_markup(stack)
        if len(final_chunk) > max_chars:
            raise ValueError("Internal Telegram chunk exceeded its size limit")
        chunks.append(final_chunk)

    return chunks or [""]
