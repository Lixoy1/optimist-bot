# Optimist v3 — текущий статус реализации

Дата фиксации: 27 декабря 2026 года.  
Рабочая ветка: `feature/optimist-v3-foundation`.

## Главный продуктовый принцип

Optimist v3 — самостоятельный развлекательный, социальный и творческий Telegram-бот. Он не получает игровую базу знаний NOCTURNE и не становится экспертом по «Наследию вампиров».

NOCTURNE остаётся отдельным продуктом. В рамках Optimist v3 не меняются его код, токен, API-ключ, база данных, настройки, systemd unit или production deploy.

## Что уже создано в feature-ветке

### Документы
- `OPTIMIST_V3_BLUEPRINT.md` — общая архитектура и границы проекта.
- `OPTIMIST_V3_AUDIT.md` — ревизия исходного кода, проблем и текущих функций.
- `OPTIMIST_V3_PERSONALITIES.md` — спецификация шести характеров и Optimist Noir.
- `OPTIMIST_V3_FEATURES_AND_SETTINGS.md` — каталог функций, команд, ролей, настроек и Mini App.
- `OPTIMIST_V3_MIGRATION_RUNBOOK.md` — порядок миграции, резервного копирования, запуска и отката.

### Изолированный кодовый фундамент
- `optimist_v3/social_policy.py` — детерминированное разрешение личного/группового флирта, opt-out участника, взаимности и серьёзного контекста.
- `optimist_v3/knowledge_loader.py` и `optimist_v3/knowledge/*.json` — шесть source-attributed reference packs для всех личностей: продуктовая работа, критическое мышление, юмор, онлайн-мафия, финансовые модели и songwriting.
- `optimist_v3/public_easter_eggs.py` — публичный триггер имени «Полина» для всех пользователей и групп; не привязан к owner identity и не содержит приватного лора.
- `optimist_v3/owner_style_profile.py` — приватный стилевой fingerprint Optimist Noir без оригинальных текстов; добавляется только в подтверждённый owner-private контекст Optimist Noir.
- `optimist_v3/interaction_style.py` — общий разговорный почерк без биографии/личных фактов, применяемый ко всем шести личностям.
- `optimist_v3/social_policy.py` — дополнительный serious-context detector; отключает флирт, лор и именные пасхалки в тяжёлых сообщениях.
- `optimist_v3/public_lore.py` — публичный вымышленный канон Optimist, включая «Девочку Фантазий» как персонажа собственной легенды; не содержит private owner facts.
- `optimist_v3/expertise_profiles.py` — отдельные методики и критерии качества для шести личностей и специализированных задач.
- `tests/fixtures/optimist_persona_eval_cases.json` — 18 эталонных сценариев по шести личностям для будущей модельной оценки; текущий CI проверяет структуру и покрытие сценариев, но не оценивает ответы DeepSeek.
- `optimist_v3/personas.py` — шесть versioned-профилей с legacy aliases `mafioso` и `investor_genius`.
- `optimist_v3/memory_scopes.py` — разделение conversation, group, private user и owner creative memory.
- `optimist_v3/prompt_builder.py` — единый порядок сборки system/persona/task/context prompt.
- `optimist_v3/deepseek_adapter.py` — отдельный StarIMG DeepSeek adapter; модель обязана быть подтверждена через `/models`.
- `optimist_v3/token_budget.py` — месячный бюджет и предварительные резервы токенов.
- `optimist_v3/storage.py` — SQLite с WAL, транзакциями, резервными копиями, миграцией legacy JSON по SHA-256, owner-only creative archive, usage ledger и атомарным legacy JSON rollback export.
- `optimist_v3/runtime_paths.py` — fail-closed validation persistent storage path; entrypoint не падает обратно в директорию кода при проблемах с диском.
- `optimist_v3/activity_policy.py` — отдельные вероятности реакций, стикеров и текста, дедупликация, cooldown и hourly limits.
- `optimist_v3/telegram_auth.py` — проверка Telegram Mini App `initData`; helper читает только `OPTIMIST_TELEGRAM_BOT_TOKEN`.
- `optimist_v3/permissions.py` — проверка групповых admin rights через Telegram Bot API и private-only доступ к творческому архиву.
- `optimist_v3/feature_registry.py` — единый каталог функций и команд для будущего меню/справки.
- `optimist_v3/ai_service.py` — единый AI flow: prompt → model validation → budget reserve → completion → usage settlement.
- `web/optimist-studio/` — интерактивный визуальный прототип Mini App, пока без backend persistence.
- `.github/workflows/optimist-vps-readonly-preflight.yml` — отдельная ручная read-only инвентаризация VPS через forced-command account `optimist-audit`; не использует shell, sudo или NOCTURNE SSH credentials.
- `ops/systemd/optimist-bot.service.example`, `ops/optimist.env.example` — шаблоны отдельного systemd-сервиса и env без секретов.
- `ops/OPTIMIST_DEPLOYMENT_ARCHITECTURE.md` — структура релизов, изоляция и правила cutover.
- `docs/OPTIMIST_RAILWAY_PRODUCTION_BASELINE_2026-12-27.md` — read-only baseline текущего Railway production.

