# OPTIMIST v3 — runbook миграции и безопасного запуска

Статус: подготовка. Production не изменён. Все команды ниже — проектный порядок работ; до отдельного запуска на реальном окружении их нужно адаптировать к фактической конфигурации.

## 1. Неприкосновенная граница

Этот runbook относится только к Optimist Bot.

Запрещено использовать для Optimist:
- systemd unit, env-файл, Telegram token, API key, БД или директории NOCTURNE;
- deploy/diagnostic workflows NOCTURNE;
- его рабочий каталог и файлы данных;
- общие файлы настроек или общий каталог secrets.

Если Optimist и NOCTURNE будут размещены на одном VPS, они остаются независимыми приложениями под разными Linux-пользователями и с отдельными правами на файлы.

## 2. Предварительная инвентаризация

До миграции:
1. Получить read-only состояние Railway Optimist: текущая реплика, commit, env variable names (без values), volumes, restart policy, logs, resources и deployed entrypoint.
2. Снять read-only snapshot всех настроек Optimist и текущего файла данных.
3. Проверить, есть ли действующий persistent volume. Не считать `DATA_DIR=/data` доказательством постоянного хранения.
4. Зафиксировать реальные значения group settings, число групп, историю сообщений, стикеры, AI replies, алерты, расписания и временные состояния.
5. Проверить, какие команды/функции доступны в production и какие интеграции действительно отвечают.
6. Сохранить commit SHA и deployment ID для быстрого возврата к старому образу.
7. Проверить доступные CPU, RAM, диск и сетевые ограничения VPS, не выполняя рестарт сервисов.

Результат: подписанный/зафиксированный inventory до изменений. Секреты и полные токены не копировать в отчёты.

## 3. Миграция старого JSON в SQLite

Исходный файл: `bot_settings_complete_final.json` в фактическом Optimist `DATA_DIR`.

Порядок:
1. Создать неизменяемую копию исходного JSON с timestamp и SHA-256.
2. Проверить JSON синтаксически и наличие ключей `chat_settings`, `chat_stats`, `chat_stickers`.
3. Импортировать копию файла в отдельную тестовую SQLite БД с помощью `SQLiteStore.import_legacy_json()`.
4. Сохранить отчёт миграции: количество чатов с настройками, статистикой, сообщений и стикеров.
5. Сверить точные данные по нескольким выбранным чатам: `mood`, activity, sleep, request-only, stickers, summary, crypto alerts, assistant memory, messages, participant counts, daily/weekly stats.
6. Проверить неизвестные поля в settings: они должны остаться в JSON без потери.
7. Выполнить повторный импорт в тестовую БД. Число сообщений и стикеров не должно удвоиться.
8. Сверить старый JSON и извлечённые SQLite данные по контрольным записям.
9. Создать SQLite online backup, открыть его как отдельную БД и повторить проверки.
10. Только после успешной сверки тестировать новый repository layer с ботом.

**Нельзя** удалять, переименовывать или перезаписывать исходный JSON во время первой миграции. Не включать автоматическое удаление старых данных. При любой ошибке миграция останавливается, исходный файл остаётся цел.

## 4. Отдельная конфигурация Optimist

На каждом хосте / окружении должны быть независимые значения:
- Telegram bot token Optimist;
- `OPTIMIST_DEEPSEEK_API_KEY`;
- `OPTIMIST_DEEPSEEK_BASE_URL`;
- `OPTIMIST_DEEPSEEK_MODEL`;
- `OPTIMIST_OWNER_USER_ID`;
- `OPTIMIST_DATA_DIR`;
- `OPTIMIST_DATABASE_PATH`;
- AI budget и image generation quotas;
- healthcheck port / listen address.

Ключ Optimist нельзя подменять через общий fallback на `DEEPSEEK_API_KEY` или через env-файл другого бота. Не печатать env values, request headers, авторизационные URL или provider response body.

