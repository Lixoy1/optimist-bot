import unittest

from nocturne.sync import GuideSyncEngine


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

    def test_only_explicitly_enabled_sources_are_polled(self):
        sources = [
            {"id": "enabled", "sync_enabled": True, "url": "https://gameofvampires.com/a"},
            {"id": "disabled", "sync_enabled": False, "url": "https://gameofvampires.com/b"},
        ]
        engine = GuideSyncEngine(store=None, sources=sources)
        self.assertEqual([item["id"] for item in engine.sources], ["enabled"])


if __name__ == "__main__":
    unittest.main()
