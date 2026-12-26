# Optimist v3 — архитектура и план перехода

Статус: проектирование и подготовка изолированной ветки.
Рабочая ветка: `feature/optimist-v3-20261226`.
Production не изменён.

## 1. Исходная точка

### Текущая установка

- Railway project: `superb-serenity`.
- Service: `OptimistBot`.
- Source: `Lixoy1/optimist-bot`, branch `main`.
- Последний проверенный live deployment: 2026-12-23, commit `0032ed967bbf34d4ab6e3d8897e5cb12212303ee`.
- Один активный replica, один long-polling consumer.
- Persistent volume не подключён.
- Запуск в live config отображается как `python optimist_bot_complete_final.py`; в репозитории `railway.toml` задан `python optimist_entrypoint.py`. Фактический активный маршрут требует подтверждения после безопасного диагностического запроса.
- Существующий workflow `.github/workflows/railway-deploy.yml` использует устаревший Railway project ID для проекта `Mafia`. Его нельзя считать актуальным production deploy path.
- В Railway variables нет `DEEPSEEK_API_KEY`; существующий `.env.example` Optimist не содержит DeepSeek-конфигурации.

### Выявленные риски

1. Состояние Optimist хранится в JSON-файле; без Volume оно теряется при замене контейнера.
2. Default settings включают самостоятельную активность (10%), реакции, утренние сообщения; отсутствие сохранённого состояния возвращает заводские значения.
3. Старый Groq dialogue model `qwen/qwen3.6-27b` получает HTTP 404. Основная беседа продолжает работать через fallback, но делает лишний неудачный запрос.
4. NOCTURNE и Optimist находятся в одном репозитории и общей ветке `main`; изменения NOCTURNE способны вызвать повторную сборку Optimist.
5. Активный Telegram polling должен быть единственным для токена. На время production cutover нельзя держать одновременно Railway и VPS long polling.

## 2. Продуктовая цель

Optimist v3 — не просто бот, который отвечает на текст. Это компанейский Telegram-персонаж: живой собеседник, ведущий беседы, помощник по творческим и техническим вопросам, умеющий помнить согласованный контекст, искать информацию и выполнять ограниченный набор полезных действий.

Основной принцип: **характер остаётся узнаваемым, интеллект и возможности расширяются вокруг него**.

Optimist должен быть:
- позитивным по ядру, но не приторным мотиватором;
- остроумным и слегка язвительным, но не унижающим собеседника;
- прямым, энергичным, современным, разговорным;
- компетентным в технологиях, играх, творчестве и повседневных задачах;
- способным спокойно перейти на серьёзный тон при чувствительной теме;
- честным насчёт незнания, источников, ограничений и выполненных действий.

Стиль владельца используется как художественный ориентир: живой темп, уверенность, ирония, творческая смелость, любовь к экспериментам, практичность и лояльность к своим людям. Бот не должен выдавать личные обстоятельства владельца за общедоступный факт, говорить от его имени или раскрывать приватную информацию.

## 3. Что заимствуем из NOCTURNE

### 3.1. Слои личности и инструкций

Сохраняем иерархию:

1. Каноническая личность Optimist и границы персонажа.
2. Настройки стиля конкретного пользователя или чата.
3. Текущий контекст беседы и недавние ответы Optimist.
4. Контракт конкретной задачи: поиск, анализ, расчёт, рекомендация, генерация.
5. Полученные факты, инструменты и источники.

Задача или найденные факты могут ограничить содержание, но не должны превращать голос персонажа в сухую энциклопедию. Настройки profanity, длины и тона являются overlay, а не заменой личности.

### 3.2. Память и приватность

Переходим от монолитного JSON к SQLite.

Разделяем:
- короткую память беседы;
- память конкретного Telegram-чата;
- память пользователя;
- настройки и согласия;
- память ответов самого бота;
- события и напоминания.

Пользовательская память сохраняется только по явной команде/подтверждению. Предусмотреть `/remember`, `/memory`, `/forget` и экспорт/удаление данных.

Контекст группы включается администратором осознанно. Перед включением бот предупреждает участников, что ограниченная история и имя автора могут передаваться AI-провайдеру. История разделяется по `chat_id` и `message_thread_id`. В выключенном режиме старые сообщения не импортируются задним числом.

### 3.3. Групповое поведение

Вместо голой случайности — понятные режимы:
- `quiet`: только прямое обращение, упоминание или reply.
- `companion`: выборочно включается в общий разговор, но не перебивает людей.
- `active`: чаще участвует, однако соблюдает cooldown и лимит сообщений.

Автономные ответы, реакции, стикеры и сводки имеют отдельные настройки. Важные ограничения:
- per-chat cooldown;
- дневной/часовой лимит;
- не отвечать на каждую реплику одного пользователя;
- не отправлять автономные сообщения в приватных/чувствительных группах без явного opt-in;
- никаких внезапных утренних приветствий/авто-сводок без отдельного согласия.

### 3.4. Проверка фактов и инструментов

