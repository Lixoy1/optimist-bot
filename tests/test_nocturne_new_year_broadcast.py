from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from nocturne.new_year_broadcast import (
    CAMPAIGN_KEY,
    SCHEDULED_AT_UTC,
    run_new_year_2027_broadcast,
)


class NewYearBroadcastPreflightTests(unittest.IsolatedAsyncioTestCase):
    async def test_static_greeting_is_loaded_from_release_code_not_runtime_data(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            assets = root / "assets"
            assets.mkdir()
            # The preflight validates the PNG signature and size before sending.
            png_signature = bytes((137, 80, 78, 71, 13, 10, 26, 10))
            (assets / "a_cinematic_highly_detailed_dark_fantasy_new_year.png").write_bytes(
                png_signature + b"test-image"
            )
            broadcasts = root / "broadcasts"
            broadcasts.mkdir()
            greeting_path = broadcasts / "new-year-2027.html"
            greeting_path.write_text("<b>С Новым 2027 годом!</b>", encoding="utf-8")

            store = Mock()
            store.get_broadcast_campaign.return_value = {"status": "completed"}
            logger = Mock()

            with patch("nocturne.new_year_broadcast.__file__", str(root / "new_year_broadcast.py")):
                await run_new_year_2027_broadcast(Mock(), store, logger)

            store.seed_new_year_broadcast_campaign.assert_called_once_with(
                CAMPAIGN_KEY, SCHEDULED_AT_UTC
            )
            logger.error.assert_not_called()


if __name__ == "__main__":
    unittest.main()
