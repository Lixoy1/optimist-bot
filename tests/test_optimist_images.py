from types import SimpleNamespace
import asyncio
import base64

import pytest

import optimist_image_utils as image_utils
import optimist_hotfixes as hotfixes


JPEG = b"\xff\xd8\xff" + b"optimist-test-image"
PNG = b"\x89PNG\r\n\x1a\n" + b"optimist-test-image"


def _logger():
    class Logger:
        def info(self, *args, **kwargs):
            pass

        def warning(self, *args, **kwargs):
            pass

        def exception(self, *args, **kwargs):
            pass
    return Logger()


def test_image_mime_detection_uses_file_signature_not_extension():
    assert image_utils.detect_image_mime(JPEG) == "image/jpeg"
    assert image_utils.detect_image_mime(PNG) == "image/png"
    assert image_utils.detect_image_mime(b"this is not an image") is None


def test_image_validation_rejects_empty_oversized_and_mime_mismatch_payloads():
    assert image_utils.validate_image_bytes(b"") == (None, None, "empty image payload")
    assert image_utils.validate_image_bytes(JPEG, max_bytes=2)[0] is None
    valid, mime, error = image_utils.validate_image_bytes(JPEG, declared_mime="image/png")
    assert valid is None
    assert "MIME mismatch" in error
    valid, mime, error = image_utils.validate_image_bytes(JPEG, declared_mime="image/jpeg")
    assert valid == JPEG
    assert mime == "image/jpeg"
    assert error == ""


def test_base64_decoder_accepts_data_uri_and_checks_decoded_image():
    encoded = base64.b64encode(PNG).decode("ascii")
    valid, mime, error = image_utils.decode_base64_image(
        f"data:image/png;base64,{encoded}"
    )
    assert valid == PNG
    assert mime == "image/png"
    assert error == ""


def test_base64_decoder_rejects_invalid_base64_and_non_image_data():
    assert image_utils.decode_base64_image("###")[0] is None
    text_payload = base64.b64encode(b"not an image").decode("ascii")
    assert image_utils.decode_base64_image(text_payload)[0] is None


def test_filename_extension_is_based_on_bytes_not_provider_claim():
    assert image_utils.image_filename(JPEG) == "optimist_image.jpg"
    assert image_utils.image_filename(PNG, "cover") == "cover.png"
    assert image_utils.image_filename(b"unknown") == "optimist_image.bin"


def test_reference_edit_prompt_locks_identity_and_limits_changes():
    prompt = image_utils.build_reference_edit_prompt(
        "Замени куртку на чёрный пиджак, фон оставь прежним.",
        "natural photo",
    )
    assert "preserve that same person's recognizable identity" in prompt
    assert "Do not replace the person" in prompt
    assert "Change only the elements explicitly requested" in prompt
    assert "Замени куртку" in prompt
    assert "natural photo" in prompt


def test_provider_order_respects_primary_and_fallback_configuration():
    app = SimpleNamespace(
        IMAGE_PROVIDER="huggingface, pixazo, huggingface",
        IMAGE_FALLBACK_PROVIDER="horde,pollinations",
    )
    assert hotfixes._configured_provider_order(app) == [
        "huggingface", "pixazo", "horde", "pollinations"
    ]


def test_provider_configuration_requires_credentials_and_paid_opt_in_for_gemini(monkeypatch):
    app = SimpleNamespace(
        PIXAZO_API_KEY=None,
        GEMINI_API_KEY="gemini-key",
        HF_TOKEN="hf-key",
    )
    assert not hotfixes._provider_is_configured(app, "pixazo")
    monkeypatch.setattr(hotfixes, "IMAGE_ALLOW_PAID_GEMINI", False)
    assert not hotfixes._provider_is_configured(app, "gemini")
    monkeypatch.setattr(hotfixes, "IMAGE_ALLOW_PAID_GEMINI", True)
    assert hotfixes._provider_is_configured(app, "gemini")
    assert hotfixes._provider_is_configured(app, "huggingface")
    assert hotfixes._provider_is_configured(app, "horde")


