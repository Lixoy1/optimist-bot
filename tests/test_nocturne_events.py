import json
import tempfile
import unittest
from pathlib import Path

from nocturne.core_v2 import (
    CoreKnowledgeAdapter,
    add_event_observation,
    apply_core_schema,
    event_stats,
    format_event_context,
    import_event_catalog,
    upsert_event_template,
)
from nocturne.core_v2.db import connect
from nocturne.core_v2.events import _normalise_temporal
from nocturne.expert.validation import validate_reply


class NocturneEventKnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.conn = connect(self.root / "events.sqlite3")
        apply_core_schema(self.conn)

    def tearDown(self):
        self.conn.close()
        self.temp.cleanup()

    def _catalogue(self):
        return {
            "sources": [{
                "source_id": "src_user_schedule",
                "source_type": "user_report",
                "title": "Пользовательский игровой экран",
                "url_status": "not_applicable",
                "access_status": "not_applicable",
                "retrieved_at": "2026-12-15",
                "notes": "Не является live-проверкой.",
                "metadata": {"official_source": False},
            }, {
                "source_id": "src_community_forecast",
                "source_type": "community_telegram_channel",
                "title": "Игроковый прогноз",
                "url": "https://t.me/example",
                "url_status": "search_snippet_only",
                "access_status": "public",
                "retrieved_at": "2026-12-15",
                "notes": "Неофициальный источник.",
                "metadata": {"official_source": False},
            }],
            "evidence": [{
                "evidence_id": "ev_user_schedule",
                "source_id": "src_user_schedule",
                "captured_at": "2026-12-15",
                "evidence_kind": "user_report",
                "excerpt": "Нижний мир — 12:00 МСК.",
                "review_status": "reviewed",
            }, {
                "evidence_id": "ev_old_forecast",
                "source_id": "src_community_forecast",
                "captured_at": "2026-12-15",
                "published_at": "2026-11-18",
                "evidence_kind": "community_message",
                "excerpt": "Прогноз сообщества на следующий день.",
                "review_status": "reviewed",
            }],
            "events": [{
                "event_id": "underworld",
                "canonical_name": "Нижний мир",
                "event_type": "activity",
                "status": "community",
                "source_id": "src_user_schedule",
                "timezone": "Europe/Moscow",
                "notes": "Время из пользовательского сообщения; перепроверять по клиенту.",
                "aliases": [{"alias_text": "Underworld", "language": "en"}],
                "evidence": [{"evidence_id": "ev_user_schedule", "stance": "supports"}],
                "observations": [{
                    "observation_id": "obs_underworld_time",
                    "observed_at": "2026-12-15",
                    "schedule_kind": "user_report",
                    "status": "observed",
                    "evidence_id": "ev_user_schedule",
                    "details": {
                        "local_start_time": "12:00",
                        "timezone": "Europe/Moscow",
                    },
                }],
            }, {
                "event_id": "talent_growth",
                "canonical_name": "Рост талантов",
                "event_type": "growth_ranking",
                "status": "outdated",
                "source_id": "src_community_forecast",
                "notes": "Архивный прогноз. Не переносить на будущие даты.",
                "evidence": [{"evidence_id": "ev_old_forecast", "stance": "supports"}],
                "observations": [{
                    "observation_id": "obs_old_talent_forecast",
                    "observed_at": "2026-12-15",
                    "starts_at": "2026-11-19",
                    "schedule_kind": "community_forecast",
                    "status": "expired",
                    "evidence_id": "ev_old_forecast",
                    "details": {
                        "publication_date": "2026-11-18",
                        "target_date": "2026-11-19",
                        "note": "Старый прогноз сообщества.",
                    },
                }],
            }],
        }

    def test_import_is_idempotent_and_preserves_provenance(self):
        payload = self._catalogue()
        first = import_event_catalog(self.conn, payload)
        before = event_stats(self.conn)
        second = import_event_catalog(self.conn, payload)
        after = event_stats(self.conn)

        self.assertEqual(first["event_templates_created"], 2)
        self.assertEqual(first["observations_created"], 2)
        self.assertEqual(second["event_templates_unchanged"], 2)
        self.assertEqual(second["observations_unchanged"], 2)
        self.assertEqual(before, after)
        self.assertEqual(after["event_templates"], 2)
        self.assertEqual(after["event_template_versions"], 2)
        self.assertEqual(after["event_observations"], 2)
        self.assertEqual(after["forecast_observations"], 1)

    def test_specific_event_alias_retrieval_shows_user_report_not_official_fact(self):
        import_event_catalog(self.conn, self._catalogue())
        rendered = format_event_context(self.conn, "Во сколько будет Нижний мир?")
        self.assertIn("Нижний мир", rendered)
        self.assertIn("12:00", rendered)
        self.assertIn("user_report / observed", rendered)
        self.assertIn("community", rendered)
        self.assertNotIn("official_announcement", rendered)
        self.assertIn("перепроверять по клиенту", rendered)

    def test_generic_event_query_keeps_old_forecast_expired(self):
        import_event_catalog(self.conn, self._catalogue())
        rendered = format_event_context(self.conn, "Какие игровые события известны?")
        self.assertIn("Рост талантов", rendered)
        self.assertIn("Архивная карточка", rendered)
        self.assertIn("community_forecast / expired", rendered)
        self.assertIn("2026-11-19", rendered)

    def test_adapter_includes_event_context_even_without_entity_match(self):
        import_event_catalog(self.conn, self._catalogue())
        adapter = CoreKnowledgeAdapter(self.conn)
        rendered = adapter.format_context("Когда Нижний мир?")
        self.assertIn("ПРОТОКОЛ ИГРОВОГО ЭКСПЕРТА", rendered)
        self.assertIn("12:00", rendered)

    def test_adapter_returns_exact_event_and_observation_evidence(self):
        import_event_catalog(self.conn, self._catalogue())
        adapter = CoreKnowledgeAdapter(self.conn)
        records = adapter.event_evidence_bundle("Когда Нижний мир?")

        template = next(item for item in records if item["predicate"] == "event_template")
        observation = next(item for item in records if item["predicate"] == "event_schedule_observation")
        self.assertEqual(template["status"], "community")
        self.assertEqual(observation["status"], "user_provided")
        self.assertEqual(observation["value"]["details"]["local_start_time"], "12:00")
        self.assertEqual(observation["evidence"][0]["evidence_id"], "ev_user_schedule")
        self.assertEqual(observation["evidence"][0]["review_status"], "reviewed")

        unqualified = "Нижний мир начинается в 12:00."
        claim = {
            "claim_id": "c1", "text": unqualified, "kind": "numeric",
            "fact_ids": [observation["fact_id"]], "relation_ids": [],
            "calculation_ids": [], "assumptions": [],
        }
        reply = {
            "text": unqualified, "mode": "lookup",
            "used_fact_ids": [observation["fact_id"]],
            "used_relation_ids": [], "used_calculation_ids": [],
            "claims": [claim], "images": [], "confidence_note": "test",
            "chosen_memory_id": None,
        }
        invalid = validate_reply(reply, offered_facts=[observation])
        self.assertFalse(invalid.ok)

        qualified = "По твоим словам, Нижний мир начинается в 12:00."
        claim["text"] = qualified
        reply["text"] = qualified
        accepted = validate_reply(reply, offered_facts=[observation])
        self.assertTrue(accepted.ok, accepted.errors)

    def test_historical_event_observation_stays_outdated_in_expert_bundle(self):
        import_event_catalog(self.conn, self._catalogue())
        records = CoreKnowledgeAdapter(self.conn).event_evidence_bundle(
            "Какие игровые события известны?"
        )
        old = next(
            item for item in records
            if item.get("fact_id") == "event_observation:obs_old_talent_forecast"
        )
        self.assertEqual(old["status"], "outdated")
        self.assertEqual(old["value"]["schedule_kind"], "community_forecast")
        self.assertEqual(old["value"]["observation_status"], "expired")

    def test_template_changes_create_a_new_version(self):
        payload = self._catalogue()
        import_event_catalog(self.conn, payload)
        changed = dict(payload["events"][0])
        changed["rules"] = {"entry": "only after daily reset"}
        result = upsert_event_template(self.conn, changed)
        self.assertEqual(result["version"], 2)
        self.assertEqual(result["change_kind"], "template_changed")
        count = self.conn.execute(
            "SELECT COUNT(*) FROM event_template_versions WHERE event_id='underworld'"
        ).fetchone()[0]
        self.assertEqual(count, 2)

    def test_observation_id_is_immutable(self):
        payload = self._catalogue()
        import_event_catalog(self.conn, payload)
        changed = dict(payload["events"][0]["observations"][0])
        changed["event_id"] = "underworld"
        changed["details"] = {"local_start_time": "13:00", "timezone": "Europe/Moscow"}
        with self.assertRaisesRegex(ValueError, "immutable"):
            add_event_observation(self.conn, changed)

    def test_community_forecast_cannot_be_marked_as_observed(self):
        payload = self._catalogue()
        import_event_catalog(self.conn, payload)
        invalid = {
            "observation_id": "obs_bad_forecast",
            "event_id": "talent_growth",
            "observed_at": "2026-12-15",
            "schedule_kind": "community_forecast",
            "status": "observed",
            "evidence_id": "ev_old_forecast",
        }
        with self.assertRaisesRegex(ValueError, "must use one of"):
            add_event_observation(self.conn, invalid)

    def test_event_requires_evidence(self):
        event = dict(self._catalogue()["events"][0])
        event["evidence"] = []
        from nocturne.core_v2.fact_store import register_source
        register_source(self.conn, self._catalogue()["sources"][0])
        with self.assertRaisesRegex(ValueError, "requires at least one evidence"):
            upsert_event_template(self.conn, event)

    def test_date_precision_is_preserved_and_naive_datetimes_are_rejected(self):
        self.assertEqual(_normalise_temporal("2026-11-19", "starts_at"), "2026-11-19")
        self.assertEqual(
            _normalise_temporal("2026-11-19T15:00:00+03:00", "starts_at"),
            "2026-11-19T12:00:00Z",
        )
        with self.assertRaisesRegex(ValueError, "timezone offset"):
            _normalise_temporal("2026-11-19T15:00:00", "starts_at")

    def test_repository_event_catalogue_keeps_schedules_and_historical_forecasts_separate(self):
        repo_data = Path(__file__).resolve().parents[1] / "nocturne" / "data" / "events.json"
        payload = json.loads(repo_data.read_text(encoding="utf-8"))
        import_event_catalog(self.conn, payload)
        stats = event_stats(self.conn)
        self.assertEqual(stats["event_templates"], 13)
        self.assertEqual(stats["event_observations"], 13)
        self.assertEqual(stats["forecast_observations"], 11)
        rows = self.conn.execute(
            """SELECT t.status AS template_status,
                      o.schedule_kind,
                      o.status AS observation_status
               FROM event_templates t JOIN event_observations o USING(event_id)"""
        ).fetchall()
        self.assertEqual(
            sum(1 for row in rows if row["schedule_kind"] == "user_report" and row["observation_status"] == "observed"),
            2,
        )
        self.assertEqual(
            sum(1 for row in rows if row["schedule_kind"] == "community_forecast" and row["observation_status"] == "expired"),
            11,
        )
        current_confirmed = self.conn.execute(
            "SELECT COUNT(*) FROM event_templates WHERE status IN ('official','confirmed')"
        ).fetchone()[0]
        self.assertEqual(current_confirmed, 0)
