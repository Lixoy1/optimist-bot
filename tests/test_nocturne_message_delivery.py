import html
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from aiogram.types import ReplyParameters

from nocturne.bot import NocturneApplication


class TelegramReplyDeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_long_reply_is_split_and_kept_in_the_same_forum_topic(self):
        app = NocturneApplication.__new__(NocturneApplication)
        sent = []

        async def send_message(**kwargs):
            message = SimpleNamespace(message_id=100 + len(sent))
            sent.append(kwargs)
            return message

        app.bot = SimpleNamespace(send_message=AsyncMock(side_effect=send_message))
        app._usage_chat_fields = Mock(return_value={"chat_type": "supergroup"})
        app._usage_user_ref = Mock(return_value="stable-user-ref")
        app._emit_usage_event = Mock()

        source = "Шаг первый: подготовь ресурсы. " + (
            "Шаг второй: выполни действие и проверь результат. " * 130
        )
        await app._reply_message(
            SimpleNamespace(
                chat=SimpleNamespace(id=-100123, type="supergroup"),
                message_id=42,
                message_thread_id=7,
                from_user=SimpleNamespace(id=55),
            ),
            html.escape(source),
            reply_markup={"inline_keyboard": []},
        )

        self.assertGreater(len(sent), 1)
        self.assertTrue(all(len(item["text"]) <= 3900 for item in sent))
        self.assertTrue(all(item["message_thread_id"] == 7 for item in sent))
        self.assertIsInstance(sent[0]["reply_parameters"], ReplyParameters)
        self.assertEqual(sent[0]["reply_parameters"].message_id, 42)
        self.assertEqual(sent[1]["reply_parameters"].message_id, 100)
        self.assertIn("reply_markup", sent[0])
        self.assertTrue(all("reply_markup" not in item for item in sent[1:]))
        self.assertEqual("".join(item["text"] for item in sent), html.escape(source))
        app._emit_usage_event.assert_called_once()
        self.assertEqual(app._emit_usage_event.call_args.args[0], "reply_sent")
        self.assertEqual(app._emit_usage_event.call_args.kwargs["message_count"], len(sent))


if __name__ == "__main__":
    unittest.main()