def test_reference_edit_never_drops_reference_or_calls_text_prompt_enhancer(monkeypatch):
    monkeypatch.setattr(hotfixes, "IMAGE_ALLOW_PAID_GEMINI", True)
    app = SimpleNamespace(
        GEMINI_API_KEY="test-key",
        GEMINI_IMAGE_MODEL="gemini-3.1-flash-image",
        logger=_logger(),
        enhance_image_prompt=lambda *args: (_ for _ in ()).throw(
            AssertionError("reference edits must not use the text-only enhancer")
        ),
    )
    calls = []

    async def fake_gemini(_app, prompt, style="", *, reference_image=None, reference_mime=None):
        calls.append((prompt, style, reference_image, reference_mime))
        return JPEG

    monkeypatch.setattr(hotfixes, "gemini_generate_image_bytes", fake_gemini)
    result = asyncio.run(hotfixes.generate_image(
        app,
        "Поменяй куртку",
        "realistic",
        reference_image=JPEG,
        reference_mime="image/jpeg",
    ))
    assert result[0] == JPEG
    assert result[1] is None
    assert result[2].startswith("Gemini edit/")
    assert len(calls) == 1
    assert calls[0][2] == JPEG
    assert calls[0][3] == "image/jpeg"


def test_reference_edit_without_gemini_fails_explicitly_without_text_only_fallback(monkeypatch):
    app = SimpleNamespace(
        GEMINI_API_KEY=None,
        logger=_logger(),
        enhance_image_prompt=lambda *args: "should not run",
    )
    called = False

    async def forbidden(*args, **kwargs):
        nonlocal called
        called = True
        return JPEG

    monkeypatch.setattr(hotfixes, "gemini_generate_image_bytes", forbidden)
    result = asyncio.run(hotfixes.generate_image(app, "edit", reference_image=JPEG))
    assert result[0] is None
    assert "Gemini Image edit unavailable" in result[2]
    assert called is False


def test_image_provider_chain_uses_configured_order_and_skips_corrupt_bytes(monkeypatch):
    app = SimpleNamespace(
        IMAGE_PROVIDER="huggingface,pixazo",
        IMAGE_FALLBACK_PROVIDER="horde",
        PIXAZO_API_KEY="pixazo-key",
        PIXAZO_MODEL="flux-schnell",
        GEMINI_API_KEY="gemini-key",
        HF_TOKEN="hf-key",
        HF_IMAGE_MODEL="test-model",
        AI_HORDE_MODEL="test-horde",
        logger=_logger(),
        enhance_image_prompt=lambda *args: asyncio.sleep(0, result="improved"),
        huggingface_generate_image_bytes=lambda *args: asyncio.sleep(0, result=b"corrupt response"),
        ai_horde_generate_image_bytes=lambda *args: asyncio.sleep(0, result=None),
    )
    monkeypatch.setattr(hotfixes, "POLLINATIONS_API_KEY", "")

    async def pixazo(_app, prompt, style=""):
        return JPEG

    monkeypatch.setattr(hotfixes, "pixazo_generate_image_bytes", pixazo)
    result = asyncio.run(hotfixes.generate_image(app, "draw a cat"))
    assert result[0] == JPEG
    assert result[2].startswith("Pixazo/")


def test_no_image_credentials_reports_no_provider_instead_of_falling_through_unconfigured_pollinations(monkeypatch):
    app = SimpleNamespace(
        IMAGE_PROVIDER="pixazo,gemini,huggingface,pollinations",
        IMAGE_FALLBACK_PROVIDER="",
        PIXAZO_API_KEY=None,
        GEMINI_API_KEY=None,
        HF_TOKEN=None,
        logger=_logger(),
        enhance_image_prompt=lambda *args: asyncio.sleep(0, result="improved"),
    )
    monkeypatch.setattr(hotfixes, "POLLINATIONS_API_KEY", "")
    result = asyncio.run(hotfixes.generate_image(app, "draw"))
    assert result == (None, None, "none")
    assert "no image provider" in hotfixes.image_diag_text()



