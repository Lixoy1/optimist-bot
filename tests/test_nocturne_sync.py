import time
import unittest
from unittest.mock import AsyncMock, patch

from nocturne.sync import FetchResult, GuideSyncEngine


class GuideSyncTests(unittest.TestCase):
    def test_url_allowlist_rejects_non_https_and_unknown_hosts(self):
        self.assertTrue(
            GuideSyncEngine._allowed_url("https://gameofvampires.com/en/reviews/")
        )
        self.assertTrue(
            GuideSyncEngine._allowed_url(
                "https://gameofvampirestwilightsun.fandom.com/wiki/Lovers"
            )
        )
        self.assertFalse(GuideSyncEngine._allowed_url("http://gameofvampires.com/"))
        self.assertFalse(GuideSyncEngine._allowed_url("https://evil.example/"))
        self.assertFalse(
            GuideSyncEngine._allowed_url("https://gameofvampires.com.evil.example/")
        )
        self.assertFalse(
            GuideSyncEngine._allowed_url("https://user:pass@gameofvampires.com/")
        )

    def test_robots_parser_blocks_disallowed_paths(self):
        parser = GuideSyncEngine._robots_parser(
            """User-agent: *
Disallow: /private""",
            "https://gameofvampires.com/robots.txt",
        )
        self.assertFalse(
            parser.can_fetch(
                "NOCTURNE-Guide-Sync",
                "https://gameofvampires.com/private/guide",
            )
        )
        self.assertTrue(
            parser.can_fetch(
                "NOCTURNE-Guide-Sync",
                "https://gameofvampires.com/public/guide",
            )
        )

    def test_extracts_page_title_visible_text_and_publication_date(self):
        html = """
        <html>
          <head>
            <title>Old title</title>
            <meta property="og:title" content="Winter Event Guide">
            <meta property="article:published_time" content="2026-12-01T10:00:00Z">
            <script>ignoreThisTrackingPayload()</script>
          </head>
          <body>
            <nav>Navigation should not be indexed</nav>
            <main>
              <h1>Winter event</h1>
              <p>Collect tokens and exchange them in the event shop.</p>
              <p>Complete daily missions to obtain rewards and progress.</p>
            </main>
          </body>
        </html>
        """
        title, body, published = GuideSyncEngine._extract_html(html)
        self.assertEqual(title, "Winter Event Guide")
        self.assertIn("Collect tokens", body)
        self.assertNotIn("ignoreThisTrackingPayload", body)
        self.assertNotIn("Navigation should not be indexed", body)
        self.assertEqual(published, "2026-12-01T10:00:00Z")

    def test_enabled_registry_sources_use_allowlisted_https_hosts(self):
        import json
        from pathlib import Path

        registry = json.loads(
            Path("nocturne/data/sources.json").read_text(encoding="utf-8")
        )
        sources = registry["sources"]
        engine = GuideSyncEngine(store=None, sources=sources)

        self.assertGreaterEqual(len(engine.sources), 15)
        for source in engine.sources:
            with self.subTest(source=source["id"]):
                self.assertTrue(GuideSyncEngine._allowed_url(source["url"]))


    def test_sync_policy_must_allow_admin_approval_staging(self):
        sources = [
            {
                "id": "staged",
                "sync_enabled": True,
                "sync_policy": "stage_for_admin_approval",
                "url": "https://gameofvampires.com/a",
            },
            {
                "id": "manual",
                "sync_enabled": True,
                "sync_policy": "manual_review",
                "url": "https://gameofvampires.com/b",
            },
            {
                "id": "unknown-policy",
                "sync_enabled": True,
                "sync_policy": "automatic_publish",
                "url": "https://gameofvampires.com/c",
            },
            {
                "id": "legacy",
                "sync_enabled": True,
                "url": "https://gameofvampires.com/d",
            },
        ]
        engine = GuideSyncEngine(store=None, sources=sources)
        self.assertEqual(
            [item["id"] for item in engine.sources],
            ["staged", "legacy"],
        )
        self.assertEqual(
            engine.policy_blocked_sources,
            ["manual", "unknown-policy"],
        )

    def test_only_explicitly_enabled_sources_are_polled(self):
        sources = [
            {"id": "enabled", "sync_enabled": True, "url": "https://gameofvampires.com/a"},
            {"id": "disabled", "sync_enabled": False, "url": "https://gameofvampires.com/b"},
        ]
        engine = GuideSyncEngine(store=None, sources=sources)
        self.assertEqual([item["id"] for item in engine.sources], ["enabled"])


class _FakeStream:
    def __init__(self, body=b""):
        self.body = body

    async def read(self, size=-1):
        return self.body if size < 0 else self.body[:size]

    async def iter_chunked(self, size):
        for offset in range(0, len(self.body), size):
            yield self.body[offset:offset + size]


