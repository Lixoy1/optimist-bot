import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from nocturne.knowledge import GameKnowledge
from nocturne.store import SQLiteStore


class InventoryCatalogueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = self.root / "data"
        self.assets = self.root / "assets"
        self.data.mkdir()
        self.assets.mkdir()
        (self.data / "items.json").write_text(json.dumps([
            {
                "id": 3140,
                "name": "BOOK_STRENGTH_100",
                "category": "book",
                "tags": ["for_warden", "strength"],
                "icon_path": "items/3140.test.webp",
            },
            {
                "id": 3028,
                "name": "TALENT_EXP_50",
                "category": "talent",
                "tags": ["for_warden", "talent_exp"],
                "icon_path": "items/3028.test.webp",
            },
            {
                "id": 4176,
                "name": "TALENT_STARS_2",
                "category": "talent",
                "tags": ["for_warden", "talent_stars"],
                "icon_path": "items/4176.test.webp",
            },
            {
                "id": 4002,
                "name": "DONATION_AWARD",
                "category": "guild_exp",
                "tags": ["for_guild", "donation_award"],
                "icon_path": "items/4002.test.webp",
            },
            {
                "id": 4155,
                "name": "DUSK_RING",
                "category": "clothes",
                "tags": ["for_warden", "ring"],
                "icon_path": "items/4155.test.webp",
            },
            {
                "id": 4421,
                "name": "SKIN_SATIN",
                "category": "skin",
                "tags": ["for_warden", "skin_a"],
                "icon_path": "items/4421.test.webp",
            },
            {
                "id": 4211,
                "name": "INTIMACY_1",
                "category": "intimacy",
                "tags": ["for_lover"],
                "icon_path": "items/4211.test.webp",
            },
            {
                "id": 4221,
                "name": "ATTRACTION_1",
                "category": "attraction",
                "tags": ["for_lover"],
                "icon_path": "items/4221.test.webp",
            },
            {
                "id": 4402,
                "name": "MACABRIAN_COIN",
                "category": "coins",
                "tags": ["for_warden"],
                "icon_path": "items/4402.test.webp",
            },
            {
                "id": 4603,
                "name": "LEAGUE_PASS_NOVICE",
                "category": "league",
                "tags": [],
                "icon_path": "items/4603.test.webp",
            },
        ], ensure_ascii=False), encoding="utf-8")
        (self.data / "wardens.json").write_text(json.dumps([
            {"id": 9001, "name": "POE", "name_ru": "По", "attributes": ["strength"]}
        ], ensure_ascii=False), encoding="utf-8")
        (self.data / "names_ru.json").write_text(json.dumps({
            "item": {
                "BOOK_STRENGTH_100": "Книга Силы (100)",
                "TALENT_EXP_50": "Свиток опыта талантов (50)",
                "TALENT_STARS_2": "Свиток таланта 2★",
                "DONATION_AWARD": "Малое вложение гильдии (200)",
                "DUSK_RING": "Кольцо Сумерек",
                "SKIN_SATIN": "Атлас (Ткань обликов A)",
                "INTIMACY_1": "Подарок близости (+1)",
                "ATTRACTION_1": "Подарок влечения (+1)",
                "MACABRIAN_COIN": "Макабрическая монета",
                "LEAGUE_PASS_NOVICE": "Пропуск лиги (Новичок)",
            },
            "warden": {"POE": "По"}
        }, ensure_ascii=False), encoding="utf-8")
        self.store = SQLiteStore(self.root / "inventory.sqlite3")
        self.knowledge = GameKnowledge(self.data, self.assets, self.store)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_book_and_scroll_lists_are_filterable_and_localized(self):
        books = self.knowledge.list_items({"book"})
        scrolls = self.knowledge.list_items({"talent"})
        self.assertEqual(len(books), 1)
        self.assertEqual(len(scrolls), 2)
        self.assertEqual(self.knowledge._display_name("items", books[0]), "Книга Силы (100)")

    def test_item_lookup_and_card_explain_known_book_and_scroll_types(self):
        book = self.knowledge.find_entity("items", "Книга Силы (100)")
        exp_scroll = self.knowledge.find_entity("items", "Свиток опыта талантов (50)")
        star_scroll = self.knowledge.find_entity("items", "Свиток таланта 2★")

        self.assertIsNotNone(book)
        self.assertIsNotNone(exp_scroll)
        self.assertIsNotNone(star_scroll)
        self.assertIn("Книги", self.knowledge.character_card("items", book))
        self.assertIn("книга атрибута", self.knowledge.character_card("items", book))
        self.assertIn("свиток опыта талантов", self.knowledge.character_card("items", exp_scroll))
        self.assertIn("звёздностью таланта", self.knowledge.character_card("items", star_scroll))
        self.assertIn("иконка предмета", self.knowledge.character_card("items", book).casefold())

    def test_inventory_visual_reference_names_ids_and_disclaims_player_inventory(self):
        context = self.knowledge.item_visual_reference_context()
        self.assertIn("ID 3140", context)
        self.assertIn("Книга Силы (100)", context)
        self.assertIn("ID 3028", context)
        self.assertIn("Свиток опыта талантов (50)", context)
        self.assertIn("не инвентарь игрока", context)
        self.assertIn("не выводи количество", context)

    def test_visual_catalogue_preserves_legacy_default_for_uncaptioned_screenshots(self):
        context = self.knowledge.item_visual_reference_context()
        self.assertIn("ID 3140", context)
        self.assertIn("ID 3028", context)
        self.assertNotIn("ID 4002", context)

    def test_visual_catalogue_uses_caption_to_select_guild_items(self):
        context = self.knowledge.item_visual_reference_context("Посмотри экран гильдии и капитал")
        self.assertIn("ID 4002", context)
        self.assertIn("Материалы гильдии", context)
        self.assertNotIn("ID 3140", context)

    def test_visual_catalogue_can_expand_to_all_bag_categories(self):
        context = self.knowledge.item_visual_reference_context("Посмотри мою сумку")
        for item_id in (3140, 3028, 4002, 4155, 4421, 4211, 4221, 4402, 4603):
            with self.subTest(item_id=item_id):
                self.assertIn(f"ID {item_id}", context)
        self.assertIn("не инвентарь игрока", context)
        self.assertNotIn("не делай вывод", context.casefold())

    def test_visual_catalogue_prioritizes_explicit_item_id_and_respects_budget(self):
        context = self.knowledge.item_visual_reference_context("Посмотри предмет 4603 в сумке", max_items=2)
        item_lines = [line for line in context.splitlines() if line.startswith("- ID ")]
        self.assertEqual(len(item_lines), 2)
        self.assertIn("ID 4603", item_lines[0])

    def test_visual_catalogue_keeps_known_treasury_artifacts_out_of_bag(self):
        artifact_names = (
            "Кулак ярости",
            "Каменный цветок",
            "Жемчужина мудрости",
            "Цветок Синистрии",
            "Зов свободы",
            "Изумрудный змей",
            "Сапфировый лотос",
            "Вещий изумруд",
        )
        for name in artifact_names:
            with self.subTest(artifact=name):
                context = self.knowledge.item_visual_reference_context(name)
                self.assertIn("ограничение справочника", context.casefold())
                self.assertNotIn("ID 3140", context)

    def test_visual_catalogue_does_not_inject_bag_items_into_arena_screens(self):
        context = self.knowledge.item_visual_reference_context("Посмотри экран Арены")
        self.assertIn("не подмешивай книги", context)
        self.assertNotIn("ID 3140", context)

    def test_visual_catalogue_keeps_treasury_exhibits_separate_from_bag_items(self):
        context = self.knowledge.item_visual_reference_context("Скриншот Сокровищницы")
        self.assertIn("отдельной коллекционной системе", context)
        self.assertIn("не сопоставляй экспонаты", context.casefold())
        self.assertNotIn("ID 3140", context)

    def test_natural_text_resolves_item_names_and_numeric_ids(self):
        named = self.knowledge.find_entities_in_text("Сколько даёт Книга Силы (100)?")
        by_id = self.knowledge.find_entities_in_text("Что за предмет 4176?")
        self.assertEqual([(kind, row["id"]) for kind, row in named], [("items", 3140)])
        self.assertEqual([(kind, row["id"]) for kind, row in by_id], [("items", 4176)])


    def test_short_warden_name_does_not_match_common_preposition(self):
        fishing_query = "По рыбалке какие награды и сундуки?"
        self.assertEqual(self.knowledge.find_entities_in_text(fishing_query), [])
        self.assertEqual(self.knowledge.format_entity_context(fishing_query), "")

    def test_short_warden_name_requires_explicit_entity_context(self):
        matches = self.knowledge.find_entities_in_text("Смотритель По")
        self.assertEqual([(kind, row["id"]) for kind, row in matches], [("wardens", 9001)])
        context = self.knowledge.format_entity_context("Смотритель По")
        self.assertIn("POE", context)
        self.assertNotIn("архивного снимка калькулятора", context)
        self.assertNotIn("Источник каталога", context)

    def test_guild_slang_expands_and_routes_to_guild_guides(self):
        query = "Что по Ги?"
        self.assertEqual(self.knowledge._guide_intent(query), "guild")
        expanded = self.knowledge._expanded_guide_tokens(query)
        self.assertIn("guild", expanded)
        self.assertTrue(any(token.startswith("гильд") for token in expanded))

    def test_attack_roster_question_routes_to_arena_guides(self):
        query = "Какие связки Смотрителей лучше для атаки?"
        self.assertEqual(self.knowledge._guide_intent(query), "arena")
        expanded = self.knowledge._expanded_guide_tokens(query)
        self.assertTrue(any(token.startswith("атак") for token in expanded))
        self.assertTrue(any(token.startswith("смотрител") for token in expanded))



class EntityImageDeliveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = self.root / "data"
        self.assets = self.root / "assets"
        self.data.mkdir()
        self.assets.mkdir()
        self.store = SQLiteStore(self.root / "images.sqlite3")
        self.knowledge = GameKnowledge(self.data, self.assets, self.store)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    async def test_local_item_warden_and_lover_webp_assets_are_cached_as_jpeg(self):
        cases = (
            ("items", {"id": 3140, "name": "BOOK", "icon_path": "items/3140.test.webp"}, "male"),
            ("wardens", {"id": 10350, "name": "CARMILLA", "icon_path": "wardens/10350.test.webp"}, "male"),
            (
                "lovers",
                {
                    "name": "MICHAEL",
                    "icon_path_male": "lovers/michael-male.test.webp",
                    "icon_path_female": "lovers/michael-female.test.webp",
                },
                "female",
            ),
        )
        for kind, entity, gender in cases:
            relative = (
                entity["icon_path_female"]
                if kind == "lovers" and gender == "female"
                else entity["icon_path"]
                if kind != "lovers"
                else entity["icon_path_male"]
            )
            source = self.assets / relative
            source.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGBA", (64, 64), (120, 40, 180, 255)).save(source, format="WEBP")

            with self.subTest(kind=kind, gender=gender):
                result = await self.knowledge.ensure_image(kind, entity, gender=gender)
                self.assertIsNotNone(result)
                self.assertEqual(result.suffix, ".jpg")
                self.assertTrue(result.is_file())
                with Image.open(result) as normalized:
                    self.assertEqual(normalized.format, "JPEG")
                    self.assertEqual(normalized.size, (64, 64))

    async def test_unsafe_image_path_is_rejected_without_fetching(self):
        result = await self.knowledge.ensure_image(
            "items",
            {"id": 9999, "name": "unsafe", "icon_path": "../private/secret.webp"},
        )
        self.assertIsNone(result)

if __name__ == "__main__":
    unittest.main()