def test_download_reference_photo_uses_largest_telegram_photo_and_validates_bytes():
    class FakeBot:
        def __init__(self):
            self.requested_file_id = None

        async def get_file(self, file_id):
            self.requested_file_id = file_id
            return SimpleNamespace(file_path="photos/source.jpg")

        async def download_file(self, file_path, destination):
            assert file_path == "photos/source.jpg"
            destination.write(JPEG)

    small = SimpleNamespace(file_id="small", file_size=20)
    large = SimpleNamespace(file_id="large", file_size=len(JPEG) + 10)
    message = SimpleNamespace(photo=[small, large], document=None, reply_to_message=None)
    bot = FakeBot()
    app = SimpleNamespace(bot=bot, logger=_logger())

    image, mime, error = asyncio.run(hotfixes._download_reference_image(app, message))
    assert image == JPEG
    assert mime == "image/jpeg"
    assert error == ""
    assert bot.requested_file_id == "large"


def test_download_reference_photo_rejects_file_size_over_limit_before_download():
    class FakeBot:
        async def get_file(self, file_id):
            raise AssertionError("Oversized sources must be rejected before the download")

    too_large = SimpleNamespace(file_id="large", file_size=image_utils.MAX_REFERENCE_IMAGE_BYTES + 1)
    message = SimpleNamespace(photo=[too_large], document=None, reply_to_message=None)
    app = SimpleNamespace(bot=FakeBot(), logger=_logger())
    image, mime, error = asyncio.run(hotfixes._download_reference_image(app, message))
    assert image is None
    assert mime is None
    assert "10 МБ" in error


def test_download_reference_photo_rejects_non_image_payload():
    class FakeBot:
        async def get_file(self, file_id):
            return SimpleNamespace(file_path="photos/not-image.bin")

        async def download_file(self, file_path, destination):
            destination.write(b"plain text, not an image")

    message = SimpleNamespace(
        photo=[SimpleNamespace(file_id="bad", file_size=24)],
        document=None,
        reply_to_message=None,
    )
    app = SimpleNamespace(bot=FakeBot(), logger=_logger())
    image, mime, error = asyncio.run(hotfixes._download_reference_image(app, message))
    assert image is None
    assert mime is None
    assert "не удалось прочитать" in error.lower()


def test_runtime_router_registers_text_and_photo_caption_draw_intents():
    app = SimpleNamespace()
    router = hotfixes.build_runtime_router(app)
    callback_names = {handler.callback.__name__ for handler in router.message.handlers}
    assert "natural_draw_text" in callback_names
    assert "natural_draw_caption" in callback_names



class _FakeContent:
    def __init__(self, body):
        self.body = body

    async def read(self, limit=-1):
        if limit is None or limit < 0:
            return self.body
        return self.body[:limit]


class _FakeResponse:
    def __init__(self, status, body, headers=None):
        self.status = status
        self.content = _FakeContent(body)
        self.headers = headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class _FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.responses.pop(0)


def test_gemini_reference_edit_posts_source_image_and_falls_forward_to_stable_model(monkeypatch):
    monkeypatch.setattr(hotfixes, "IMAGE_ALLOW_PAID_GEMINI", True)
    image_b64 = base64.b64encode(JPEG).decode("ascii")
    response_json = {
        "candidates": [{
            "content": {
                "parts": [{
                    "inlineData": {
                        "mimeType": "image/jpeg",
                        "data": image_b64,
                    }
                }]
            }
        }]
    }
    session = _FakeSession([
        _FakeResponse(404, b'{"error":{"message":"model not found"}}'),
        _FakeResponse(200, __import__("json").dumps(response_json).encode("utf-8")),
    ])
    monkeypatch.setattr(hotfixes.aiohttp, "ClientSession", lambda *args, **kwargs: session)
    app = SimpleNamespace(
        GEMINI_API_KEY="test-gemini-key",
        GEMINI_IMAGE_MODEL="gemini-2.5-flash-image",
        logger=_logger(),
    )

    result = asyncio.run(hotfixes.gemini_generate_image_bytes(
        app,
        "Поменяй фон",
        "natural",
        reference_image=JPEG,
        reference_mime="image/jpeg",
    ))

    assert result == JPEG
    assert len(session.calls) == 2
    assert "gemini-2.5-flash-image:generateContent" in session.calls[0][0]
    assert "gemini-3.1-flash-image:generateContent" in session.calls[1][0]
    sent_payload = session.calls[0][1]["json"]
    parts = sent_payload["contents"][0]["parts"]
    assert "preserve that same person's recognizable identity" in parts[0]["text"]
    assert parts[1]["inline_data"]["mime_type"] == "image/jpeg"
    assert base64.b64decode(parts[1]["inline_data"]["data"]) == JPEG