class _FakeResponse:
    def __init__(self, status, url, headers=None, body=b""):
        self.status = status
        self.url = url
        self.headers = headers or {}
        self.content = _FakeStream(body)
        self.content_length = len(body)
        self.charset = "utf-8"

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class _FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if not self.responses:
            raise AssertionError(f"Unexpected request: {url}")
        return self.responses.pop(0)


class _FakeSyncStore:
    def get_sync_source_state(self, source_id):
        return {}


class RedirectSecurityTests(unittest.IsolatedAsyncioTestCase):
    async def test_robots_redirect_to_untrusted_host_is_blocked_before_following(self):
        session = _FakeSession([
            _FakeResponse(
                302,
                "https://gameofvampires.com/robots.txt",
                {"Location": "http://127.0.0.1/robots.txt"},
            )
        ])
        engine = GuideSyncEngine(store=None, sources=[])

        allowed, error = await engine._robots_allowed(
            "https://gameofvampires.com/guide",
            session,
        )

        self.assertFalse(allowed)
        self.assertIn("outside", error)
        self.assertEqual(len(session.calls), 1)
        self.assertFalse(session.calls[0][1]["allow_redirects"])

    async def test_source_redirect_to_untrusted_host_is_blocked_before_following(self):
        session = _FakeSession([
            _FakeResponse(404, "https://gameofvampires.com/robots.txt"),
            _FakeResponse(
                302,
                "https://gameofvampires.com/guide",
                {"Location": "http://127.0.0.1/admin"},
            ),
        ])
        engine = GuideSyncEngine(store=_FakeSyncStore(), sources=[])

        result = await engine._fetch(
            {"id": "guide", "url": "https://gameofvampires.com/guide"},
            session,
        )

        self.assertEqual(result.status, "blocked")
        self.assertEqual(len(session.calls), 2)
        self.assertTrue(all(not call[1]["allow_redirects"] for call in session.calls))
        self.assertNotIn("http://127.0.0.1/admin", [call[0] for call in session.calls])

    async def test_allowlisted_cross_host_redirect_checks_destination_robots(self):
        destination = "https://www.ranzo.ru/guide"
        body = ("A useful community guide with practical game information. " * 8).encode()
        session = _FakeSession([
            _FakeResponse(404, "https://gameofvampires.com/robots.txt"),
            _FakeResponse(
                302,
                "https://gameofvampires.com/guide",
                {"Location": destination},
            ),
            _FakeResponse(404, "https://www.ranzo.ru/robots.txt"),
            _FakeResponse(
                200,
                destination,
                {"Content-Type": "text/plain", "ETag": '"v1"'},
                body,
            ),
        ])
        engine = GuideSyncEngine(store=_FakeSyncStore(), sources=[])

        result = await engine._fetch(
            {"id": "guide", "url": "https://gameofvampires.com/guide", "title": "Community guide"},
            session,
        )

        self.assertEqual(result.status, "changed")
        self.assertEqual(result.final_url, destination)
        self.assertIn("useful community guide", result.body)
        self.assertEqual(len(session.calls), 4)
        self.assertTrue(all(not call[1]["allow_redirects"] for call in session.calls))

class _FakeSessionContext:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class _FakeRetryStore:
    def __init__(self, state):
        self.state = dict(state)
        self.updates = []

    def get_sync_source_state(self, source_id):
        return dict(self.state)

    def update_sync_source_state(self, source_id, url, **kwargs):
        self.updates.append((source_id, url, kwargs))
        self.state["last_checked_at"] = kwargs.get("checked_at")
        self.state["last_status"] = kwargs.get("status")
        self.state["last_error"] = kwargs.get("error")


class SyncRetryPolicyTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_sources_retry_within_six_hours_not_full_source_interval(self):
        for age_hours, expected_calls, expected_skips in (
            (2, 0, 1),
            (7, 1, 0),
        ):
            with self.subTest(age_hours=age_hours):
                store = _FakeRetryStore({
                    "last_checked_at": time.time() - age_hours * 3600,
                    "last_status": "error",
                    "last_error": "timeout",
                })
                engine = GuideSyncEngine(
                    store=store,
                    sources=[{
                        "id": "slow-source",
                        "url": "https://gameofvampires.com/guide",
                        "sync_enabled": True,
                        "sync_interval_hours": 72,
                    }],
                )
                engine._fetch = AsyncMock(return_value=FetchResult(status="unchanged"))
                with patch(
                    "nocturne.sync.aiohttp.ClientSession",
                    return_value=_FakeSessionContext(),
                ):
                    with patch("nocturne.sync.asyncio.sleep", new=AsyncMock()):
                        summary = await engine.check_all()

                self.assertEqual(engine._fetch.await_count, expected_calls)
                self.assertEqual(summary["skipped"], expected_skips)
                if expected_calls:
                    self.assertEqual(summary["unchanged"], 1)
                    self.assertEqual(store.state["last_status"], "unchanged")

if __name__ == "__main__":
    unittest.main()
