import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from nocturne.bot import NocturneApplication


class StickerDeliveryTests(unittest.IsolatedAsyncioTestCase):
    def make_app(self, *, selection=None, learned=None, side_effect=None, chat_type="private"):
        app = NocturneApplication.__new__(NocturneApplication)
        app.store = Mock()
        app.store.get_chat_media_settings.return_value = {
            "stickers_enabled": True,
            "sticker_chance": 0.20,
        }
        app.store.get_egg_state.return_value = {}
        app.store.list_chat_stickers.return_value = learned or []
        app.store.save_curated_sticker_state = Mock()

        app.curated_stickers = Mock()
        app.curated_stickers.select.return_value = selection
        app.curated_stickers.quarantine.return_value = True

        app.bot = SimpleNamespace(send_sticker=AsyncMock(side_effect=side_effect))
        app._usage_chat_fields = Mock(return_value={"chat_type": chat_type})
        app._usage_user_ref = Mock(return_value="private-user")
        app._emit_usage_event = Mock()
        app._sticker_send_locks = {}
        message = SimpleNamespace(
            chat=SimpleNamespace(id=123, type=chat_type),
            from_user=SimpleNamespace(id=42),
            message_id=77,
            message_thread_id=None,
            text=None,
            caption=None,
        )
        return app, message

    def curated_selection(self):
        return SimpleNamespace(
            index=4,
            file_id="curated-file-id",
            category="laughter",
            next_state={"curated_stickers": {"sent": True}},
        )

    async def test_private_curated_sticker_is_not_lost_to_probability_roll(self):
        app, message = self.make_app(selection=self.curated_selection())

        with patch("nocturne.bot.random.random", return_value=0.99):
            await app._send_context_sticker_locked(
                message,
                "Это действительно смешно 😂",
                user_text="Ха-ха, вот это угар!",
            )

        app.bot.send_sticker.assert_awaited_once()
        self.assertEqual(
            app.bot.send_sticker.await_args.kwargs["sticker"],
            "curated-file-id",
        )
        app.store.save_curated_sticker_state.assert_called_once()
        self.assertEqual(
            app._emit_usage_event.call_args.kwargs["message_kind"],
            "sticker",
        )

    async def test_group_curated_sticker_remains_probability_limited(self):
        app, message = self.make_app(
            selection=self.curated_selection(),
            chat_type="supergroup",
        )

        with patch("nocturne.bot.random.random", return_value=0.99):
            await app._send_context_sticker_locked(
                message,
                "Это действительно смешно 😂",
                user_text="Ха-ха, вот это угар!",
            )

        app.bot.send_sticker.assert_not_awaited()
        app.store.save_curated_sticker_state.assert_not_called()

    async def test_invalid_curated_file_falls_back_and_logs_telegram_description(self):
        learned = [{"file_id": "learned-file-id", "emoji": "🙂", "set_name": "legacy"}]
        app, message = self.make_app(
            selection=self.curated_selection(),
            learned=learned,
            side_effect=[
                RuntimeError("Bad Request: wrong file identifier/HTTP URL specified"),
                SimpleNamespace(message_id=78),
            ],
        )

        with patch("nocturne.bot.log.warning") as warning:
            await self._send_with_error(app, message)

        self.assertEqual(app.bot.send_sticker.await_count, 2)
        self.assertEqual(
            app.bot.send_sticker.await_args_list[0].kwargs["sticker"],
            "curated-file-id",
        )
        self.assertEqual(
            app.bot.send_sticker.await_args_list[1].kwargs["sticker"],
            "learned-file-id",
        )
        app.curated_stickers.quarantine.assert_called_once_with(4)
        app.store.save_curated_sticker_state.assert_called_once()
        self.assertTrue(
            any(
                "wrong file identifier" in str(call).casefold()
                for call in warning.call_args_list
            )
        )

    async def test_private_learned_fallback_keeps_probability_gate(self):
        app, message = self.make_app(selection=None)

        with patch("nocturne.bot.random.random", return_value=0.99):
            await app._send_context_sticker_locked(
                message,
                "Обычный ответ без sticker-сигнала.",
                user_text="Какой сегодня день?",
            )

        app.bot.send_sticker.assert_not_awaited()
        app.store.list_chat_stickers.assert_not_called()

    async def test_disabled_stickers_are_never_sent(self):
        app, message = self.make_app(selection=self.curated_selection())
        app.store.get_chat_media_settings.return_value = {
            "stickers_enabled": False,
            "sticker_chance": 0.20,
        }

        await app._send_context_sticker_locked(
            message,
            "Это действительно смешно 😂",
            user_text="Ха-ха, вот это угар!",
        )

        app.bot.send_sticker.assert_not_awaited()

    async def _send_with_error(self, app, message):
        await app._send_context_sticker_locked(
            message,
            "Это действительно смешно 😂",
            user_text="Ха-ха, вот это угар!",
        )


if __name__ == "__main__":
    unittest.main()