def test_gemini_text_to_image_does_not_send_an_empty_or_fake_reference(monkeypatch):
    monkeypatch.setattr(hotfixes, "IMAGE_ALLOW_PAID_GEMINI", True)
    image_b64 = base64.b64encode(PNG).decode("ascii")
    response_json = {
        "candidates": [{
            "content": {
                "parts": [{
                    "inlineData": {
                        "mimeType": "image/png",
                        "data": image_b64,
                    }
                }]
            }
        }]
    }
    session = _FakeSession([
        _FakeResponse(200, __import__("json").dumps(response_json).encode("utf-8")),
    ])
    monkeypatch.setattr(hotfixes.aiohttp, "ClientSession", lambda *args, **kwargs: session)
    app = SimpleNamespace(
        GEMINI_API_KEY="test-gemini-key",
        GEMINI_IMAGE_MODEL="gemini-3.1-flash-image",
        logger=_logger(),
    )

    result = asyncio.run(hotfixes.gemini_generate_image_bytes(app, "A cat in space"))
    assert result == PNG
    assert len(session.calls) == 1
    parts = session.calls[0][1]["json"]["contents"][0]["parts"]
    assert len(parts) == 1
    assert "text" in parts[0]


def test_bounded_image_download_rejects_html_and_accepts_real_jpeg():
    class FakeSession:
        def __init__(self, response):
            self.response = response

        def get(self, url, headers=None, timeout=None, **kwargs):
            return self.response

    class FakeResponse:
        def __init__(self, body, content_type):
            self.status = 200
            self.headers = {"Content-Type": content_type}
            self.content = _FakeContent(body)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    bad = asyncio.run(hotfixes._download_image(
        FakeSession(FakeResponse(b"<html>not an image</html>", "image/png")),
        "https://example.test/not-an-image",
    ))
    good = asyncio.run(hotfixes._download_image(
        FakeSession(FakeResponse(JPEG, "image/jpeg")),
        "https://example.test/image.jpg",
    ))
    assert bad is None
    assert good == JPEG



@pytest.mark.parametrize(
    "prompt,ratio,size",
    [
        ("portrait poster, aspect ratio 4:5", "4:5", (895, 1120)),
        ("wide YouTube banner 16:9", "16:9", (1344, 756)),
        ("vertical story 9/16", "9:16", (756, 1344)),
        ("square avatar", None, (1024, 1024)),
    ],
)
def test_aspect_ratio_parser_and_provider_dimensions(prompt, ratio, size):
    assert image_utils.extract_aspect_ratio(prompt) == ratio
    assert image_utils.image_dimensions_for_prompt(prompt) == size


def test_pollinations_url_uses_explicit_portrait_dimensions():
    url = hotfixes._pollinations_url(
        "portrait poster",
        *image_utils.image_dimensions_for_prompt("portrait poster 4:5"),
    )
    assert "width=895" in url
    assert "height=1120" in url


