# NOCTURNE — разовая новогодняя публикация 2027

Цель: отправить открытку и полный текст в группу «Архив Алой Луны» 1 января 2027 года в 00:00 по Москве (UTC+3).

## Файлы

- Открытка: `nocturne/assets/new-year-2027.png`
- Текст: `nocturne/data/broadcasts/new-year-2027.html`
- Скрипт отправки: `deploy/nocturne_newyear_2027.py`
- systemd: `deploy/systemd/nocturne-newyear-2027.service` и `deploy/systemd/nocturne-newyear-2027.timer`

Telegram ограничивает подпись к фотографии 1024 символами, поэтому скрипт отправляет два последовательных сообщения: открытку с короткой подписью, затем полный текст. Файл состояния защищает от дублирования уже отправленной части при ручном повторном запуске.

## Настройка на VPS

1. На VPS проверить рабочую копию:

   ```bash
   cd /opt/nocturne
   git status --short
   git branch --show-current
   ```

   Обновлять её командой `git pull --ff-only origin deploy/nocturne-launch` только если рабочее дерево чистое и текущая ветка уже `deploy/nocturne-launch`. Если ветка другая или есть локальные изменения, не переключать ветку и не делать reset: сначала определить фактическую production-ветку.
2. Загрузить открытку в репозиторий по пути `nocturne/assets/new-year-2027.png`.
3. После безопасного обновления перезапустить только `nocturne.service`, чтобы команда `/myid` начала показывать ID чата. OPTIMIST не трогать.
4. В группе «Архив Алой Луны» отправить Ноктюрну `/myid`. Из ответа скопировать строку «ID этого чата».
5. В приватный EnvironmentFile, который использует работающий `nocturne.service`, добавить:
   `NOCTURNE_NEW_YEAR_CHAT_ID=-100...`
   Для конкретной форумной темы дополнительно задать `NOCTURNE_NEW_YEAR_THREAD_ID=...`. Если публикация должна идти в общий чат, вторую переменную не задавать. В `nocturne-newyear-2027.service` строка `EnvironmentFile=` должна указывать на тот же файл (в шаблоне репозитория это `/etc/nocturne/nocturne.env`).
6. Перед копированием oneshot unit сравнить `systemctl show -p User -p Group nocturne.service` с `User=` и `Group=` в `nocturne-newyear-2027.service`; они должны совпадать. Затем установить и активировать таймер:

```bash
sudo cp /opt/nocturne/deploy/systemd/nocturne-newyear-2027.service /etc/systemd/system/
sudo cp /opt/nocturne/deploy/systemd/nocturne-newyear-2027.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now nocturne-newyear-2027.timer
systemctl list-timers --all | grep nocturne-newyear-2027
```

Проверить настройки календаря:

```bash
systemd-analyze calendar '2026-12-31 21:00:00 UTC'
```

## Время

В расписании используется абсолютное время UTC: 31 декабря 2026, 21:00 UTC = 1 января 2027, 00:00 UTC+3 (Москва). Серверу не требуется совпадать по часовому поясу с пользователем.

## Проверка и повтор

До полуночи можно отдельно проверить наличие файлов и переменных окружения. Не запускай oneshot service вручную до времени публикации, иначе он отправит поздравление сразу. После успешной отправки состояние сохранится в `/var/lib/nocturne/new-year-2027-state.json` и повторные запуски не продублируют уже доставленное сообщение.

Таймер одноразовый, `Persistent=false`: если VPS будет выключен ровно в момент запуска, публикация не уйдёт позднее автоматически.
