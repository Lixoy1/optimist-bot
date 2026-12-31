import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from nocturne.bot import NocturneApplication
from nocturne.reactions import ContextReactionEngine


class ContextReactionDeliveryTests(unittest.IsolatedAsyncioTestCase):
    def make_app(self):
        app = NocturneApplication.__new__(NocturneApplication)
        app.store = Mock()
        app.store.get_egg_state.return_value = {}
        app.bot = SimpleNamespace(set_message_reaction=AsyncMock(return_value=True))
        app.context_reactions = ContextReactionEngine(
            chance=0.25,
            chat_cooldown_seconds=75,
            user_cooldown_seconds=180,
            hourly_limit=6,
        )
        app._usage_chat_fields = Mock(return_value={"chat_type": "private"})
        app._emit_usage_event = Mock()
        return app

    async def test_private_chat_reacts_to_strong_positive_context(self):
        app = self.make_app()
        message = SimpleNamespace(
            chat=SimpleNamespace(id=123, type="private"),
            from_user=SimpleNamespace(id=42),
            message_id=77,
        )
        with patch("nocturne.bot.random.random", return_value=0.01):
            sent = await app._maybe_set_group_context_reaction(
                message, "Спасибо, очень помог!",
                {"mode": "companion", "reactions_enabled": False},
                addressed=True, reply_to_human=False,
            )

        self.assertTrue(sent)
        app.bot.set_message_reaction.assert_awaited_once()
        kwargs = app.bot.set_message_reaction.await_args.kwargs
        self.assertEqual(kwargs["chat_id"], 123)
        self.assertEqual(kwargs["message_id"], 77)
        self.assertEqual(kwargs["reaction"][0].emoji, "❤️")
        app.store.save_context_reaction_state.assert_called_once()
        self.assertEqual(
            app._emit_usage_event.call_args.args[0],
            "private_context_reaction_sent",
        )

    async def test_private_reaction_is_not_lost_to_probability_roll(self):
        app = self.make_app()
        message = SimpleNamespace(
            chat=SimpleNamespace(id=123, type="private"),
            from_user=SimpleNamespace(id=42),
            message_id=78,
        )
        with patch("nocturne.bot.random.random", return_value=0.99):
            sent = await app._maybe_set_group_context_reaction(
                message, "Ага, точно, договорились!",
                {"mode": "companion"},
                addressed=True, reply_to_human=False,
            )

        self.assertTrue(sent)
        self.assertEqual(
            app.bot.set_message_reaction.await_args.kwargs["reaction"][0].emoji,
            "👍",
        )

    async def test_group_reaction_remains_probability_limited(self):
        app = self.make_app()
        message = SimpleNamespace(
            chat=SimpleNamespace(id=-100123, type="supergroup"),
            from_user=SimpleNamespace(id=42),
            message_id=79,
        )
        with patch("nocturne.bot.random.random", return_value=0.99):
            sent = await app._maybe_set_group_context_reaction(
                message, "Спасибо, очень помог!",
                {"mode": "companion", "reactions_enabled": True},
                addressed=False, reply_to_human=False,
            )

        self.assertFalse(sent)
        app.bot.set_message_reaction.assert_not_awaited()

    async def test_telegram_rejection_is_logged_with_actionable_description(self):
        app = self.make_app()
        app.bot.set_message_reaction.side_effect = RuntimeError("REACTION_NOT_ALLOWED")
        message = SimpleNamespace(
            chat=SimpleNamespace(id=123, type="private"),
            from_user=SimpleNamespace(id=42),
            message_id=80,
        )
        with patch("nocturne.bot.random.random", return_value=0.99), patch(
            "nocturne.bot.log.warning"
        ) as warning:
            sent = await app._maybe_set_group_context_reaction(
                message, "Спасибо, очень помог!",
                {"mode": "companion"},
                addressed=True, reply_to_human=False,
            )

        self.assertFalse(sent)
        self.assertTrue(
            any("REACTION_NOT_ALLOWED" in str(call) for call in warning.call_args_list)
        )

    async def test_private_serious_context_never_receives_reaction(self):
        app = self.make_app()
        message = SimpleNamespace(
            chat=SimpleNamespace(id=123, type="private"),
            from_user=SimpleNamespace(id=42),
            message_id=77,
        )
        with patch("nocturne.bot.random.random", return_value=0.0):
            sent = await app._maybe_set_group_context_reaction(
                message, "Переживаю из-за развода.",
                {"mode": "companion"},
                addressed=True, reply_to_human=False,
            )

        self.assertFalse(sent)
        app.bot.set_message_reaction.assert_not_awaited()

    async def test_group_reaction_requires_the_admin_toggle(self):
        app = self.make_app()
        message = SimpleNamespace(
            chat=SimpleNamespace(id=-100123, type="supergroup"),
            from_user=SimpleNamespace(id=42),
            message_id=77,
        )
        with patch("nocturne.bot.random.random", return_value=0.0):
            sent = await app._maybe_set_group_context_reaction(
                message, "Спасибо, очень помог!",
                {"mode": "companion", "reactions_enabled": False},
                addressed=False, reply_to_human=False,
            )

        self.assertFalse(sent)
        app.bot.set_message_reaction.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