### Исправления в legacy core, только в feature-ветке
- Групповой сон/пробуждение и общая тишина требуют администратора.
- Команда тишины распознаётся явно, а не по вхождению обычных слов в сообщение.
- Персональный гороскоп кэшируется отдельно для каждого пользователя; гороскоп по знаку можно разделять.
- Вложенные словари настроек разных чатов копируются независимо.
- Старый JSON сохраняется через временный файл, fsync и атомарную замену.
- При ошибке загрузки настроек запись блокируется, чтобы не перезаписать повреждённый файл значениями по умолчанию.

## CI и проверка качества

Есть отдельный workflow `.github/workflows/optimist-v3-tests.yml`, который запускает только `tests/test_optimist_v3_foundation.py` на feature-ветке. Он не запускает NOCTURNE tests и не обращается к Railway или VPS.

Последний подтверждённый изолированный CI run #130: **114 passed** (GitHub Actions run ID `52108085023`). Workflow компилирует v3-модули, knowledge loader, public Easter egg, serious-context gate, owner-style profile, shared interaction style, legacy brain и core. Тесты покрывают групповую взаимность, opt-out, admin toggles, приватность и структурированную базу знаний. CI не оценивает качество реальных ответов DeepSeek.

## Что пока НЕ подключено и НЕ выполнено

- Prompt Builder и новые knowledge packs уже используются feature-веткой legacy brain для Groq/fallback routes, включая отдельный specialist route. Они ещё не переключили production на новый DeepSeek AI service.
- `optimist_entrypoint.py` пока не делает новый v3 AI service основным runtime.
- StarIMG API не проверялся реальным ключом Optimist; актуальный баланс и доступная модель не подтверждены.
- SQLite ещё не импортировал реальные production-настройки.
- Feature Registry пока не генерирует текущие Telegram menus/commands автоматически.
- Mini App backend endpoints не созданы; UI только визуальный прототип.
- Полноценный stateful Mafia engine не реализован; текущий `/analyze` остаётся развлекательным анализом переписки.
- Профили компетенций и шесть справочных пакетов подключены к v3 Prompt Builder. Это retrieval/prompt-based specialization, а не fine-tuning весов модели. Набор из 18 golden-сценариев проверяет структуру, но оценка реальных ответов DeepSeek ещё не запускалась.
- Group lore и глобальная пасхалка на имя «Полина» подключены к v3 Prompt Builder и legacy prompt paths (`optimist_group_memory.py` и specialist core route). Serious-context gate также работает в обоих legacy paths. Групповые настройки и opt-out подключены к legacy prompt paths; команды `/flirtoff`, `/flirton`, `/groupflirtoff`, `/groupflirton` добавлены в `optimist_entrypoint.py`. Они находятся только в feature-ветке и не включены в production. Reciprocal-signal classifier пока эвристический и требует проверки на реальных диалогах/false positives.
- Присланные владельцем оригинальные тексты песен не коммитятся в открытый GitHub-репозиторий. Стилевой профиль содержит только обобщённые приёмы; оригиналы должны храниться в owner-only creative scope и подключаться как приватный retrieval-корпус. Локально сформированы приватный рабочий корпус (25 записей), индекс и стилевой отчёт; в SQLite/runtime они ещё не импортированы. Архив содержит предоставленные автором тексты в рабочей транскрипции и помечен как private-only.
- DeepSeek API не выполняет обучение весов по этим текстам. Планируемый механизм — приватный архив оригиналов, метаданные, тематический/семантический retrieval и prompt context; fine-tuning возможен только при отдельной поддерживаемой платформе и отдельном согласовании.
- VPS resources и отдельный deployment Optimist ещё не проверялись. Dedicated read-only preflight workflow создан, но SSH secrets/host fingerprint ещё не настроены и workflow не запускался.
- Production Railway не менялся. Его фактический target: project `superb-serenity`, service `OptimistBot`; no Volume is attached. Последний deployment SHA `0032ed967bbf34d4ab6e3d8897e5cb12212303ee`.
- Dashboard base config показывает старую команду запуска, но deployed `railway.toml` задаёт `python optimist_entrypoint.py`; Railway Config-as-Code overrides dashboard values for that deployment.
- Railway service linked to `main`; current autodeploy toggle state не возвращается connector'ом и должен быть проверен в UI. Watch paths для Optimist-only изменений рекомендуются.
- Исправленный manual-only Railway deployment workflow находится только в feature-ветке. Default branch пока содержит прежний target mismatch.
- Railway не отключён и должен оставаться rollback до успешного параллельного запуска.

## Порядок следующего этапа

1. Получить и проверить результат последнего изолированного CI.
2. Завершить API-service tests и contract tests для provider errors, usage accounting и privacy scopes.
3. Реализовать backend Mini App: raw initData verification, per-chat permission checks, allowlisted setting updates.
4. Создать adapters для legacy JSON/SQLite и сверку на копии production файла.
5. Интегрировать новый AI service в отдельный test entrypoint с тестовым Telegram token.
6. Провести регрессию всех текущих команд, функций, расписаний, изображений, стикеров и группового контекста.
7. Только после этого обсуждать cutover с Railway на VPS. До этого production остаётся без изменений.

**NOCTURNE не является частью этого rollout. Ни один этап Optimist v3 не должен требовать рестарта или изменения NOCTURNE.**