def test_gemini_text_to_image_passes_explicit_aspect_ratio_to_api(monkeypatch):
    monkeypatch.setattr(hotfixes, "IMAGE_ALLOW_PAID_GEMINI", True)
    image_b64 = base64.b64encode(PNG).decode("ascii")
    response_json = {
        "candidates": [{
            "content": {
                "parts": [{
                    "inlineData": {
                        "mimeType": "image/png",
                        "data": image_b64,
                    }
                }]
            }
        }]
    }
    session = _FakeSession([
        _FakeResponse(200, __import__("json").dumps(response_json).encode("utf-8")),
    ])
    monkeypatch.setattr(hotfixes.aiohttp, "ClientSession", lambda *args, **kwargs: session)
    app = SimpleNamespace(
        GEMINI_API_KEY="test-gemini-key",
        GEMINI_IMAGE_MODEL="gemini-3.1-flash-image",
        logger=_logger(),
    )

    result = asyncio.run(hotfixes.gemini_generate_image_bytes(
        app,
        "Create a poster in vertical 4:5 format",
    ))
    assert result == PNG
    payload = session.calls[0][1]["json"]
    assert payload["generationConfig"]["imageConfig"]["aspectRatio"] == "4:5"
    assert "Use an aspect ratio of 4:5" in payload["contents"][0]["parts"][0]["text"]



@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://cdn.example.com/image.png", True),
        ("http://cdn.example.com/image.png", False),
        ("https://localhost/image.png", False),
        ("https://127.0.0.1/image.png", False),
        ("https://10.0.0.5/image.png", False),
        ("https://169.254.169.254/latest/meta-data", False),
        ("https://user:pass@cdn.example.com/image.png", False),
        ("https://cdn.example.com:8443/image.png", False),
        ("file:///etc/passwd", False),
    ],
)
def test_provider_image_url_ssrf_guard(url, expected):
    assert image_utils.is_safe_public_image_url(url) is expected


def test_download_image_rejects_non_https_and_local_urls_before_network_call():
    class ForbiddenSession:
        def get(self, *args, **kwargs):
            raise AssertionError("Unsafe URL must be rejected before the HTTP request")

    assert asyncio.run(hotfixes._download_image(
        ForbiddenSession(),
        "http://127.0.0.1/private",
    )) is None



def test_image_generation_semaphore_bounds_parallel_provider_calls(monkeypatch):
    old_limit = hotfixes.IMAGE_MAX_CONCURRENT
    old_semaphore = hotfixes._IMAGE_SEMAPHORE

    async def scenario():
        active = 0
        peak = 0

        async def fake_core(app, prompt, style="", sticker_mode=False, *, reference_image=None, reference_mime=None):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.01)
            active -= 1
            return JPEG, None, "test-provider"

        monkeypatch.setattr(hotfixes, "_generate_image_unlimited", fake_core)
        app = SimpleNamespace()
        results = await asyncio.gather(*[
            hotfixes.generate_image(app, f"prompt-{index}") for index in range(7)
        ])
        assert peak == 2
        assert all(result[0] == JPEG for result in results)
        assert hotfixes.image_runtime_text().startswith("0/2 active")
        assert "0 waiting" in hotfixes.image_runtime_text()

    try:
        hotfixes.IMAGE_MAX_CONCURRENT = 2
        hotfixes._IMAGE_SEMAPHORE = None
        asyncio.run(scenario())
    finally:
        hotfixes.IMAGE_MAX_CONCURRENT = old_limit
        hotfixes._IMAGE_SEMAPHORE = old_semaphore



def test_gemini_paid_image_calls_are_disabled_by_default_even_with_api_key(monkeypatch):
    monkeypatch.setattr(hotfixes, "IMAGE_ALLOW_PAID_GEMINI", False)
    app = SimpleNamespace(
        GEMINI_API_KEY="test-gemini-key",
        GEMINI_IMAGE_MODEL="gemini-3.1-flash-image",
        logger=_logger(),
    )
    called = False

    async def forbidden(*args, **kwargs):
        nonlocal called
        called = True
        return JPEG

    monkeypatch.setattr(hotfixes, "gemini_generate_image_bytes", forbidden)
    result = asyncio.run(hotfixes.generate_image(
        app, "измени фон", reference_image=JPEG, reference_mime="image/jpeg"
    ))
    assert result[0] is None
    assert "paid provider opt-in required" in result[2]
    assert called is False


