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
3. `/sources`
4. `/webstatus`

Проверь обычный разговор, экспертный вопрос о стратегии и расчёт. Только после этого добавляй бота в тестовую группу. Групповая история по умолчанию не сохраняется.

## Важные ограничения

- Требуется Ubuntu/Debian с systemd и Python 3.11/3.12.
- Используется Telegram long polling, поэтому VPS должен оставаться включённым и иметь исходящий HTTPS-доступ.
- Vision через StarIMG пока предварительный и должен быть проверен реальным скриншотом.
- L1–L6 validator проверяет ссылки на evidence, числа, статусы и доступ к памяти; он не является независимым семантическим Judge LLM.
- Каталог Dampir остаётся историческим снимком, а не live API игры.
- Скрипт не останавливает, не обновляет и не изменяет существующий Optimist.
