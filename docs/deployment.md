# Развёртывание на облачном сервере

## Что поднимается

Docker Compose запускает:
- PostgreSQL 16 с постоянным Docker volume.
- FastAPI и веб-панель \`/dashboard\`.
- Проверку доступности контейнера через \`/health\`.
- Автоматическое применение Alembic migrations и синхронизацию 10 listings при старте приложения.

Старт контейнера **не вызывает MPSTATS**, не запускает аналитических агентов и не отправляет Telegram-сообщения. Сбор данных остаётся отдельной ручной операцией.

## Требования к серверу

- Linux-сервер с Docker Engine и Docker Compose plugin.
- Рекомендуемый стартовый размер: 2 vCPU, 4 GB RAM, 30+ GB SSD.
- Доменное имя, направленное на IP сервера, и TLS reverse proxy (например, Caddy или Nginx) перед приложением.
- Открывать в интернет следует только HTTPS через reverse proxy. Порт приложения по умолчанию привязан к 127.0.0.1.

## Первый запуск

В каталоге репозитория на сервере:

\`\`\`bash
git clone https://github.com/Artur2100/market-parser.git
cd market-parser
git checkout feat/mpstats-ai-platform-foundation
cp .env.production.example .env
\`\`\`

Сгенерируй два независимых секрета и вставь значения в \`.env\` вместо примеров:

\`\`\`bash
openssl rand -hex 32
openssl rand -hex 32
\`\`\`

Первое значение — \`POSTGRES_PASSWORD\`, второе — \`API_ACCESS_TOKEN\`. Не отправляй их в чат и не добавляй \`.env\` в Git. MPSTATS token пока можно оставить пустым: запуск панели его не требует.

Проверь конфигурацию и запусти:

\`\`\`bash
docker compose config
docker compose up -d --build
docker compose ps
docker compose logs --tail=100 api
\`\`\`

Локальная проверка на сервере:

\`\`\`bash
curl http://127.0.0.1:8000/health
\`\`\`

Панель после настройки HTTPS reverse proxy будет доступна по \`https://YOUR_DOMAIN/dashboard\`. В ней введи значение \`API_ACCESS_TOKEN\` из серверного \`.env\`. Сам токен не передавай в URL.

## Обновление приложения

Перед обновлением сохрани резервную копию PostgreSQL. Затем:

\`\`\`bash
git pull
docker compose up -d --build
docker compose ps
\`\`\`

Для резервной копии:

\`\`\`bash
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > backup-$(date +%F).sql
\`\`\`

Проверяй успешность создания файла и периодически тестируй восстановление резервной копии.

## Важные ограничения

- Текущий compose привязывает приложение к localhost. Для публичного доступа нужен отдельный TLS reverse proxy и DNS.
- Не выставляй PostgreSQL наружу.
- Не открывай порт 8000 напрямую в интернет.
- \`API_ACCESS_TOKEN\` — общая машинная авторизация для текущей панели, а не полноценные пользовательские аккаунты. До широкого публичного использования нужны индивидуальные сессии и управление доступом.
- Не запускай массовый MPSTATS ingestion до успешной проверки одного SKU-отчёта WB и одного Ozon для Тройчатки.
- При деплое из feature branch не переключайся на \`main\`: изменения пока не включены в основную ветку проекта.