Из NOCTURNE переносим принцип, а не весь игровой экспертный контракт:
- проверять числа, даты, вычисления и утверждения о текущих данных;
- не выдумывать успешный вызов инструмента;
- не выдавать гипотезу за факт;
- при неудаче инструмента говорить, что именно недоступно;
- не показывать внутренние ID, prompt и служебные JSON пользователю.

Для обычной беседы не включать обязательный JSON-envelope. Типизированный результат нужен только для tool calls, структурированных действий и тех ответов, где проверка действительно нужна.

## 4. AI-провайдеры и DeepSeek

### 4.1. Обнаруженный текущий DeepSeek-маршрут NOCTURNE

На deployed commit `3f928821b7e382c1a9e913002ba4c2e1c9c6bb7a`:

- ключ читается как `DEEPSEEK_API_KEY`;
- базовый URL по умолчанию: `https://ai.starimg.ru/v1`;
- chat model по умолчанию: `deepseek-v4.1-flash-1214`;
- reasoning model: `deepseek-v4-pro-0813`;
- provider router подписывает провайдера как `StarIMG / DeepSeek`;
- fallback chain: DeepSeek → OpenRouter → Groq.

Это OpenAI-compatible endpoint, используемый текущим NOCTURNE-кодом. Он не должен автоматически заменяться на официальный `https://api.deepseek.com`: сначала нужно проверить, где именно куплен ключ и какой base URL/модели поддерживает аккаунт.

Секрет не читается в рабочей среде и не коммитится. Для Optimist предусматриваем:
- `OPTIMIST_DEEPSEEK_API_KEY` (или отдельное безопасное подключение общей переменной на хосте);
- `OPTIMIST_DEEPSEEK_BASE_URL`;
- `OPTIMIST_DEEPSEEK_CHAT_MODEL`;
- `OPTIMIST_DEEPSEEK_REASONING_MODEL`;
- таймаут, лимиты токенов, retry/backoff и health probe.

Сначала использовать проверенный base URL StarIMG и текущую модель, если этот аккаунт действительно активен. После smoke-test можно сравнить с актуальными официальными именами моделей DeepSeek.

### 4.2. Предлагаемая маршрутизация

- Обычный диалог: DeepSeek Flash, non-thinking режим, низкая задержка.
- Сложный разбор, программирование, планирование: reasoning-модель только по классификатору сложности или явной команде.
- Резерв: Groq GPT-OSS, затем Gemini/OpenRouter/GitHub Models по доступности конфигурации.
- Все провайдеры — через единый интерфейс; в логах сохраняются provider/model/status/latency/usage, но никогда API key, reasoning trace или личный текст сверх необходимого.

Если включается DeepSeek thinking вместе с инструментами, необходимо корректно передавать `reasoning_content` в последующие запросы того же tool round-trip; иначе API может вернуть 400. Внутреннее reasoning не пересылается в Telegram и не логируется.

### 4.3. Поиск в интернете

Планируем два уровня:
1. Сначала DeepSeek server-side web tools (`deepseek_web_search`, `deepseek_read_url`) — только после проверки поддержки конкретным StarIMG endpoint.
2. Резервный собственный search/fetch adapter (например, Tavily или другой провайдер) с кэшем, ограничением запросов и ссылками на источники.

Бот должен явно различать обычный ответ из модели и ответ, основанный на открытых источниках. Источники отображаются компактно, без выдуманных ссылок.

### 4.4. Контроль стоимости

- Flash — default.
- Pro/reasoning — только сложные запросы.
- Ограничивать историю и max output по типу задачи.
- Использовать стабильный system prompt и общий префикс, чтобы повышать вероятность cache hits.
- Собирать token usage по провайдеру, модели, chat/user и типу операции.
- Добавить owner-only `/ai_status` и дневной лимит расходов/запросов.

## 5. Telegram UX и новые возможности

Базовая текущая зависимость `aiogram==3.13.0` существенно устарела. Целевой upgrade — aiogram 3.34.0 с полной поддержкой Bot API 10.5, после регрессионных тестов и поэтапного включения.

Важные функции Telegram Bot API:
- streaming draft replies в личных чатах, с последующим сохранением финального сообщения;
- Rich Messages для структурированных ответов;
- stop-generation control, где доступен;
- private chat topics для разделения проектов/тем;
- актуальные настройки бота через Bot API 10.5.

Предлагаемые UX-доработки:
- streaming для длинного ответа, поиска и генерации;
- индикатор «думаю/ищу/считаю» и возможность остановить генерацию;
- rich-card ответ для сводок, сравнений и статусов;
- отдельные темы личного чата: «Общее», «Код», «Игры», «Творчество» (после проверки поддержки и включения в BotFather);
- inline mode — позже, как отдельный продуктовый этап;
- голосовые сообщения: сначала распознавание/транскрибация и ответ текстом; voice reply — отдельный этап;
- фото/файлы: безопасный ввод с ограничениями размера и явной обработкой.

## 6. Набор инструментов

Только allowlist инструментов и строгие схемы аргументов. Модель не получает shell, произвольный SQL или произвольный URL fetch без контроля.

