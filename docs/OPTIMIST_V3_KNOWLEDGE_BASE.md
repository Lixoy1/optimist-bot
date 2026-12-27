# Optimist v3 — source-grounded knowledge packs

Дата: 27 декабря 2026 года  
Ветка: `feature/optimist-v3-foundation`

## 1. Назначение

Личности получают не только характер, но и компактную предметную базу с проверяемым происхождением. Справочные пакеты хранятся отдельно от persona voice и подключаются через `optimist_v3/knowledge_loader.py`.

Текущая модель — retrieval/prompt context. Это не fine-tuning DeepSeek и не изменение весов модели. Источники задают базовые принципы; для актуальных правил, законов, цен, статистики и конкретных проектов боту всё равно нужны свежая проверка и дата источника.

## 2. Состав базы

| Профиль | Пакет | Содержание |
|---|---|---|
| Optimist | `optimist_product_delivery.json` | пользовательские потребности, итерации, метрики, rollout и rollback |
| Pessimist | `critical_reasoning.json` | проверка источников, допущений, доказательств, контраргументов и уверенности |
| Humor | `humor_playbook.json` | set-up/punch, misdirection, callbacks, правило трёх, самоирония и оригинальные примеры |
| Mafia Host | `mafia_online_rules.json` | базовый цикл, роли, онлайн-лобби, AFK/disconnect, зрители и fair play |
| Pyramid Specialist | `pyramid_financial_models.json` | отличие Ponzi и пирамид, фактические стимулы MLM, денежные потоки и чистые доходы |
| Optimist Noir | `songwriting_prosody.json` | просодия, ударения, слоги, рифмы и песенная драматургия |

## 3. Mafia Host: важная оговорка о вариантах

У «Мафии» нет единственного универсального онлайн-регламента. Классическая настольная игра, браузерная текстовая игра, голосовая комната и мобильная групповая игра различаются таймерами, фазами, раскрытием ролей, ночным порядком, ничьими, последними словами, spectator policy и правилами отключения.

В базе уже разведены пять отдельных профилей:
- **Mafia.Game classic:** 6–15 игроков, мирный/шериф/мафия, нулевая ночь, день с кругом речи, выдвижением/оправданием, повторным голосованием при ничьей, вскрытием роли и последними словами.
- **Mafia Online browser:** у новичков три роли; две минуты начального согласования мафии; далее дневное голосование и ночные ходы комиссара и мафии; отдельное правило запуска при ожидании и семи участниках.
- **Jawaker group/mobile:** 8–12 участников с конкретной таблицей ролей, lobby/countdown, secret role cards, приватные ночные действия, reconnect window и AFK auto-action.
- **MafiaDrive voice-room:** нейтральный Маньяк и Камикадзе, Doctor self-save, отдельные таймеры ночи/речи/оправдания/последних слов и правила микрофона.
- **Mafia Online Club fair-play:** внутриигровой блеф допустим, но реальные оскорбления/угрозы/травля запрещены; dead chat изолирован, знания зрителей не передаются живым.

Эти правила не взаимозаменяемы. Поэтому перед партией нужно выбрать `ruleset_id` и сохранить:
- состав участников и роли;
- порядок ночных действий;
- таймеры, выдвижение и голосование;
- правила ничьей и воздержания;
- reveal policy, последние слова, dead chat и spectator policy;
- disconnect grace period и AFK auto-action;
- точные условия победы.

Mafia Host должен знать различия, но не смешивать правила разных серверов. Реальные роли, голоса, ночные действия и победитель должны поступать из игрового движка.

## 4. Humor: наборы данных и лицензии

Рассмотрены несколько публичных корпусов:

- **CleanComedy** — 85 406 англо- и русскоязычных примеров; карточка Hugging Face указывает CC BY 4.0. Авторы описывают фильтрацию повторов и токсичности и человеческую оценку небольшой gold-подвыборки. При этом открытый preview содержит неоднородный edgy-контент, поэтому нельзя автоматически подключать полный корпус к генерации: только исследовательская выборка после проверки отдельных записей, атрибуции и безопасности.
- **FUN dataset** — заявлены 312 877 коротких русскоязычных текстов и лицензия MIT в README репозитория. При этом исходные шутки собирались с разных открытых ресурсов. Лицензия на сборку не устраняет автоматически вопросы прав на каждый исходный текст, поэтому массовый импорт без отдельного аудита не производится.
- **dialogs_from_jokes** — карточка датасета указывает CC0-1.0, но корпус описан как диалоги, полученные сегментацией исходного сборника шуток. Перед использованием следует дополнительно оценить происхождение, дубли, качество разметки и возможные ограничения исходника.

Для текущего Optimist Humor используются оригинальные короткие примеры, написанные специально для проекта, и механики построения шутки из учебных материалов. Массовое копирование чужих анекдотов не требуется.