def test_gemini_direct_image_function_also_enforces_paid_opt_in(monkeypatch):
    monkeypatch.setattr(hotfixes, "IMAGE_ALLOW_PAID_GEMINI", False)
    app = SimpleNamespace(
        GEMINI_API_KEY="test-gemini-key",
        GEMINI_IMAGE_MODEL="gemini-3.1-flash-image",
        logger=_logger(),
    )
    result = asyncio.run(hotfixes.gemini_generate_image_bytes(app, "a cat"))
    assert result is None
    assert "IMAGE_ALLOW_PAID_GEMINI=1" in hotfixes.image_diag_text()



def test_download_reference_checks_server_file_size_before_streaming():
    class FakeBot:
        async def get_file(self, file_id):
            return SimpleNamespace(
                file_path="photos/huge.jpg",
                file_size=image_utils.MAX_REFERENCE_IMAGE_BYTES + 1,
            )

        async def download_file(self, file_path, destination):
            raise AssertionError("Server-side file size must be checked before streaming")

    message = SimpleNamespace(
        photo=[SimpleNamespace(file_id="large", file_size=12)],
        document=None,
        reply_to_message=None,
    )
    app = SimpleNamespace(bot=FakeBot(), logger=_logger())
    image, mime, error = asyncio.run(hotfixes._download_reference_image(app, message))
    assert image is None
    assert mime is None
    assert "10 МБ" in error


def test_download_reference_stops_stream_when_actual_bytes_exceed_limit():
    class FakeBot:
        async def get_file(self, file_id):
            return SimpleNamespace(file_path="photos/unknown-size.jpg")

        async def download_file(self, file_path, destination):
            destination.write(b"x" * 1024)
            destination.write(b"x" * image_utils.MAX_REFERENCE_IMAGE_BYTES)

    message = SimpleNamespace(
        photo=[SimpleNamespace(file_id="unknown", file_size=0)],
        document=None,
        reply_to_message=None,
    )
    app = SimpleNamespace(bot=FakeBot(), logger=_logger())
    image, mime, error = asyncio.run(hotfixes._download_reference_image(app, message))
    assert image is None
    assert mime is None
    assert "10 МБ" in error



def test_cancelled_queued_image_job_does_not_leak_semaphore_or_waiter_count(monkeypatch):
    old_limit = hotfixes.IMAGE_MAX_CONCURRENT
    old_semaphore = hotfixes._IMAGE_SEMAPHORE

    async def scenario():
        entered = asyncio.Event()
        release = asyncio.Event()

        async def fake_core(app, prompt, style="", sticker_mode=False, *, reference_image=None, reference_mime=None):
            if prompt == "hold":
                entered.set()
                await release.wait()
            return JPEG, None, "test-provider"

        monkeypatch.setattr(hotfixes, "_generate_image_unlimited", fake_core)
        app = SimpleNamespace()
        first = asyncio.create_task(hotfixes.generate_image(app, "hold"))
        await entered.wait()

        waiting = asyncio.create_task(hotfixes.generate_image(app, "cancel while queued"))
        for _ in range(50):
            if hotfixes._IMAGE_WAITING == 1:
                break
            await asyncio.sleep(0.001)
        assert hotfixes._IMAGE_WAITING == 1

        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        assert hotfixes._IMAGE_WAITING == 0
        assert hotfixes._IMAGE_ACTIVE == 1

        release.set()
        assert (await first)[0] == JPEG
        assert hotfixes._IMAGE_ACTIVE == 0
        assert hotfixes._IMAGE_WAITING == 0

        assert (await hotfixes.generate_image(app, "after cancellation"))[0] == JPEG

    try:
        hotfixes.IMAGE_MAX_CONCURRENT = 1
        hotfixes._IMAGE_SEMAPHORE = None
        asyncio.run(scenario())
    finally:
        hotfixes.IMAGE_MAX_CONCURRENT = old_limit
        hotfixes._IMAGE_SEMAPHORE = old_semaphore



