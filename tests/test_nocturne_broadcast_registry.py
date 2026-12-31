import tempfile
import unittest
from pathlib import Path

from nocturne.store import SQLiteStore


class BroadcastRecipientRegistryTests(unittest.TestCase):
    def make_store(self, temp):
        return SQLiteStore(Path(temp) / "nocturne.sqlite3")

    def test_seed_includes_existing_private_users_and_active_groups_only(self):
        with tempfile.TemporaryDirectory() as temp:
            store=self.make_store(temp)
            store.record_usage_event("private_message_received",{
                "chat_type":"private","user_ref":"0123456789abcdef",
                "telegram_user_id":70001,"telegram_username":"moon_user",
            })
            store.record_usage_event("group_membership",{
                "chat_type":"supergroup","chat_id":-10070001,"chat_title":"A red moon",
                "action":"added","new_status":"member",
            })
            store.record_usage_event("group_membership",{
                "chat_type":"group","chat_id":-70002,"chat_title":"Old coven",
                "action":"removed","new_status":"left",
            })
            seeded=store.seed_broadcast_recipients_from_existing_registry()
            self.assertEqual(seeded,{"private":1,"groups":2})
            rows=store.connection.execute(
                "SELECT chat_id,chat_type,active FROM broadcast_recipients ORDER BY chat_id"
            ).fetchall()
            self.assertEqual(
                [(r["chat_id"],r["chat_type"],r["active"]) for r in rows],
                [(-10070001,"supergroup",1),(-70002,"group",0),(70001,"private",1)],
            )
            store.close()

    def test_membership_reactivates_and_deactivates_a_group(self):
        with tempfile.TemporaryDirectory() as temp:
            store=self.make_store(temp)
            store.register_broadcast_recipient(-10070123,"supergroup",source="my_chat_member")
            store.register_broadcast_recipient(
                -10070123,"supergroup",active=False,source="my_chat_member",
                inactive_reason="bot_removed",
            )
            row=store.connection.execute(
                "SELECT active,inactive_reason FROM broadcast_recipients WHERE chat_id=?",
                (-10070123,),
            ).fetchone()
            self.assertEqual((row["active"],row["inactive_reason"]),(0,"bot_removed"))
            store.register_broadcast_recipient(-10070123,"supergroup",source="my_chat_member")
            row=store.connection.execute(
                "SELECT active,inactive_reason FROM broadcast_recipients WHERE chat_id=?",
                (-10070123,),
            ).fetchone()
            self.assertEqual((row["active"],row["inactive_reason"]),(1,None))
            store.close()

    def test_campaign_snapshot_is_frozen_and_per_chat_delivery_is_resumable(self):
        with tempfile.TemporaryDirectory() as temp:
            store=self.make_store(temp)
            store.register_broadcast_recipient(70011,"private",source="private_start")
            store.register_broadcast_recipient(-10070011,"supergroup",source="my_chat_member")
            self.assertTrue(store.seed_new_year_broadcast_campaign("new-year-test",123.0))
            self.assertEqual(store.prepare_broadcast_campaign_targets("new-year-test"),2)
            self.assertEqual(store.prepare_broadcast_campaign_targets("new-year-test"),0)
            store.register_broadcast_recipient(70012,"private",source="private_start")
            self.assertEqual(store.prepare_broadcast_campaign_targets("new-year-test"),0)
            rows=store.list_due_broadcast_deliveries("new-year-test",now=9999999999)
            self.assertEqual({r["chat_id"] for r in rows},{70011,-10070011})
            store.mark_broadcast_photo_sent("new-year-test",70011)
            rows=store.list_due_broadcast_deliveries("new-year-test",now=9999999999)
            self.assertEqual(next(r for r in rows if r["chat_id"]==70011)["status"],"photo_sent")
            store.mark_broadcast_delivery_complete("new-year-test",70011)
            self.assertEqual(
                store.get_broadcast_delivery_summary("new-year-test"),
                {"total":2,"pending":1,"photo_sent":0,"complete":1,"failed":0},
            )
            store.close()

    def test_retry_keeps_part_progress_without_resetting_photo_state(self):
        with tempfile.TemporaryDirectory() as temp:
            store=self.make_store(temp)
            store.register_broadcast_recipient(70021,"private",source="private_start")
            store.seed_new_year_broadcast_campaign("new-year-test",123.0)
            store.prepare_broadcast_campaign_targets("new-year-test")
            store.mark_broadcast_photo_sent("new-year-test",70021)
            store.retry_broadcast_delivery(
                "new-year-test",70021,retry_after=9999999999,error="temporary network issue"
            )
            self.assertEqual(store.list_due_broadcast_deliveries("new-year-test",now=1),[])
            rows=store.list_due_broadcast_deliveries("new-year-test",now=9999999999)
            self.assertEqual(rows[0]["status"],"photo_sent")
            self.assertEqual(rows[0]["attempts"],1)
            store.close()


    def test_photo_to_text_delay_survives_a_process_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            store=self.make_store(temp)
            chat_id=70031
            store.register_broadcast_recipient(chat_id,"private",source="private_start")
            store.seed_new_year_broadcast_campaign("new-year-test",123.0)
            store.prepare_broadcast_campaign_targets("new-year-test")

            store.mark_broadcast_photo_sent(
                "new-year-test",chat_id,next_part_delay=1.1
            )
            row=store.connection.execute(
                "SELECT photo_sent_at,retry_after FROM broadcast_deliveries "
                "WHERE campaign_key=? AND chat_id=?",
                ("new-year-test",chat_id),
            ).fetchone()
            self.assertAlmostEqual(row["retry_after"]-row["photo_sent_at"],1.1,places=3)

            # A restarted worker must not send the text during the persisted cooldown.
            self.assertEqual(
                store.list_due_broadcast_deliveries(
                    "new-year-test",now=row["photo_sent_at"]+1.0
                ),
                [],
            )
            due=store.list_due_broadcast_deliveries(
                "new-year-test",now=row["retry_after"]+0.001
            )
            self.assertEqual(len(due),1)
            self.assertEqual(due[0]["status"],"photo_sent")
            store.close()


if __name__=="__main__":
    unittest.main()
