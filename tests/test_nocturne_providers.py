import unittest
from types import SimpleNamespace

from nocturne.providers import LLMRouter, ProviderError


def settings(**overrides):
    values = {
        "deepseek_api_key": "star-secret",
        "deepseek_base_url": "https://ai.starimg.ru/v1",
        "deepseek_chat_model": "deepseek-v4.1-flash-1214",
        "deepseek_reasoning_model": "deepseek-v4-pro-0813",
        "deepseek_vision_model": "deepseek-v4.1-flash-1214",
        "openrouter_api_key": "or-secret",
        "openrouter_base_url": "https://openrouter.ai/api/v1",
        "openrouter_model": "provider/text-free",
        "openrouter_vision_model": "provider/vision-free",
        "groq_api_key": "",
        "groq_fallback_model": "openai/gpt-oss-120b",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class RouterTests(unittest.IsolatedAsyncioTestCase):
    async def test_chat_uses_starimg_flash_1214(self):
        router = LLMRouter(settings())
        calls = []

        async def fake_post(base_url, api_key, payload, **kwargs):
            calls.append((base_url, api_key, payload["model"], kwargs["provider"]))
            return "answer"

        router._post = fake_post
        result = await router.complete([{"role": "user", "content": "hello"}])
        self.assertEqual(result, "answer")
        self.assertEqual(calls, [
            ("https://ai.starimg.ru/v1", "star-secret", "deepseek-v4.1-flash-1214", "StarIMG / DeepSeek")
        ])

    async def test_reasoning_uses_pro_0813(self):
        router = LLMRouter(settings())
        calls = []

        async def fake_post(base_url, api_key, payload, **kwargs):
            calls.append(payload["model"])
            return "reasoned"

        router._post = fake_post
        await router.complete([{"role": "user", "content": "compare strategies"}], task="reasoning")
        self.assertEqual(calls, ["deepseek-v4-pro-0813"])

    async def test_primary_failure_falls_back_to_openrouter_text(self):
        router = LLMRouter(settings())
        calls = []

        async def fake_post(base_url, api_key, payload, **kwargs):
            calls.append((base_url, payload["model"]))
            if kwargs["provider"] == "StarIMG / DeepSeek":
                raise RuntimeError("primary unavailable")
            return "fallback"

        router._post = fake_post
        result = await router.complete([{"role": "user", "content": "hello"}])
        self.assertEqual(result, "fallback")
        self.assertEqual(calls[-1], ("https://openrouter.ai/api/v1", "provider/text-free"))
        self.assertEqual(router.last_provider, "OpenRouter")

    async def test_vision_uses_primary_model_then_openrouter_vision_fallback(self):
        router = LLMRouter(settings())
        calls = []
        messages = [{
            "role": "user",
            "content": [
                {"type": "text", "text": "read screenshot"},
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,AA=="}},
            ],
        }]

        async def fake_post(base_url, api_key, payload, **kwargs):
            calls.append((kwargs["provider"], payload["model"]))
            if kwargs["provider"] == "StarIMG / DeepSeek":
                raise RuntimeError("vision unsupported")
            return "image described"

        router._post = fake_post
        result = await router.complete(messages, task="vision")
        self.assertEqual(result, "image described")
        self.assertEqual(calls, [
            ("StarIMG / DeepSeek", "deepseek-v4.1-flash-1214"),
            ("OpenRouter", "provider/vision-free"),
        ])

    async def test_vision_never_falls_back_to_text_only_model(self):
        router = LLMRouter(settings(openrouter_vision_model=""))
        messages = [{
            "role": "user",
            "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,AA=="}}],
        }]

        async def fail_primary(*args, **kwargs):
            raise RuntimeError("vision unsupported")

        router._post = fail_primary
        with self.assertRaises(ProviderError):
            await router.complete(messages, task="vision")


if __name__ == "__main__":
    unittest.main()