DeepSeek перед включением:
1. Проверить наличие только Optimist-specific ключа.
2. Выполнить `GET /models` через этот ключ.
3. Выбрать точное имя модели, возвращённое провайдером.
4. Выполнить один короткий completion probe.
5. Проверить содержимое ответа, usage, timeout и формат ошибки.
6. Записать в usage ledger тестовый расход, не записывая ключ.
7. Не включать основной трафик, пока провайдер не прошёл проверки.

## 5. Изолированное размещение на VPS

Рекомендуемая структура:
- отдельный unprivileged user: `optimist`;
- каталог кода: `/opt/optimist/app`;
- data directory: `/var/lib/optimist`;
- logs: journald / отдельная log destination;
- env: `/etc/optimist/optimist.env`, владелец root/optimist, mode 0640 или строже;
- systemd unit: `optimist-bot.service`;
- отдельный healthcheck port, не совпадающий с NOCTURNE;
- отдельный SQLite file и backups.

Права каталога данных должны исключать чтение другими сервисными пользователями. Не помещать секреты и БД в Git или build artifact. Отдельно ограничить сетевые и системные ресурсы Optimist.

Перед созданием/изменением systemd units получить read-only инвентаризацию текущих units. Не изменять и не перезапускать NOCTURNE.

## 6. Тестовый запуск

Для проверки поведения нужен отдельный test Telegram bot token, либо отдельный sandbox bot, созданный владельцем.

Нельзя запускать тестовый экземпляр с тем же Telegram token, пока production Optimist продолжает polling: Telegram может завершать одну из сессий конфликтом getUpdates.

Проверки тестового окружения:
- /start, /menu, /help и command scopes;
- все шесть профилей и их callbacks;
- групповые права на persona/sleep/quiet/weekly jobs;
- reply, mention, sleep, wake, silence;
- reactions, stickers и rate limits;
- /summary, /missed, /analyze, /awards, /social, /rates, crypto alerts;
- horoscope isolation между пользователями в одной группе;
- image generation на тестовых лимитах;
- отдельный DeepSeek API adapter;
- перезапуск процесса и восстановление SQLite;
- приватность owner creative memory в группе и в чужом private chat;
- Mini App initData validation и access control, когда UI готов.

Нагрузку проводить на тестовой группе и ограниченных бюджетах. Не включать проактивность по умолчанию в реальных группах во время испытаний.

## 7. Cutover и откат

Production переключение — отдельное действие после прохождения:
- регрессионных тестов;
- миграционной сверки;
- проверки API и image provider;
- теста рестарта;
- проверки приватности;
- проверки healthcheck;
- проверки ресурса сервера;
- сравнения функций с текущим production.

Перед cutover:
1. Зафиксировать новый backup старого JSON.
2. Снять активный deployment ID/commit на Railway.
3. Убедиться, что есть отдельный рабочий DB backup нового Optimist.
4. Остановить только старый Optimist polling instance по утверждённому плану.
5. Запустить новый Optimist service с его собственным Telegram token.
6. Проверить ровно одну активную polling-сессию и первые обработанные updates.
7. Проверить здоровье основных функций.
8. Сохранять возможность быстрого возврата на Railway.

Rollback:
1. Stop the new Optimist polling process.
2. Check that it no longer receives updates.
3. Create a fresh SQLite online backup.
4. Export the legacy-compatible chat settings/statistics/messages/stickers to a new JSON file using `SQLiteStore.export_legacy_json()`.
5. Validate the exported JSON and compare row counts / selected chat records.
6. Transfer the export to the Railway persistent data location through a secure, verified path while Railway polling remains stopped. Never put the export or secrets in CI logs or Git.
7. Only after the Railway data file is verified, start the previous Railway deployment.
8. Ensure Telegram updates are handled by one instance.
9. Preserve the SQLite backup and all v3-only tables (private memory, creative archive, scheduled jobs and usage ledger). Legacy JSON cannot represent those newer tables; they remain in the SQLite backup and must not be deleted.
10. If data transfer or verification fails, do not silently restart Railway against a stale JSON snapshot. Keep the VPS database and backups intact and resolve the data path first.

