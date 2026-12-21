import html
import re
import unittest
from html.parser import HTMLParser

from nocturne.telegram_text import split_telegram_html


class _VisibleTextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    @property
    def text(self):
        return "".join(self.parts)


class TelegramHtmlSplittingTests(unittest.TestCase):
    def assert_chunks_balanced(self, chunks):
        tag_pattern = re.compile(r"^<(/?)([A-Za-z][A-Za-z0-9:-]*)(?:\s+[^<>]*?)?\s*(/?)>$")
        for chunk in chunks:
            stack = []
            for token in re.findall(r"</?[^<>]+>", chunk):
                match = tag_pattern.match(token)
                if not match:
                    continue
                closing, name, self_closing = match.groups()
                if self_closing:
                    continue
                if closing:
                    self.assertTrue(stack, f"Unexpected closing tag in {chunk!r}")
                    self.assertEqual(stack.pop(), name.casefold())
                else:
                    stack.append(name.casefold())
            self.assertEqual(stack, [], f"Unclosed tag in {chunk!r}")

    def visible_text(self, chunks):
        # Strip tags only after joining chunks so entity decoding happens in
        # the same way a Telegram client displays the complete message stream.
        markup_free = re.sub(r"</?[^>]+>", "", "".join(chunks))
        return html.unescape(markup_free)

    def test_plain_text_is_split_without_loss(self):
        text = ("Первое предложение. Второе предложение с важной механикой. " * 120)
        chunks = split_telegram_html(text, max_chars=900)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 900 for chunk in chunks))
        self.assertEqual("".join(chunks), text)
        self.assertEqual(self.visible_text(chunks), text)

    def test_formatting_tags_are_balanced_across_chunks(self):
        content = "Подробный игровой ответ с важными условиями и последовательностью действий. " * 100
        text = f"<b>Заголовок</b>\n<blockquote><i>{content}</i></blockquote><code>Power</code>"
        chunks = split_telegram_html(text, max_chars=700)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 700 for chunk in chunks))
        self.assert_chunks_balanced(chunks)
        self.assertEqual(self.visible_text(chunks), "Заголовок\n" + content + "Power")

    def test_entities_and_links_are_not_split_inside_markup(self):
        text = (
            '<a href="https://example.com/a?x=1&amp;y=2">Открыть &amp; проверить</a> '
            + ("Полезная строка &lt;без потери сущностей&gt;. " * 80)
        )
        chunks = split_telegram_html(text, max_chars=400)
        self.assertTrue(all(len(chunk) <= 400 for chunk in chunks))
        self.assert_chunks_balanced(chunks)
        self.assertEqual(
            self.visible_text(chunks),
            "Открыть & проверить " + ("Полезная строка <без потери сущностей>. " * 80),
        )
        self.assertIn('href="https://example.com/a?x=1&amp;y=2"', "".join(chunks))

    def test_long_unbroken_token_is_split_safely(self):
        text = "А" * 5000
        chunks = split_telegram_html(text, max_chars=1000)
        self.assertTrue(all(len(chunk) <= 1000 for chunk in chunks))
        self.assertEqual("".join(chunks), text)

    def test_empty_and_short_messages_remain_single_chunks(self):
        self.assertEqual(split_telegram_html(""), [""])
        self.assertEqual(split_telegram_html("Короткий ответ."), ["Короткий ответ."])

    def test_too_small_limit_is_rejected(self):
        with self.assertRaises(ValueError):
            split_telegram_html("text", max_chars=20)


if __name__ == "__main__":
    unittest.main()