def test_pollinations_request_uses_bearer_auth_canonical_model_and_requested_dimensions(monkeypatch):
    class Response:
        status = 200
        headers = {"Content-Type": "image/jpeg"}
        content = _FakeContent(JPEG)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    class Session:
        calls = []

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def get(self, url, headers=None, timeout=None):
            self.calls.append({"url": url, "headers": headers, "timeout": timeout})
            return Response()

    session = Session()
    monkeypatch.setattr(hotfixes.aiohttp, "ClientSession", lambda: session)
    monkeypatch.setattr(hotfixes, "POLLINATIONS_API_KEY", "pollinations-test-key")
    monkeypatch.setattr(hotfixes, "POLLINATIONS_IMAGE_MODEL", "black-forest-labs/flux.1-schnell")

    result = asyncio.run(hotfixes.pollinations_generate_image_bytes(
        SimpleNamespace(logger=_logger()),
        "vertical poster 4:5",
    ))
    assert result == JPEG
    assert len(session.calls) == 1
    call = session.calls[0]
    assert call["headers"]["Authorization"] == "Bearer pollinations-test-key"
    assert "model=black-forest-labs%2Fflux.1-schnell" in call["url"]
    assert "width=895" in call["url"]
    assert "height=1120" in call["url"]
    assert call["timeout"].total == 120



def test_download_image_does_not_follow_redirect_to_private_address():
    class RedirectResponse:
        status = 302
        headers = {"Location": "http://169.254.169.254/latest/meta-data"}
        content = _FakeContent(b"")

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    class Session:
        def __init__(self):
            self.urls = []

        def get(self, url, headers=None, timeout=None, allow_redirects=True):
            self.urls.append((url, allow_redirects))
            return RedirectResponse()

    session = Session()
    result = asyncio.run(hotfixes._download_image(
        session,
        "https://cdn.example.com/image.jpg",
    ))
    assert result is None
    assert len(session.urls) == 1
    assert session.urls[0][1] is False




def test_public_only_dns_resolver_accepts_public_ips(monkeypatch):
    class FakeResolver:
        async def resolve(self, host, port=0, family=0):
            return [{"host": "8.8.8.8", "hostname": host, "port": port, "family": 2, "proto": 0, "flags": 0}]

        async def close(self):
            pass

    monkeypatch.setattr(image_utils.aiohttp.resolver, "DefaultResolver", FakeResolver)
    resolver = image_utils.PublicOnlyResolver()
    result = asyncio.run(resolver.resolve("cdn.example.com", 443))
    assert result[0]["host"] == "8.8.8.8"
    asyncio.run(resolver.close())


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "169.254.169.254",
        "::1",
        "fc00::1",
    ],
)
def test_public_only_dns_resolver_rejects_non_global_dns_results(monkeypatch, address):
    class FakeResolver:
        async def resolve(self, host, port=0, family=0):
            return [{"host": address, "hostname": host, "port": port, "family": 2, "proto": 0, "flags": 0}]

        async def close(self):
            pass

    monkeypatch.setattr(image_utils.aiohttp.resolver, "DefaultResolver", FakeResolver)
    resolver = image_utils.PublicOnlyResolver()
    with pytest.raises(OSError, match="non-public"):
        asyncio.run(resolver.resolve("attacker.example", 443))
    asyncio.run(resolver.close())


def test_public_only_dns_resolver_rejects_mixed_public_and_private_answers(monkeypatch):
    class FakeResolver:
        async def resolve(self, host, port=0, family=0):
            return [
                {"host": "8.8.8.8", "hostname": host, "port": port, "family": 2, "proto": 0, "flags": 0},
                {"host": "10.0.0.2", "hostname": host, "port": port, "family": 2, "proto": 0, "flags": 0},
            ]

        async def close(self):
            pass

    monkeypatch.setattr(image_utils.aiohttp.resolver, "DefaultResolver", FakeResolver)
    resolver = image_utils.PublicOnlyResolver()
    with pytest.raises(OSError, match="non-public"):
        asyncio.run(resolver.resolve("mixed.example", 443))
    asyncio.run(resolver.close())


def test_public_url_guard_rejects_numeric_shortcut_hosts():
    assert not image_utils.is_safe_public_image_url("https://127.1/image.jpg")
    assert not image_utils.is_safe_public_image_url("https://2130706433/image.jpg")
