# NOCTURNE — запуск отдельного Telegram-бота

## 1. Что запускаем

NOCTURNE — самостоятельный бот для «Наследия Вампиров: Новолуние». Он не является режимом основного Optimist и не должен использовать его Telegram-токен.

Команда запуска из корня репозитория:

```bash
python nocturne_bot.py
```

Текущий runtime использует Telegram long polling (`Dispatcher.start_polling`). Значит, процесс должен непрерывно работать, иметь исходящий HTTPS-доступ к Telegram и AI-провайдеру и не терять каталог, SQLite и пользовательскую память при перезапуске.

## 2. Обязательные переменные

Минимум для старта:

```dotenv
NOCTURNE_BOT_TOKEN=<отдельный токен BotFather>
DEEPSEEK_API_KEY=<ключ StarIMG>
DEEPSEEK_BASE_URL=https://ai.starimg.ru/v1
NOCTURNE_EXPERT_VALIDATION_ENABLED=true
NOCTURNE_EXPERT_REPAIR_ATTEMPTS=1
NOCTURNE_CORE_V2_ENABLED=false
```

Без `NOCTURNE_BOT_TOKEN` или хотя бы одного AI-ключа приложение завершит запуск с понятной ошибкой.

## 3. Резервные и необязательные интеграции

- OpenRouter: `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, а для изображений отдельно `OPENROUTER_VISION_MODEL`.
- Groq: `GROQ_API_KEY`; это дополнительный текстовый fallback.
- Живой поиск: `NOCTURNE_TAVILY_API_KEY`. Без него бот продолжает отвечать по локальным материалам.
- Администрирование: `NOCTURNE_ADMIN_USER_IDS=<numeric Telegram ID>`. Получить свой ID можно командой `/myid`; администратор нужен для ручного поиска, синхронизации и проверки кандидатов.
- Личная память создателя: по умолчанию выключена. Не включать `NOCTURNE_POLINA_MEMORY_ENABLED`, пока не настроен точный список числовых owner ID и не проверена работа только в личном чате.
- Прослушивание всей групповой истории остаётся выключенным. Не включать `NOCTURNE_LISTEN_GROUP_HISTORY` без предварительного уведомления участников.

## 4. Постоянное хранилище

Для production подключить постоянный volume и вынести изменяемые файлы из эфемерной файловой системы:

```dotenv
NOCTURNE_DATABASE_PATH=/data/nocturne.sqlite3
NOCTURNE_ASSETS_DIR=/data/assets
```

`NOCTURNE_DATA_DIR` оставить указывающим на каталог `./nocturne/data` в репозитории: там лежат read-only игровые снимки, справочники и пакет знаний. SQLite, пользовательская память, очередь проверки и кэш изображений должны переживать redeploy.

## 5. Первичное наполнение Core v2

После подключения постоянного хранилища и до включения `NOCTURNE_CORE_V2_ENABLED` выполнить команды из корня репозитория:

```bash
DB=/data/nocturne.sqlite3

python -m nocturne.core_v2 --database "$DB" migrate
python -m nocturne.core_v2 --database "$DB" import-dampir
python -m nocturne.core_v2 --database "$DB" import-events --input ./nocturne/data/events.json

# Dry-run: только проверка пакета и отчёт.
python -m nocturne.core_v2.knowledge_package \
  --package ./nocturne/data/knowledge_base \
  --database "$DB"

# Применение только после проверки dry-run и резервной копии.
python -m nocturne.core_v2.knowledge_package \
  --package ./nocturne/data/knowledge_base \
  --database "$DB" --apply

python -m nocturne.core_v2 --database "$DB" verify
```

После успешной проверки включить `NOCTURNE_CORE_V2_ENABLED=true` и перезапустить отдельный сервис. Импорт идемпотентен, но это не повод включать `--apply` без просмотра отчёта. Мигратор делает SQLite backup перед первой неприменённой миграцией существующей БД; отдельную копию данных всё равно хранить.

## 6. Ограничение Railway

Этот бот сейчас запускается через long polling, а не через webhook. В текущем Railway-проекте сервис `OptimistBot` подключён к `main`, имеет другой start command, не имеет volume, а последний production deployment отмечен `FAILED` с требованием serverless для Free plan.

Поэтому не переиспользовать существующий сервис Optimist и не переключать его entrypoint на NOCTURNE. Для запуска нужен отдельный сервис с отдельным токеном и постоянным volume на always-on worker тарифе/хостинге. На serverless-only тарифе сначала потребуется отдельная реализация Telegram webhook + HTTP endpoint; одного изменения start command недостаточно.

## 7. Проверка перед приглашением в группы

1. Запустить отдельного бота в личном чате и проверить `/start`, `/status`, `/sources`, `/webstatus`.
2. Проверить обычный разговор: ответ не должен выглядеть как карточка из энциклопедии.
3. Проверить стратегический вопрос с конкретной целью/ресурсами: ответ должен дать вывод, причину и следующий шаг.
4. Проверить один вопрос с числовым расчётом, один устаревший/спорный факт и один запрос о текущем событии.
5. Проверить скриншот отдельно: поддержка Vision через gateway пока предварительная.
6. Только после этого добавить бота в тестовую группу. Групповую историю по умолчанию не сохранять.

## 8. Что не обещаем

- Нет подтверждённого официального read-only API игры.
- Архивный каталог не равен текущему игровому балансу.
- Локальная L1–L6 проверка не является независимым семантическим судьёй.
- Live web discovery зависит от отдельного Tavily API key.
- Vision должен пройти реальный тест у выбранного AI-провайдера.
