# NOCTURNE — запуск на собственном VPS через Termius

## Что запускается

NOCTURNE — отдельный Telegram-бот, самостоятельный процесс и systemd-служба. Основной Optimist не останавливается и не перенастраивается. Бот использует отдельный токен BotFather, собственную SQLite-базу и постоянный каталог данных.

Проверенная ветка исходников: `integration/nocturne-unified-20261220`.

## Установка на Ubuntu / Debian

Подключись к уже купленному VPS в Termius по SSH под пользователем с `sudo`. Выполни одну команду:

```bash
curl -fsSL https://raw.githubusercontent.com/Lixoy1/optimist-bot/integration/nocturne-unified-20261220/deploy/install-nocturne-vps.sh | sudo bash
```

Скрипт:
- устанавливает Git, Python и системные зависимости;
- создаёт отдельного пользователя `nocturne`;
- клонирует только NOCTURNE из тестированной release-ветки в `/opt/nocturne`;
- создаёт изолированное Python-окружение;
- устанавливает зависимости;
- создаёт отдельную БД в `/var/lib/nocturne/nocturne.sqlite3`;
- мигрирует Core v2, импортирует каталог Dampir и события;
- сначала проверяет curated knowledge package в dry-run, затем импортирует его и проверяет целостность БД;
- устанавливает systemd unit и включает автозапуск после перезагрузки;
- не запускает бота до настройки секретов.

Скрипт рассчитан только на чистую установку в свободный путь `/opt/nocturne`. Он проверяет наличие точки входа, манифеста базы знаний и Core v2 после клонирования и намеренно откажется перезаписывать уже существующий каталог. Это не сценарий обновления действующего VPS и не сценарий миграции существующих SQLite-баз.

## Автоматическое обновление уже работающего VPS через GitHub Actions

Рабочая Core v2 установка использует отдельные неизменяемые релизы в `/opt/nocturne/releases/<commit>`. Для неё нельзя запускать `deploy/update-nocturne-vps.sh`: этот скрипт предназначен для Git-checkout layout и намеренно откажется работать с release-based установкой.

После однократной настройки GitHub Actions обновляет VPS автоматически после каждого успешного CI push в `integration/nocturne-unified-20261220`. Сначала завершается полный тестовый workflow на Python 3.11 и 3.12, затем деплой запускает тот же транзакционный Core v2 controller, который проверяет release SHA, зависимости, тесты, сохранность данных, SQLite integrity и readiness. Старый релиз и резервная копия базы сохраняются; при ошибке переключение откатывается.

### Однократное подключение VPS

Выполни в Termius один раз под пользователем с sudo (IP замени только при смене адреса VPS):

```bash
curl -fsSL https://raw.githubusercontent.com/Lixoy1/optimist-bot/integration/nocturne-unified-20261220/ops/install_nocturne_actions_access.sh -o /tmp/install_nocturne_actions_access.sh
sudo bash /tmp/install_nocturne_actions_access.sh 31.77.158.112
```

Скрипт:
- устанавливает root-owned deploy wrapper и узкое правило sudoers только для него;
- создаёт отдельный Ed25519 ключ GitHub Actions;
- добавляет ключ в `authorized_keys` с forced command и `restrict`: shell, PTY и port forwarding не разрешены;
- не останавливает и не перезапускает NOCTURNE, не меняет env-файл и базу;
- выводит значения для четырёх GitHub Actions repository secrets.

В GitHub открой **Settings → Secrets and variables → Actions** и создай:
- `NOCTURNE_VPS_HOST` — IP VPS;
- `NOCTURNE_VPS_USER` — `optimist`;
- `NOCTURNE_VPS_SSH_KEY` — весь выведенный приватный ключ;
- `NOCTURNE_VPS_KNOWN_HOSTS` — выведенную строку host key.

Приватный ключ копируй только в GitHub Secret. Не отправляй его в чат и не сохраняй в репозитории. Деплой-ключ ограничен одной командой `deploy <commit-sha>`.

Если секреты ещё не созданы, CI всё равно выполнит тесты, а deploy job явно отметит, что обновление VPS пропущено. После добавления всех четырёх секретов в **Repository secrets** открой **Actions → NOCTURNE tests → Run workflow**, выбери ветку `integration/nocturne-unified-20261220` и запусти новый workflow. Секреты должны быть доступны как `secrets.NOCTURNE_VPS_HOST`, `secrets.NOCTURNE_VPS_USER`, `secrets.NOCTURNE_VPS_SSH_KEY` и `secrets.NOCTURNE_VPS_KNOWN_HOSTS`. В нём сначала пройдут тесты Python 3.11 и 3.12, затем автоматически выполнится деплой точного проверенного commit. Следующие push и слияния в integration будут обновлять VPS автоматически.