The compatibility export is a rollback bridge for legacy chat settings/statistics/messages/stickers, not a full export of all v3 data.

Не отключать Railway до периода стабильной работы VPS и подтверждения backup/restore.

## 8. Условия допуска к production

- [ ] Новый отдельный Optimist token готов.
- [ ] Отдельный Optimist DeepSeek key проверен.
- [ ] Реальный model ID подтверждён через `/models`.
- [ ] Старый JSON сохранён и сверка импорта завершена.
- [ ] SQLite backup успешно восстановлен в отдельную БД.
- [ ] Все сохранённые настройки и стикеры совпали на контрольных чатах.
- [ ] Group/private/owner memory tests пройдены.
- [ ] Нет незакрытых P0 дефектов.
- [ ] Тестовый бот проверен в отдельной группе.
- [ ] VPS resources проверены.
- [ ] Rollback проверен и описан.
- [ ] NOCTURNE не затронут и продолжает работать.
- [ ] Production cutover получил отдельное подтверждение владельца.


## 9. Optimist-specific VPS preflight (added 27 Dec 2026)

A dedicated manual workflow now exists:
`.github/workflows/optimist-vps-readonly-preflight.yml`.

It is deliberately separate from `nocturne-vps-diagnostics.yml`. Do not reuse the NOCTURNE forced-command account, private key, known_hosts secret or host variable.

Required one-time VPS setup:
- Create a dedicated unprivileged `optimist-audit` account.
- Install `ops/optimist-vps-preflight.sh` as root-owned `/usr/local/sbin/optimist-vps-preflight`, mode 0755.
- Restrict its SSH public key in `authorized_keys` with `restrict,command="/usr/local/sbin/optimist-vps-preflight"`.
- Do not give the audit account a shell, sudo access or access to service secrets.

Required GitHub configuration:
- Secret `OPTIMIST_VPS_AUDIT_SSH_PRIVATE_KEY`: key matching the restricted audit public key.
- Secret `OPTIMIST_VPS_KNOWN_HOSTS`: verified host key entry.
- Variable `OPTIMIST_VPS_HOST`: VPS hostname/IP.

The workflow is manual-only and uses a forced command, not a remote shell. It reports CPU count, memory, filesystem and block device metadata, process memory/CPU summaries without process arguments, listening TCP ports, Optimist path metadata, Git HEAD/status when readable, and selected systemd state properties. It does not read .env values, run sudo, install packages, create or modify files, or start/stop/restart services.

Do not run until the dedicated audit account/script are installed and the host fingerprint independently verified. Do not reuse the Optimist runtime account's key or any NOCTURNE SSH credential.

## 10. Runtime path and token safety

The feature branch now prefers `OPTIMIST_TELEGRAM_BOT_TOKEN`; `TG_TOKEN` remains a compatibility fallback for existing Railway deployments. The VPS environment template must use only the Optimist-specific variable.

The entrypoint now resolves `DATA_DIR` as an absolute directory and validates `DATA_FILE_NAME` as a plain filename. If the persistent directory is unavailable, the process exits instead of silently falling back to the source-code directory.

Templates:
- `ops/optimist.env.example`
- `ops/systemd/optimist-bot.service.example`
- `ops/OPTIMIST_DEPLOYMENT_ARCHITECTURE.md`

These are templates only. They have not been installed on the VPS.

## 11. Current migration gate

