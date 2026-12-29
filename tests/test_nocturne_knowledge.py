import json
import shutil
import tempfile
import unittest
from pathlib import Path

from nocturne.knowledge import GameKnowledge
from nocturne.store import SQLiteStore


class KnowledgeTests(unittest.TestCase):
    def test_find_and_render_warden(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            (data / "wardens.json").write_text(json.dumps([{
                "id": 10010,
                "name": "LORENZO",
                "attributes": ["intellect"],
                "talents": [{"attribute": "intellect", "stars": 4}],
                "lover": {"name": "MICHAEL"},
                "skins": []
            }]), encoding="utf-8")
            (data / "aliases_ru.json").write_text(
                json.dumps({"wardens": {"LORENZO": ["Лоренцо"]}}, ensure_ascii=False),
                encoding="utf-8"
            )
            store = SQLiteStore(root / "test.sqlite3")
            knowledge = GameKnowledge(data, assets, store)
            entity = knowledge.find_entity("wardens", "Лоренцо")
            self.assertIsNotNone(entity)
            card = knowledge.character_card("wardens", entity)
            self.assertIn("Лоренцо", card)
            self.assertIn("Интеллект", card)
            store.close()

    def test_talent_totals_show_individual_star_breakdown(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            (data / "wardens.json").write_text(json.dumps([{
                "id": 10350,
                "name": "CARMILLA",
                "attributes": ["allure", "intellect", "spirit", "strength"],
                "talents": [
                    {"attribute": attribute, "stars": stars}
                    for attribute in ("strength", "allure", "intellect", "spirit")
                    for stars in (3, 1)
                ],
                "skins": []
            }]), encoding="utf-8")
            (data / "names_ru.json").write_text(
                json.dumps({"warden": {"CARMILLA": "Кармилла"}}, ensure_ascii=False),
                encoding="utf-8"
            )
            store = SQLiteStore(root / "test.sqlite3")
            knowledge = GameKnowledge(data, assets, store)
            entity = knowledge.find_entity("wardens", "Кармилла")
            card = knowledge.character_card("wardens", entity)

            self.assertIn("3★ + 1★ = 4★ суммарно", card)
            self.assertEqual(card.count("4★ суммарно"), 4)
            store.close()

    def test_natural_context_finds_localized_character(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            (data / "wardens.json").write_text(json.dumps([{
                "id": 10010,
                "name": "LORENZO",
                "attributes": ["intellect"],
                "talents": [{"attribute": "intellect", "stars": 4}],
                "lover": {"name": "MICHAEL"},
                "skins": []
            }]), encoding="utf-8")
            (data / "names_ru.json").write_text(
                json.dumps({"warden": {"LORENZO": "Лоренцо"}}, ensure_ascii=False),
                encoding="utf-8"
            )
            store = SQLiteStore(root / "test.sqlite3")
            knowledge = GameKnowledge(data, assets, store)
            context = knowledge.format_entity_context("Стоит ли качать Лоренцо?")
            self.assertIn("Лоренцо", context)
            self.assertIn("Интеллект", context)
            store.close()

    def test_russian_declension_resolves_warden_in_card_and_dialogue(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            (data / "wardens.json").write_text(json.dumps([{
                "id": 10350,
                "name": "CARMILLA",
                "attributes": ["strength"],
                "talents": [{"attribute": "strength", "stars": 4}],
                "skins": []
            }]), encoding="utf-8")
            (data / "names_ru.json").write_text(
                json.dumps({"warden": {"CARMILLA": "Кармилла"}}, ensure_ascii=False),
                encoding="utf-8"
            )
            store = SQLiteStore(root / "test.sqlite3")
            knowledge = GameKnowledge(data, assets, store)

            entity = knowledge.find_entity("wardens", "Кармиллу")
            matches = knowledge.find_entities_in_text("Стоит ли прокачивать Кармиллу?")

            self.assertIsNotNone(entity)
            self.assertEqual(entity["id"], 10350)
            self.assertEqual([(kind, row["id"]) for kind, row in matches], [("wardens", 10350)])
            store.close()

    def test_guide_search_skips_generic_screenshot_and_unrelated_materials(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            (data / "wardens.json").write_text(json.dumps([{
                "id": 10350, "name": "CARMILLA", "attributes": ["strength"]
            }]), encoding="utf-8")
            (data / "names_ru.json").write_text(
                json.dumps({"warden": {"CARMILLA": "Кармилла"}}, ensure_ascii=False),
                encoding="utf-8"
            )
            store = SQLiteStore(root / "test.sqlite3")
            store.index_document(
                "warden-priorities",
                "# Стратегия развития Смотрителей для новичка\n"
                "Не распределяй редкие ресурсы равномерно. Выбери приоритетных Смотрителей "
                "и проверь их атрибуты и таланты.",
                "strategy/warden-priorities.md",
                "guide",
            )
            store.index_document(
                "daily-tasks",
                "# Ежедневные задания и очки активности\n"
                "Ежедневные задания дают престиж и награды за активности.",
                "mechanics/daily-tasks.md",
                "guide",
            )
            store.index_document(
                "lovers-intimacy-attraction",
                "# Партнёры: Близость и Влечение\n"
                "Близость и Влечение повышают уровни Кровных уз.",
                "mechanics/lovers-intimacy-attraction.md",
                "guide",
            )
            knowledge = GameKnowledge(data, assets, store)

            screenshot_docs = knowledge.search_guides(
                "Посмотри на скриншот игры, определи, что на нём показано, и объясни важные детали."
            )
            profile_docs = knowledge.search_guides("Профиль Optimist, господство 71.92M")
            warden_docs = knowledge.search_guides("Как качать Кармиллу?")

            self.assertEqual(screenshot_docs, [])
            self.assertEqual(profile_docs, [])
            self.assertEqual([doc["title"] for doc in warden_docs], ["warden-priorities"])
            store.close()

    def test_ingest_guides_indexes_bundled_historical_community_material(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            guides = root / "guides"
            data.mkdir()
            assets.mkdir()
            (guides / "community").mkdir(parents=True)
            (guides / "community" / "historical.md").write_text(
                "# Historical guide\n"
                "Trust: low. Community strategy from an older article. "
                "The author discusses talent scrolls and 33 percent chances.",
                encoding="utf-8",
            )
            store = SQLiteStore(root / "test.sqlite3")
            knowledge = GameKnowledge(data, assets, store)

            count = knowledge.ingest_guides(guides)
            docs = store.search_documents("talent scrolls 33 percent")
            self.assertEqual(count, 1)
            self.assertEqual(len(docs), 1)
            self.assertIn("Trust: low", docs[0]["body"])
            self.assertEqual(docs[0]["source"], "community/historical.md")
            store.close()

    def test_ranking_forecast_query_retrieves_the_ranking_guide(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            store = SQLiteStore(root / "test.sqlite3")
            store.index_document(
                "dampirology-rankings",
                "# Дампирология: прогнозы рейтингов и событий\n"
                "Канал публикует прогнозы рейтингов на завтра и события. "
                "Перед расходом ресурсов проверь внутриигровое подтверждение. "
                "Прогноз может измениться и зависит от сервера.",
                "community/dampirology-rankings.md",
                "guide",
            )
            knowledge = GameKnowledge(data, assets, store)

            docs = knowledge.search_guides("Какие рейтинги ожидаются завтра? Что копить?")

            self.assertEqual([doc["title"] for doc in docs], ["dampirology-rankings"])
            self.assertEqual(docs[0]["source"], "community/dampirology-rankings.md")
            store.close()

    def test_external_community_guide_context_treats_player_guides_as_practical_sources(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            (data / "sources.json").write_text(json.dumps({
                "sources": [{
                    "id": "community_guide",
                    "title": "Community guide",
                    "url": "https://example.com/guide",
                    "source_type": "community_wiki",
                    "trust": "medium_low"
                }]
            }), encoding="utf-8")
            store = SQLiteStore(root / "test.sqlite3")
            store.index_document(
                "Guide",
                "This guide discusses an unverified strategy.",
                "external:community_guide",
                "external:community_wiki",
            )
            knowledge = GameKnowledge(data, assets, store)
            docs = store.search_documents("unverified strategy")
            context = knowledge.format_guide_context(docs)
            self.assertIn("community_wiki", context)
            self.assertIn("полноценный практический источник", context)
            self.assertNotIn("medium_low", context)
            self.assertNotIn("не является официальной документацией", context)
            store.close()


    def test_official_community_context_distinguishes_admin_from_player_posts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            (data / "sources.json").write_text(json.dumps({
                "sources": [{
                    "id": "official_community",
                    "title": "Official Telegram community",
                    "url": "https://t.me/example",
                    "source_type": "official_community",
                    "trust": "high_for_official_announcements",
                    "notes": "User posts inside the group are not official developer statements."
                }]
            }), encoding="utf-8")
            store = SQLiteStore(root / "test.sqlite3")
            store.index_document(
                "Player message",
                "A player reports a possible upcoming event.",
                "external:official_community",
                "external:official_community",
            )
            knowledge = GameKnowledge(data, assets, store)
            docs = store.search_documents("possible upcoming event")
            context = knowledge.format_guide_context(docs)

            self.assertIn("официальная площадка сообщества", context)
            self.assertIn("сообщение игрока не является заявлением разработчика", context)
            self.assertIn("Контекст публикации", context)
            self.assertIn("User posts inside the group", context)
            store.close()

    def test_guide_source_citations_are_linked_and_show_trust(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            (data / "sources.json").write_text(json.dumps({
                "sources": [{
                    "id": "community_guide",
                    "title": "Community guide",
                    "url": "https://example.com/guide",
                    "source_type": "community_wiki",
                    "trust": "medium_low"
                }]
            }), encoding="utf-8")
            store = SQLiteStore(root / "test.sqlite3")
            store.index_document(
                "Warden priorities",
                "A guide on choosing and developing wardens.",
                "external:community_guide",
                "external:community_wiki",
            )
            knowledge = GameKnowledge(data, assets, store)
            docs = store.search_documents("choosing developing wardens")
            citations = knowledge.format_guide_source_citations_html(docs)
            self.assertIn('href="https://example.com/guide"', citations)
            self.assertIn("Community guide", citations)
            self.assertIn("community_wiki", citations)
            self.assertIn("доверие: medium_low", citations)
            store.close()

    def test_entity_source_citation_uses_pinned_archive_revision(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            (data / "catalogue_manifest.json").write_text(json.dumps({
                "data_source": {
                    "repository": "https://github.com/example/game-data",
                    "ref": "0123456789abcdef0123456789abcdef01234567",
                    "imported_on": "2026-12-15"
                }
            }), encoding="utf-8")
            (data / "wardens.json").write_text(json.dumps([{
                "id": 10010,
                "name": "LORENZO",
                "attributes": ["intellect"],
                "talents": [{"attribute": "intellect", "stars": 4}]
            }]), encoding="utf-8")
            store = SQLiteStore(root / "test.sqlite3")
            knowledge = GameKnowledge(data, assets, store)
            citation = knowledge.format_entity_source_citation_html("Посмотри LORENZO")
            self.assertIn('href="https://github.com/example/game-data/tree/0123456789abcdef0123456789abcdef01234567"', citation)
            self.assertIn("0123456789ab", citation)
            self.assertIn("2026-12-15", citation)
            store.close()

    def test_bundled_character_catalogue_loads_and_localizes(self):
        from pathlib import Path

        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "catalogue.sqlite3")
            knowledge = GameKnowledge(
                Path("nocturne/data"),
                Path("nocturne/assets"),
                store,
            )
            self.assertEqual(len(knowledge._data["wardens"]), 68)
            self.assertEqual(len(knowledge._data["lovers"]), 45)
            entity = knowledge.find_entity("wardens", "Лоренцо")
            self.assertIsNotNone(entity)
            self.assertEqual(entity["name"], "LORENZO")
            card = knowledge.character_card("wardens", entity)
            self.assertIn("Лоренцо", card)
            store.close()


class RussianFirstRetrievalTests(unittest.TestCase):
    def test_russian_game_terms_expand_to_russian_and_english_vocabulary(self):
        tokens = GameKnowledge._expanded_guide_tokens(
            "Объясни систему господства и её основные показатели"
        )
        self.assertTrue({"господств", "атрибут", "сил"} & tokens)
        self.assertTrue({"dominance", "protector", "attributes"} & tokens)

    def test_russian_banquet_query_expands_with_russian_synonyms(self):
        from nocturne.knowledge import WIKI_QUERY_EXPANSIONS

        raw = "Что даёт банкет и как работает магазин?"
        tokens = set(GameKnowledge._word_tokens(raw, remove_stop_words=True))
        for pattern, expansion in WIKI_QUERY_EXPANSIONS:
            if __import__("re").search(pattern, raw, flags=__import__("re").IGNORECASE):
                tokens.update(GameKnowledge._word_tokens(expansion, remove_stop_words=True))
        self.assertTrue({"пир", "магазин", "участ"} & tokens)
        self.assertIn("banquet", tokens)


class UnifiedRussianKnowledgeCorpusTests(unittest.TestCase):
    def test_canonical_registry_contains_russian_sources_for_sync(self):
        from pathlib import Path
        import tempfile
        from nocturne.store import SQLiteStore

        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "knowledge.sqlite3")
            knowledge = GameKnowledge(
                Path("nocturne/data"),
                Path("nocturne/assets"),
                store,
            )
            russian_sources = [
                source for source in knowledge._sources
                if str(source.get("language") or "").casefold() == "ru"
            ]
            self.assertGreaterEqual(len(russian_sources), 20)
            self.assertTrue(any("gameofvampires.com/ru/" in str(x.get("url") or "") for x in russian_sources))
            self.assertTrue(any("rutube.ru/" in str(x.get("url") or "") for x in russian_sources))
            store.close()

    def test_russian_reputation_calculator_guide_is_indexed_and_distinct(self):
        from pathlib import Path
        import tempfile
        from nocturne.store import SQLiteStore

        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "knowledge.sqlite3")
            knowledge = GameKnowledge(Path("nocturne/data"), Path("nocturne/assets"), store)
            loaded = knowledge.ingest_guides(Path("nocturne/guides/community"))
            self.assertGreaterEqual(loaded, 14)
            docs = knowledge.search_guides(
                "Как работает автоматический прогноз Калькулятора Репутации и какие у него ограничения?"
            )
            self.assertTrue(docs)
            matched = [doc for doc in docs if "ru_13_reputation_calculator_and_simulation" in str(doc.get("source") or "")]
            self.assertTrue(matched)
            excerpt = " ".join(str(doc.get("excerpt") or "") for doc in matched).casefold()
            self.assertIn("vampire dominion v2.1", excerpt)
            self.assertIn("не подбирает", excerpt)
            short_query_docs = knowledge.search_guides("калькулятор репутации")
            self.assertTrue(any(
                "ru_13_reputation_calculator_and_simulation" in str(doc.get("source") or "")
                for doc in short_query_docs
            ))
            store.close()

    def test_russian_guide_synthesis_is_indexed_and_searchable(self):
        from pathlib import Path
        import tempfile
        from nocturne.store import SQLiteStore

        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "knowledge.sqlite3")
            knowledge = GameKnowledge(
                Path("nocturne/data"),
                Path("nocturne/assets"),
                store,
            )
            loaded = knowledge.ingest_guides(Path("nocturne/data/knowledge_base"))
            self.assertGreaterEqual(loaded, 1)
            guides = knowledge.search_guides(
                "Как Близость Влечение Доверие и Кровные узы влияют на Партнёров?"
            )
            self.assertTrue(guides)
            self.assertTrue(any(
                "COMMUNITY_GUIDE_SYNTHESIS_RU" in str(item.get("source") or "")
                for item in guides
            ))
            store.close()

    def test_vampire_new_moon_research_corpus_is_indexed_and_searchable(self):
        from pathlib import Path
        import tempfile
        from nocturne.store import SQLiteStore

        repository_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "knowledge.sqlite3")
            knowledge = GameKnowledge(
                repository_root / "nocturne" / "data",
                repository_root / "nocturne" / "assets",
                store,
            )
            loaded = knowledge.ingest_guides(repository_root / "knowledge")
            self.assertEqual(loaded, 10)

            pet_guides = knowledge.search_guides("эволюция питомцев")
            self.assertTrue(any(
                "vampire_new_moon/pets_and_rankings.md" in str(item.get("source") or "")
                for item in pet_guides
            ))
            warden_guides = knowledge.search_guides("связки Смотрителей и Партнёров")
            self.assertTrue(any(
                "vampire_new_moon/warden_partner_builds.md" in str(item.get("source") or "")
                for item in warden_guides
            ))

            # The existing research corpus already feeds this practical Treasury
            # reference into the same guide index. Keep all eight mappings searchable
            # without copying them into items.json or a second knowledge registry.
            treasury_artifacts = (
                ("Кулак ярости", "Посещать Маскарад", "Сила от книг"),
                ("Каменный цветок", "Собирать ресурсы в Алхимии", "Интеллект от книг"),
                ("Жемчужина мудрости", "Решать происшествия", "Харизма от книг"),
                ("Цветок Синистрии", "Тренировать Смотрителя", "Воля от книг"),
                ("Зов свободы", "Получать Наследников", "Сила и Интеллект от книг"),
                ("Изумрудный змей", "Сражаться на Арене", "Сила и Воля от книг"),
                ("Сапфировый лотос", "Посещать или начинать банкеты", "Интеллект и Харизма от книг"),
                ("Вещий изумруд", "Тратить корм", "Харизма и Воля от книг"),
            )
            for artifact, action, bonus in treasury_artifacts:
                with self.subTest(artifact=artifact):
                    guides = knowledge.search_guides(
                        f"Как получить артефакт {artifact} в Сокровищнице?",
                        limit=8,
                    )
                    matching = [
                        item for item in guides
                        if "vampire_new_moon/artifacts_treasure_vault_community.md"
                        in str(item.get("source") or "")
                    ]
                    self.assertTrue(matching, f"no Treasury guide retrieved for {artifact}")
                    context = knowledge.format_guide_context(matching)
                    self.assertIn(artifact.casefold(), context.casefold())
                    self.assertIn(action.casefold(), context.casefold())
                    self.assertIn(bonus.casefold(), context.casefold())
                    self.assertIn("community", context.casefold())

            store.close()


class StrategyGuideRetrievalTests(unittest.TestCase):
    def test_generic_new_player_strategy_query_finds_progression_guide(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            store = SQLiteStore(root / "test.sqlite3")
            store.index_document(
                "new-player-progression",
                "# Развитие аккаунта новичка\n"
                "План развития аккаунта: выбери основной состав, расставь приоритеты "
                "и не распыляй редкие ресурсы. Инвестируй сначала в ключевых героев.",
                "community/new-player-progression.md",
                "guide",
            )
            store.index_document(
                "daily-activities",
                "# Ежедневные активности\n"
                "Собирай ежедневные награды и выполняй задания.",
                "community/daily-activities.md",
                "guide",
            )
            knowledge = GameKnowledge(data, assets, store)
            docs = knowledge.search_guides(
                "Как лучше развивать аккаунт новичку и куда вкладывать ресурсы?"
            )
            self.assertTrue(docs)
            self.assertEqual(docs[0]["title"], "new-player-progression")
            store.close()

    def test_pet_evolution_query_prioritizes_familiar_guide(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            store = SQLiteStore(root / "test.sqlite3")
            store.index_document(
                "familiar-evolution",
                "# Эволюция фамильяров и питомцев\n"
                "Изучай яйца, скрещивание, мутации и наследование признаков.",
                "community/familiar-evolution.md",
                "guide",
            )
            store.index_document(
                "warden-talents",
                "# Таланты Смотрителей\n"
                "Распределяй приоритеты талантов по атрибутам.",
                "community/warden-talents.md",
                "guide",
            )
            knowledge = GameKnowledge(data, assets, store)
            docs = knowledge.search_guides("Как работает эволюция питомцев?")
            self.assertTrue(docs)
            self.assertEqual(docs[0]["title"], "familiar-evolution")
            store.close()


class InventoryCatalogueTests(unittest.TestCase):
    def test_book_and_talent_scroll_catalogue_is_searchable_and_explained(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            (data / "items.json").write_text(json.dumps([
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
            ], ensure_ascii=False), encoding="utf-8")
            (data / "names_ru.json").write_text(json.dumps({
                "item": {
                    "BOOK_STRENGTH_100": "Книга Силы (100)",
                    "TALENT_EXP_50": "Свиток опыта талантов (50)",
                    "TALENT_STARS_2": "Свиток таланта 2★",
                }
            }, ensure_ascii=False), encoding="utf-8")

            store = SQLiteStore(root / "inventory.sqlite3")
            try:
                knowledge = GameKnowledge(data, assets, store)
                books = knowledge.list_items({"book"})
                scrolls = knowledge.list_items({"talent"})
                self.assertEqual(len(books), 1)
                self.assertEqual(len(scrolls), 2)
                self.assertEqual(
                    knowledge._display_name("items", books[0]),
                    "Книга Силы (100)",
                )

                book = knowledge.find_entity("items", "Книга Силы (100)")
                exp_scroll = knowledge.find_entity("items", "Свиток опыта талантов (50)")
                star_scroll = knowledge.find_entity("items", "Свиток таланта 2★")
                self.assertIsNotNone(book)
                self.assertIsNotNone(exp_scroll)
                self.assertIsNotNone(star_scroll)

                book_card = knowledge.character_card("items", book)
                exp_card = knowledge.character_card("items", exp_scroll)
                star_card = knowledge.character_card("items", star_scroll)
                self.assertIn("Книги", book_card)
                self.assertIn("книга атрибута", book_card)
                self.assertIn("свиток опыта талантов", exp_card)
                self.assertIn("звёздностью таланта", star_card)
                self.assertIn("иконка предмета", book_card.casefold())

                visual_context = knowledge.item_visual_reference_context()
                self.assertIn("ID 3140", visual_context)
                self.assertIn("Книга Силы (100)", visual_context)
                self.assertIn("ID 3028", visual_context)
                self.assertIn("Свиток опыта талантов (50)", visual_context)
                self.assertIn("не инвентарь игрока", visual_context)
                self.assertIn("не выводи количество", visual_context)

                named = knowledge.find_entities_in_text("Сколько даёт Книга Силы (100)?")
                by_id = knowledge.find_entities_in_text("Что за предмет 4176?")
                self.assertEqual(
                    [(kind, row["id"]) for kind, row in named],
                    [("items", 3140)],
                )
                self.assertEqual(
                    [(kind, row["id"]) for kind, row in by_id],
                    [("items", 4176)],
                )
            finally:
                store.close()


class PracticalSlangRetrievalTests(unittest.TestCase):
    def test_fishing_and_guild_slang_queries_get_dedicated_intents(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            store = SQLiteStore(root / "test.sqlite3")
            try:
                knowledge = GameKnowledge(data, assets, store)
                self.assertEqual(knowledge._guide_intent("Рыбалка"), "fishing")
                self.assertEqual(knowledge._guide_intent("ГИ"), "guild")
                self.assertEqual(
                    knowledge._guide_intent("Соги, сундук в ГИ-чате"),
                    "guild",
                )
                fishing_tokens = knowledge._expanded_guide_tokens("Рыбалка")
                self.assertTrue({"waterlogged", "treasure", "coins"} & fishing_tokens)
                guild_tokens = knowledge._expanded_guide_tokens(
                    "Соги, не забудьте сейвить ресы под рейт"
                )
                self.assertTrue({"guild", "guildmaster", "stockpile", "resource"} & guild_tokens)
            finally:
                store.close()


class BundledCodexGuideIngestionTests(unittest.TestCase):
    def test_all_codex_volumes_and_thematic_guides_are_indexed_from_bundled_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            store = SQLiteStore(root / "test.sqlite3")
            try:
                knowledge = GameKnowledge(data, assets, store)
                guides_dir = Path(__file__).resolve().parents[1] / "nocturne" / "guides"
                loaded = knowledge.ingest_guides(guides_dir)

                rows = store.connection.execute(
                    "SELECT title,source FROM knowledge_documents WHERE category='guide'"
                ).fetchall()
                indexed_sources = {row["source"] for row in rows}
                self.assertEqual(len(rows), loaded)
                self.assertGreaterEqual(loaded, 42)

                expected_codex_volumes = (
                    "community/ru_27_nocturne_encyclopedia_vol_01_ch01-10.md",
                    "community/ru_28_nocturne_encyclopedia_vol_02_ch11-20.md",
                    "community/ru_29_nocturne_encyclopedia_vol_03_ch21-30.md",
                    "community/ru_30_nocturne_encyclopedia_vol_04_ch31-40.md",
                    "community/ru_31_nocturne_encyclopedia_vol_05_ch41-43.md",
                    "community/ru_32_nocturne_encyclopedia_vol_06_ch44-47.md",
                )
                for relative_path in expected_codex_volumes:
                    with self.subTest(path=relative_path):
                        self.assertIn(relative_path, indexed_sources)

                for relative_path in (
                    "community/ru_20_official_version_history_and_system_changes.md",
                    "community/ru_21_resource_economy_prestige_power.md",
                    "community/ru_22_warden_potential_caps_and_multi_mode_roster.md",
                    "community/ru_23_player_rankings_and_resource_prep.md",
                    "community/ru_24_fishing_rewards_and_tactics.md",
                    "community/ru_25_arena_and_attack_strategy.md",
                    "community/ru_26_player_slang_glossary.md",
                ):
                    with self.subTest(path=relative_path):
                        self.assertIn(relative_path, indexed_sources)
            finally:
                store.close()


class WikiRelationRetrievalTests(unittest.TestCase):
    def test_resolved_family_graph_edges_are_searchable_without_core_v2(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            source_package = (
                Path(__file__).resolve().parents[1]
                / "nocturne" / "data" / "knowledge_base"
            )
            shutil.copytree(source_package, data / "knowledge_base")
            store = SQLiteStore(root / "test.sqlite3")
            try:
                knowledge = GameKnowledge(data, assets, store)
                relations = knowledge.search_wiki_relations("Как устроена Семья?")
                relation_ids = {item["relation_id"] for item in relations}
                self.assertTrue({
                    "rel_family_contains_lovers",
                    "rel_family_contains_nursery",
                    "rel_family_contains_school",
                    "rel_family_contains_lodge",
                    "rel_family_contains_marriage",
                }.issubset(relation_ids))
                self.assertTrue(all(item["import_state"] == "resolved" for item in relations))
                rendered = knowledge.format_wiki_relations_context(relations)
                self.assertIn("Семья —[contains]→ Партнёры", rendered)
                self.assertIn("Ясли", rendered)
            finally:
                store.close()

    def test_unresolved_graph_candidates_never_enter_player_context(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            source_package = (
                Path(__file__).resolve().parents[1]
                / "nocturne" / "data" / "knowledge_base"
            )
            shutil.copytree(source_package, data / "knowledge_base")
            store = SQLiteStore(root / "test.sqlite3")
            try:
                knowledge = GameKnowledge(data, assets, store)
                relations = knowledge.search_wiki_relations(
                    "Рыбалка и Смотрители, расскажи о связанных системах"
                )
                self.assertTrue(all(
                    item.get("import_state") == "resolved"
                    for item in relations
                ))
                self.assertFalse(any(
                    item.get("relation_id") == "rel_1953d174716f"
                    for item in relations
                ))
            finally:
                store.close()


class SupplementaryGameplayCorpusTests(unittest.TestCase):
    def test_supplementary_player_guides_are_ingested_from_runtime_data_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            store = SQLiteStore(root / "test.sqlite3")
            try:
                knowledge = GameKnowledge(data, assets, store)
                guides_dir = (
                    Path(__file__).resolve().parents[1]
                    / "nocturne" / "data" / "guides"
                )
                loaded = knowledge.ingest_guides(guides_dir)
                rows = store.connection.execute(
                    "SELECT source FROM knowledge_documents WHERE category='guide'"
                ).fetchall()
                indexed_sources = {row["source"] for row in rows}
                self.assertEqual(len(rows), loaded)
                self.assertGreaterEqual(loaded, 15)
                for source in (
                    "community/interface-navigation-map.md",
                    "community/ingame-ui-observations-2026-12-19.md",
                    "community/daily-task-optimization-reset.md",
                    "community/event-task-systems.md",
                    "community/web-of-shadows-warden-dispatch.md",
                    "community/cursed-ruins-bat-budget-and-route.md",
                    "community/pet-courtyard-portal-and-phoenix.md",
                    "community/ru_44_player_strategy_matrix.md",
                    "community/ru_45_fishing_chat_chests.md",
                    "community/ru_46_arena_attack_rosters.md",
                ):
                    with self.subTest(source=source):
                        self.assertIn(source, indexed_sources)
            finally:
                store.close()

    def test_strategy_matrix_and_daily_task_queries_retrieve_supplemental_guides(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            store = SQLiteStore(root / "test.sqlite3")
            try:
                knowledge = GameKnowledge(data, assets, store)
                guides_dir = (
                    Path(__file__).resolve().parents[1]
                    / "nocturne" / "data" / "guides"
                )
                knowledge.ingest_guides(guides_dir)
                matrix = knowledge.search_guides(
                    "тактические таблицы выбор Смотрителя по атрибутам", limit=2
                )
                self.assertTrue(any(
                    "ru_44_player_strategy_matrix" in item.get("source", "")
                    for item in matrix
                ))
                daily = knowledge.search_guides(
                    "ежедневные задачи очки Reset условия зачёта", limit=2
                )
                self.assertTrue(any(
                    "daily-task-optimization-reset" in item.get("source", "")
                    for item in daily
                ))

                fishing = knowledge.search_guides(
                    "Рыбалка сундук в чате Гильдии свитки Dark Lake Coins", limit=3
                )
                self.assertTrue(any(
                    "ru_45_fishing_chat_chests" in item.get("source", "")
                    for item in fishing
                ))
                arena = knowledge.search_guides(
                    "Атака на Арене типы вызовов флаги Arena Skills", limit=3
                )
                self.assertTrue(any(
                    "ru_46_arena_attack_rosters" in item.get("source", "")
                    for item in arena
                ))
            finally:
                store.close()


class GuideSourceNamespaceTests(unittest.TestCase):
    def test_namespaced_roots_do_not_overwrite_identical_relative_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            first = root / "first"
            second = root / "second"
            for directory in (data, assets, first, second):
                directory.mkdir()
            (first / "README.md").write_text("# First root\nFirst content.", encoding="utf-8")
            (second / "README.md").write_text("# Second root\nSecond content.", encoding="utf-8")

            store = SQLiteStore(root / "namespaces.sqlite3")
            try:
                knowledge = GameKnowledge(data, assets, store)
                self.assertEqual(knowledge.ingest_guides(first, source_namespace="bundled_guides"), 1)
                self.assertEqual(knowledge.ingest_guides(second, source_namespace="research_corpus"), 1)
                rows = store.connection.execute(
                    "SELECT source,title,body FROM knowledge_documents WHERE category='guide' ORDER BY source"
                ).fetchall()
                self.assertEqual(
                    [(row["source"], row["title"], row["body"]) for row in rows],
                    [
                        ("bundled_guides:README.md", "README", "# First root\nFirst content."),
                        ("research_corpus:README.md", "README", "# Second root\nSecond content."),
                    ],
                )
            finally:
                store.close()

    def test_namespaced_ingestion_prunes_only_stale_rows_in_its_own_root(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            guides = root / "guides"
            for directory in (data, assets, guides):
                directory.mkdir()
            (guides / "keep.md").write_text("# Keep\nActive guide.", encoding="utf-8")
            (guides / "remove.md").write_text("# Remove\nStale guide.", encoding="utf-8")

            store = SQLiteStore(root / "prune.sqlite3")
            try:
                knowledge = GameKnowledge(data, assets, store)
                knowledge.ingest_guides(guides, source_namespace="user_guides")
                store.index_document("External", "Approved external knowledge.", "external:approved-source", category="external")
                store.index_document("Other root", "Other namespace remains.", "bundled_guides:remove.md", category="guide")
                (guides / "remove.md").unlink()
                knowledge.ingest_guides(guides, source_namespace="user_guides")

                rows = store.connection.execute(
                    "SELECT source FROM knowledge_documents ORDER BY source"
                ).fetchall()
                indexed = {row["source"] for row in rows}
                self.assertEqual(indexed, {
                    "user_guides:keep.md",
                    "bundled_guides:remove.md",
                    "external:approved-source",
                })
                fts_rows = store.connection.execute(
                    "SELECT source FROM knowledge_fts ORDER BY source"
                ).fetchall()
                self.assertEqual({row["source"] for row in fts_rows}, indexed)
            finally:
                store.close()


class GuidePrivacyIngestionTests(unittest.TestCase):
    def test_private_and_temporary_material_is_excluded_but_historical_guides_remain(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            guides = root / "guides"
            data.mkdir()
            assets.mkdir()
            (guides / "community").mkdir(parents=True)
            (guides / "archive").mkdir()
            (guides / "private").mkdir()
            (guides / "personal").mkdir()
            (guides / ".local-backups").mkdir()

            (guides / "community" / "public-guide.md").write_text(
                "# Public guide\nGame strategy.",
                encoding="utf-8",
            )
            (guides / "archive" / "historical-guide.md").write_text(
                "# Historical guide\nOlder game mechanics.",
                encoding="utf-8",
            )
            (guides / "private" / "profile.md").write_text(
                "# Private profile\nPersonal account notes.",
                encoding="utf-8",
            )
            (guides / "personal" / "notes.md").write_text(
                "# Personal notes\nNot a game guide.",
                encoding="utf-8",
            )
            (guides / ".local-backups" / "old.md").write_text(
                "# Backup\nOld copied material.",
                encoding="utf-8",
            )
            (guides / "community" / "owner-private.md").write_text(
                "# Owner private\nNot indexable.",
                encoding="utf-8",
            )
            (guides / "community" / "opt-out.md").write_text(
                "---\nnocturne_index: false\n---\n# Do not index",
                encoding="utf-8",
            )
            (guides / "community" / "private-frontmatter.md").write_text(
                "---\nvisibility: private\n---\n# Private guide",
                encoding="utf-8",
            )

            store = SQLiteStore(root / "test.sqlite3")
            try:
                knowledge = GameKnowledge(data, assets, store)
                loaded = knowledge.ingest_guides(guides)
                rows = store.connection.execute(
                    "SELECT source FROM knowledge_documents WHERE category='guide'"
                ).fetchall()
                indexed = {row["source"] for row in rows}
                self.assertEqual(loaded, 2)
                self.assertEqual(indexed, {
                    "community/public-guide.md",
                    "archive/historical-guide.md",
                })
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