## Автопубликация игровых новостей в группах

Автопубликация отделена от напоминаний и по умолчанию выключена для каждой группы. Администратор группы включает её командой `/news on`; статус — `/news`; отключение — `/news off`.

NOCTURNE публикует только свежие (не старше 48 часов) официальные игровые объявления, прогнозы и новости об обновлениях/новых механиках, а также сообщения с распознанными событиями. Обычные гайды, бытовые сообщения и рекламные посты остаются в базе кандидатов, но не рассылаются автоматически.

Перед публикацией LLM делает самостоятельный короткий пересказ голосом Ноктюрна. Если пересказ не получен, пост не публикуется. В сообщении сохраняется ссылка на исходную публикацию и пометка типа источника. Прогноз сообщества не называется официальным событием.

Повторы подавляются на уровне каждой группы. Для одинаковых событий ключ строится по названию и временному окну/ожидаемой дате, поэтому копии из разных каналов не должны создавать несколько сообщений. Для новостей учитывается нормализованный исходный текст, а не изменчивый текст AI-пересказа.

## Живые игровые источники и календарь

Публичные Telegram-превью каналов `@gov_announcements`, `@academyvam`, `@dampirology`, `@draculachest`, `@gameofvampiresfan`, `@fangameofvampires` и `@gameofvampirestwilight` опрашиваются автоматически раз в 15 минут. Давать боту права администратора в этих каналах не требуется. Это управляется отдельной переменной `NOCTURNE_COMMUNITY_FEEDS_ENABLED=true` и не зависит от `NOCTURNE_SYNC_ENABLED`, который управляет синхронизацией гайдов и истории версий.

В Telegram проверь:
1. `/calendar` — точные игровые окна, прогнозы следующей ротации и ожидаемые события без точного времени;
2. обычный игровой вопрос о том, что идёт сейчас или ожидается завтра;
3. включённые игровые напоминания — только подписанные чаты получают уведомления;
4. `/news on` в группе — подключить автопубликацию свежих игровых новостей и событий (управляет только администратор группы).

В серверных логах смотри `NOCTURNE_PUBLIC_FEED`, `NOCTURNE_EVENT_RADAR` и `NOCTURNE_METRICS_SNAPSHOT`. Сводная статистика использования остаётся внутренней; команды `/usage` для игроков нет.

## Секреты и первый запуск

Открой приватный env-файл:

```bash
sudo nano /etc/nocturne/nocturne.env
```

Заполни минимум две переменные:
- `NOCTURNE_BOT_TOKEN` — отдельный токен нового Telegram-бота от @BotFather;
- `DEEPSEEK_API_KEY` — API-ключ используемого StarIMG gateway.

Ключ Tavily необязателен: без него бот использует локальную базу. OpenRouter/Groq можно добавить как резервных провайдеров.

Сохрани файл и запусти:

```bash
sudo systemctl start nocturne
sudo systemctl status nocturne --no-pager
```

Логи:

```bash
sudo journalctl -u nocturne -f
```

Управление:

```bash
sudo systemctl restart nocturne
sudo systemctl stop nocturne
sudo systemctl enable nocturne
```

## Пути и изоляция

| Что | Путь |
|---|---|
| Исходники | `/opt/nocturne` |
| Python venv | `/opt/nocturne/.venv` |
| SQLite + память + review queue | `/var/lib/nocturne/nocturne.sqlite3` |
| Assets / image cache | `/var/lib/nocturne/assets` |
| Private env | `/etc/nocturne/nocturne.env` |
| systemd unit | `/etc/systemd/system/nocturne.service` |

Ни один токен не хранится в Git. Env-файл имеет права `0640`, владельца root и группу службы. Процесс работает от отдельного непривилегированного пользователя.

## Проверка в Telegram

После запуска открой личный чат нового бота:
1. `/start`
2. `/status`
3. `/calendar`
4. `/webstatus`

Проверь обычный разговор, экспертный вопрос о стратегии и расчёт. Только после этого добавляй бота в тестовую группу. Групповая история по умолчанию не сохраняется.

## Важные ограничения

- Требуется Ubuntu/Debian с systemd и Python 3.11/3.12.
- Используется Telegram long polling, поэтому VPS должен оставаться включённым и иметь исходящий HTTPS-доступ.
- Vision через StarIMG пока предварительный и должен быть проверен реальным скриншотом.
- L1–L6 validator проверяет ссылки на evidence, числа, статусы и доступ к памяти; он не является независимым семантическим Judge LLM.
- Каталог Dampir остаётся историческим снимком, а не live API игры.
- Скрипт не останавливает, не обновляет и не изменяет существующий Optimist.