The last confirmed isolated Optimist v3 test run completed with 86 passing tests (workflow run #62). The CI workflow now compiles all new v3 modules and `optimist_entrypoint.py`; workflow run #62 passed after that compile step was added.

No VPS preflight has been executed yet. No dedicated audit account/script has been installed. No SSH key or host fingerprint has been copied from NOCTURNE. No service, directory, environment file, database or process on the VPS has been changed. Railway remains the active production host.


## 12. Release and rollback assets

- `ops/systemd/optimist-bot.service.example` is the hardened systemd unit template.
- `ops/optimist.env.example` is a secret-free environment template. The real `/etc/optimist/optimist.env` must never be committed.
- `ops/OPTIMIST_DEPLOYMENT_ARCHITECTURE.md` describes release directories, isolation and Telegram polling cutover.
- `optimist_v3/runtime_paths.py` rejects relative paths, traversal filenames and unavailable data directories. The production entrypoint no longer falls back to the code directory if persistent storage cannot be created.
- `SQLiteStore.export_legacy_json()` creates a protected atomic compatibility snapshot for controlled rollback. It does not replace the SQLite backup and does not serialize v3-only tables.
- `.gitignore` now excludes local environment files, private keys, runtime databases, backups and logs.

All assets remain in the feature branch. None have been installed on the VPS.


## 13. Verified Railway production baseline (27 Dec 2026)

Read-only inventory is recorded in `docs/OPTIMIST_RAILWAY_PRODUCTION_BASELINE_2026-12-27.md`.

Correct production target:
- Project `superb-serenity`, ID `df8e411e-b627-44f4-ba5a-d0683169878b`.
- Environment `production`, ID `1d28a49c-3e1e-4d14-bf18-1228e8eb638d`.
- Service `OptimistBot`, ID `a99d6791-d40c-4fc2-94ea-5582af2de0c8`.
- Latest successful deployment `fe690cf0-9d09-488f-b2a8-f380d0cb5e58`, commit `0032ed967bbf34d4ab6e3d8897e5cb12212303ee`.

The separate project `Mafia` has service `Mafia-Optimisma-bot`; it is not the active Optimist production service.

The latest deployed commit includes `railway.toml` with `python optimist_entrypoint.py`. Railway Config-as-Code overrides dashboard base values for the deployment. The dashboard/base config still displays `python optimist_bot_complete_final.py`; inspect deployment-specific effective settings before changing this in future. The entrypoint uses `DATA_DIR=/data` by default.

No Volume is attached to OptimistBot. The JSON file in `/data` is therefore not guaranteed to survive a deployment. **Do not trigger another Railway deployment until the current settings file has been downloaded, hashed and validated.**

### Manual file export from Railway (not yet executed)

After verifying the Railway CLI is authenticated to the intended account, use the correct project/service only:

```bash
railway link --project df8e411e-b627-44f4-ba5a-d0683169878b --environment production --service OptimistBot
railway service files list /data
railway service files download /data/bot_settings_complete_final.json ./bot_settings_complete_final.json
sha256sum ./bot_settings_complete_final.json
python -m json.tool ./bot_settings_complete_final.json > /dev/null
```

This is a manual procedure only. It has not been run. Verify the file path with the file listing first; never assume the file exists solely because the code default points to `/data`. Store the export in a private, access-controlled location, not in Git or a public CI artifact. Do not send the JSON content or tokens in chat.

Railway documents that files outside a mounted Volume are ephemeral and do not persist across deployments. The Railway service is connected to GitHub branch `main`; automatic deployment occurs on commits unless disabled. The current autodeploy toggle state was not exposed by the read-only service description, so check the Settings UI. Configure watch paths to Optimist-specific files, or disable autodeploy and deploy manually. Do not change this production setting without a separate approved action.

The current default-branch `railway-deploy.yml` had a project/service mismatch (Mafia project ID with service name OptimistBot). The feature branch now contains a corrected manual-only workflow with an explicit `DEPLOY` confirmation. Do not merge it until the whole branch is reviewed; merging that workflow does not itself deploy because the new workflow is manual-only.

Railway Config-as-Code is scheduled to stop being supported for existing files after 1 Jan 2027. If Railway remains the fallback after that date, migrate the service configuration to the supported Infrastructure-as-Code/dashboard configuration and verify the effective start command before relying on rollback.
