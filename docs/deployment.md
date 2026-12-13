# Развёртывание на облачном сервере

## Что поднимается

Docker Compose запускает:
- PostgreSQL 16 с постоянным Docker volume.
- FastAPI и веб-панель `/dashboard`.
- Опциональный owner-only Telegram-бот с командами чтения статуса, каталога, агентов, отчётов, конкурентов и Product Hunter.
- Проверку доступности контейнера через `/health`.
- Автоматическое применение Alembic migrations и синхронизацию 10 listings при старте приложения.

Старт контейнера **не вызывает MPSTATS**, не запускает аналитических агентов и не отправляет Telegram-сообщения. Сбор данных остаётся отдельной ручной операцией.

## Требования к серверу

- Linux-сервер с Docker Engine и Docker Compose plugin.
- Рекомендуемый стартовый размер: 2 vCPU, 4 GB RAM, 30+ GB SSD.
- Приватная сеть для личного доступа (рекомендуемый вариант — Tailscale на сервере и личных устройствах).
- Публичный домен, открытая регистрация и публичный reverse proxy не требуются.
- Порт приложения по умолчанию привязан к 127.0.0.1; доступ к нему организуется через приватный туннель/сеть.

## Первый запуск

В каталоге репозитория на сервере:

```bash
git clone https://github.com/Artur2100/market-parser.git
cd market-parser
git checkout feat/mpstats-ai-platform-foundation
cp .env.production.example .env
```

Сгенерируй два независимых секрета и вставь значения в `.env` вместо примеров:

```bash
openssl rand -hex 32
openssl rand -hex 32
```

Первое значение — `POSTGRES_PASSWORD`, второе — `API_ACCESS_TOKEN`. Не отправляй их в чат и не добавляй `.env` в Git. MPSTATS token пока можно оставить пустым: запуск панели его не требует.

Проверь конфигурацию и запусти:

```bash
docker compose config
docker compose up -d --build
docker compose ps
docker compose logs --tail=100 api
```

Локальная проверка на сервере:

```bash
curl http://127.0.0.1:8000/health
```

Панель доступна локально на сервере по `http://127.0.0.1:8000/dashboard`. Для личного доступа с других устройств подключи их к одной приватной сети Tailscale и используй `tailscale serve` для проксирования локального порта только внутри tailnet. Не включай Funnel и не публикуй порт 8000 в интернет. В панели введи значение `API_ACCESS_TOKEN` из серверного `.env`; сам токен не передавай в URL.

## Обновление приложения

Перед обновлением сохрани резервную копию PostgreSQL. Затем:

```bash
git pull
docker compose up -d --build
docker compose ps
```

Для резервной копии:

```bash
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > backup-$(date +%F).sql
```

Проверяй успешность создания файла и периодически тестируй восстановление резервной копии.

## Важные ограничения

- Панель предназначена только для владельца. Не настраивай публичный DNS, публичный reverse proxy, регистрацию или доступ для посторонних.
- Предпочтительный удалённый доступ — приватная сеть Tailscale; не включай публичный Funnel.
- Не выставляй PostgreSQL наружу и не открывай порт 8000 напрямую в интернет.
- `API_ACCESS_TOKEN` остаётся дополнительным вторым уровнем защиты даже внутри приватной сети.
- Не запускай массовый MPSTATS ingestion до успешной проверки одного SKU-отчёта WB и одного Ozon для Тройчатки.
- При деплое из feature branch не переключайся на `main`: изменения пока не включены в основную ветку проекта.


## Личный Telegram-бот

Заполни `TELEGRAM_BOT_TOKEN` и `TELEGRAM_CHAT_ID` в серверном `.env`. Бот сверяет chat ID до открытия базы: все остальные чаты игнорируются. Команды `/status`, `/products`, `/agents`, `/reports`, `/competitors`, `/opportunities` только читают сохранённые данные и не вызывают MPSTATS.

Запуск отдельного сервиса:
```bash
docker compose --profile telegram up -d telegram
docker compose logs --tail=100 telegram
```
Остановка:
```bash
docker compose stop telegram
```
Токен бота хранится только в серверном `.env`, не в репозитории и не в переписке.