## 5. Авторский корпус Optimist Noir

Тексты, присланные владельцем, являются отдельным owner-only источником. Они не входят в открытый GitHub-репозиторий и не должны использоваться как примеры в групповых ответах.

Рекомендуемая схема хранения:
1. исходный текст неизменяемо хранится в `owner_creative`;
2. отдельно хранятся title/status/genre/date/sections/mood/tags;
3. извлекаемый стиль хранится отдельным профилем, не заменяя оригиналы;
4. retrieval возвращает только релевантные фрагменты в подтверждённый личный чат владельца;
5. ответы модели показывают оригинал и варианты отдельно; никакого silent overwrite.

Текущий `owner_style_profile.py` содержит только обобщённые приёмы: исповедальная разговорность, контрастные образы, диалоговые интро, динамика от тихой читки к широкому припеву, внимание к естественному ударению и защита авторского голоса. Он не содержит дословных строк или биографических фактов.

## 6. Публичная пасхалка «Полина»

Триггер имени «Полина» реализован как общий публичный callback, доступный владельцу, другим пользователям, в личных и групповых чатах и через legacy prompt path. Callback подстраивается под голос активной личности. Он не связан с личным контекстом владельца и не должен выводить предположения о реальной личности или отношениях. Детектор серьёзного контекста подавляет его в сообщениях о горе, угрозах, кризисе, здоровье и других тяжёлых ситуациях.

## 7. Источники

### Продуктовая работа
- GOV.UK Service Manual — Agile principles: https://www.gov.uk/service-manual/agile-delivery/core-principles-agile
- UK Department for Education — service performance: https://ddt.beta.education.gov.uk/guides/understand-service-performance

### Критическое мышление
- Stanford Encyclopedia of Philosophy — Critical Thinking: https://plato.stanford.edu/entries/critical-thinking/
- Open University OpenLearn — Applying critical thinking: https://www.open.edu/openlearn/mod/oucontent/view.php?id=64740&printable=1
- Stanford Encyclopedia of Philosophy — Argument and Argumentation: https://plato.stanford.edu/entries/argument/

### Юмор
- Toastmasters — The Anatomy of a Joke: https://www.toastmasters.org/Magazine/Magazine%20Issues/2018/July2018/Humor
- Stanford Encyclopedia of Philosophy — Philosophy of Humor: https://plato.stanford.edu/entries/humor/
- CleanComedy (CC BY 4.0): https://huggingface.co/datasets/gorovuha/CleanComedy
- FUN dataset README: https://github.com/computational-humor/humor-recognition

### Онлайн-мафия
- Mafia.Game — Classic rules: https://mafia.game/rules/classic
- Jawaker — Mafia rules for groups: https://blog.jawaker.com/en/mafia-rules-en/
- Mafia Online — browser-game rules: https://www.mafiaonline.ru/pages/rules
- Mafia Online Club — table etiquette: https://mafiaonline.club/help/fair/etiquette/
- MafiaDrive — online game rules: https://online.mafdrive.ru/pravila

### MLM и финансовые схемы
- Investor.gov — Pyramid Schemes: https://www.investor.gov/protect-your-investments/fraud/types-fraud/pyramid-schemes
- Investor.gov — Ponzi Scheme: https://www.investor.gov/protect-your-investments/fraud/types-fraud/ponzi-scheme
- FTC — Business Guidance Concerning Multi-Level Marketing: https://www.ftc.gov/business-guidance/resources/business-guidance-concerning-multi-level-marketing
- FTC Consumer Advice — MLM and pyramid schemes: https://consumer.ftc.gov/articles/multi-level-marketing-businesses-and-pyramid-schemes

### Песни и просодия
- Berklee Online — Prosody in Music and Songwriting: https://online.berklee.edu/takenote/prosody-in-music-and-songwriting/
- Berklee — Natural Music in Language: https://college.berklee.edu/news/2273/berklee-riffs-natural-music-in-language
- Berklee Online — Songwriting ideas and rhythmic motifs: https://online.berklee.edu/takenote/20-tips-to-write-20-songs-in-20-days-part-one/
- Open University OpenLearn — Approaching Poetry: https://www.open.edu/openlearn/history-the-arts/literature/approaching-poetry/content-section-8/

## 8. Следующие технические шаги

1. Провести отдельную оценку ответов DeepSeek на golden-сценариях, не ограничиваясь структурными pytest.
2. Подключить пакет Mafia Host к выбранному ruleset и настоящему stateful game engine.
3. Реализовать приватный owner corpus import, deduplication, tags и semantic retrieval.
4. Реализовать безопасный UI для просмотра, редактирования и удаления owner creative memory.
5. Интегрировать knowledge loader и публичные Easter eggs в отдельный test runtime; только после регрессии обсуждать production rollout.