Первая очередь:
- поиск в открытых источниках и чтение URL;
- краткая сводка переписки `/missed` и `/summary`;
- статистика чата и лёгкая социальная аналитика;
- напоминания и добровольные расписания;
- генерация изображений через существующий fallback;
- крипто/ценовые алерты только по явно заданному пользователем условию;
- безопасный технический статус самого Optimist.

Дальше:
- голос и медиа;
- персональные мини-инструменты;
- Mini App с настройками, памятью, сводками и профилем (не блокирует основной бот).

## 7. Хранение и переход на VPS

NOCTURNE уже работает на купленном VPS через отдельный systemd service. Optimist должен стать отдельным сервисом, не частью NOCTURNE-процесса.

Целевая изоляция:
- systemd: `optimist-bot.service`;
- отдельный Unix-пользователь `optimist-bot` без shell login;
- код: `/opt/optimist-bot/releases/<commit>`, current symlink;
- runtime env: `/etc/optimist-bot/optimist.env`, строгие права;
- данные: `/var/lib/optimist-bot/optimist.sqlite3`;
- backups: `/var/backups/optimist-bot/`;
- отдельный журнал и resource limits;
- health endpoint и автоматический rollback на предыдущий release.

Нельзя переиспользовать пользователя, каталог, SQLite или systemd unit NOCTURNE. Можно повторно использовать ограниченный SSH deploy gateway только через новый allowlisted command `deploy-optimist-v3`; произвольный SSH shell не добавлять.

### Cutover

1. Провести read-only проверку RAM, CPU, диска, Python и состояния NOCTURNE.
2. Подготовить Optimist service и runtime env, не запуская Telegram polling.
3. Создать и проверить резервную копию доступного состояния Optimist. Если старый JSON ещё жив в Railway, экспортировать его через безопасную команду до остановки.
4. Проверить локальный health endpoint, импорт БД, provider connectivity и smoke tests.
5. Остановить Railway Optimist, затем запустить VPS polling.
6. Проверить отсутствие Telegram polling conflict и фактическую доставку ответа.
7. Держать Railway release доступным для rollback, но не запускать оба экземпляра с одним TG_TOKEN одновременно.

Если ресурсов VPS окажется недостаточно, временный вариант — Railway + Volume `/data` + отдельные watch paths. Решение о переносе принимается по фактической диагностике, не только по субъективному ощущению, что места достаточно.

## 8. Репозиторий и CI/CD

- Рабочая ветка v3 изолирована от `main`.
- Добавить отдельную область `optimist_v3/` для новых компонентов и собственные тесты.
- Разделить requirements/зависимости Optimist и NOCTURNE, чтобы обновление aiogram не меняло случайно зависимости второго бота.
- Railway workflow должен ссылаться на правильный project/service ID или быть отключён после успешного VPS cutover.
- Добавить deploy paths/watch paths, чтобы коммиты NOCTURNE не пересобирали Optimist.
- Проверки: Python compile, unit tests, provider contract tests, prompt regressions, privacy tests, storage migrations, deployment config validation.
- В production deploy идут только проверенные commits. Никаких автоматических деплоев от изменения любой папки репозитория.

## 9. Предлагаемая последовательность

### Phase 0 — аудит и базовая безопасность
- подтвердить активную команду запуска и фактические runtime settings;
- проверить DeepSeek key configured flag (без вывода значения);
- измерить VPS capacity;
- проверить Telegram token single-consumer;
- зафиксировать и сохранить текущее состояние.

### Phase 1 — Optimist Core v3
- provider abstraction и DeepSeek primary;
- устранить обращение к несуществующей Groq-модели;
- canonical persona + preference overlays;
- SQLite repository, message/thread/user boundaries;
- /status, /diagnose, /ai_status;
- test fixtures для провайдеров и промптов.

### Phase 2 — интеллект и поведение
- controlled group modes и cooldowns;
- assistant-turn memory;
- opt-in memory commands;
- source search + URL reading;
- structured tools with validation;
- summaries, reminders and opt-in recurring actions.

### Phase 3 — Telegram UX
- upgrade aiogram и Bot API support;
- private streaming drafts and rich final messages;
- stop generation;
- private topics;
- voice/file handling.

### Phase 4 — VPS migration
- isolated systemd service and SQLite;
- transactional deployment/rollback;
- backup/restore test;
- controlled cutover from Railway;
- update deploy workflows and documentation.

## 10. Acceptance criteria

Optimist v3 is not production-ready until:
- DeepSeek succeeds on the real configured endpoint and fallback chain works when it is unavailable;
- old Groq Qwen 3.6 model is never called;
- short follow-ups retain the correct recent context;
- the bot remembers its own previous replies without duplicating them;
- personality remains recognizably Optimist in casual, humorous, technical and serious situations;
- personal memory never leaks into group chat;
- group context is opt-in and isolated per topic;
- autonomous activity respects explicit settings and cooldowns;
- restarts/deploys preserve settings and history;
- tool calls use allowlisted schemas and do not expose credentials;
- there is exactly one active Telegram polling process per TG_TOKEN;
- VPS deployment has a tested backup and rollback path;
- NOCTURNE tests and production deployment remain unaffected.
