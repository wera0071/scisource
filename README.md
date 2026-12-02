# SciSource

Загрузите научную статью, найдите фрагменты на русском или английском и откройте PDF на странице, указанной в ответе. Для знакомства с сервисом в библиотеке есть кнопка «Загрузить коллекцию» с четырьмя статьями JOSS. Дождитесь статуса «В поиске», перейдите в «Поиск» и спросите «Which plotting library does corner use?».

![Библиотека SciSource с четырьмя обработанными статьями](docs/interface.png)

## Запуск через Docker Compose

Требуются Docker с Compose v2 и сеть для первой загрузки образов, пакетов и весов модели. Команды выполняются из корня репозитория.

```sh
cp .env.example .env
docker compose up --build -d
curl http://localhost:8080/api/ready
```

Откройте [локальную библиотеку](http://localhost:8080). При первом запуске дождитесь ответа `{"status":"ready"}`. Загрузка PDF запускает фоновое индексирование, статус виден в библиотеке. Контейнеры хранят PDF, векторы и скачанные модели в именованных томах. Для остановки выполните `docker compose down`.

**Генерация ответов.** Укажите в `.env` адрес OpenAI-совместимого сервера в `LLM_BASE_URL` (включая `/v1`), установленную у него модель в `LLM_MODEL` и при необходимости ключ в `LLM_API_KEY`. Конфигурация-пример обращается к Ollama на компьютере пользователя. В стандартном режиме `LLM_ANSWER_STYLE=extractive` модель выбирает выдержки и отдельным запросом проверяет, отвечают ли они на вопрос. Ответ сохраняет язык источника. Для ответа своими словами включите `LLM_ANSWER_STYLE=synthesis`. Если Ollama уже установлен, загрузите модель командой `ollama pull qwen2.5:7b` и обеспечьте доступность сервера из backend-контейнера. После изменения параметров выполните `docker compose up -d backend`. При отключённой LLM поиск остаётся доступен, а экран вопроса показывает фрагменты и причину сбоя. Локальный encoder скачивает веса независимо от LLM.

**Поиск.** По умолчанию работает локальная многоязычная модель FastEmbed размерности 384. Для проверки интерфейса без скачивания весов можно до первой загрузки выставить `EMBEDDING_PROVIDER=hash`. Выбор `RERANKER=coverage` использует покрытие терминов запроса в коротких окнах. `RERANKER=cross_encoder` включает модель из `RERANKER_MODEL`. Остальные параметры, включая ограничения загрузки и таймаут генерации, перечислены в [.env.example](.env.example).

## Локальный запуск без Docker

Требуются Python 3.12 и Node.js 22.12+ с npm. По умолчанию используется файл SQLite в каталоге backend. Для запуска с PostgreSQL 16+ задайте `DATABASE_URL` в формате `postgresql+psycopg://user:password@localhost:5432/scisource` и предоставьте пользователю БД возможность создать расширение vector. Локально переменные передаются через окружение процесса. Значения путей и сетевых имён в .env.example рассчитаны на Compose.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-dev.txt
cd backend
../.venv/bin/alembic upgrade head
../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Во втором терминале откройте каталог frontend и запустите Vite.

```sh
cd frontend
npm ci
npm run dev
```

Откройте адрес Vite, обычно [localhost:5173](http://localhost:5173). Запросы к `/api` проксируются на порт 8000. Интерактивная документация при таком запуске доступна по адресу [localhost:8000/docs](http://localhost:8000/docs).

## Устройство

```mermaid
flowchart LR
    UI[React и Vite] --> API[FastAPI]
    API --> DB[(PostgreSQL + pgvector)]
    API --> PDF[(Хранилище PDF)]
    Worker[Фоновый обработчик] --> PDF
    Worker --> Parser[PyMuPDF и FastEmbed]
    Parser --> DB
    API --> Retrieval[FTS, cosine, RRF и reranking]
    Retrieval --> DB
    API --> LLM[OpenAI-совместимая LLM]
```

Код API и worker находится в [backend/app](backend/app), интерфейс — в [frontend/src](frontend/src). Контракты, форматы ошибок, примеры curl и ограничения описаны в [справочнике API](docs/api.md) и [ограничениях](docs/limitations.md). Авторы и лицензии демонстрационных статей указаны в [SOURCES.md](demo_data/SOURCES.md).

## Проверки и оценка

```sh
(cd backend && ../.venv/bin/pytest -q && ../.venv/bin/ruff check app tests alembic)
(cd frontend && npm ci && npm run build)
(cd frontend && npx playwright install chromium --only-shell && npm run test:ui)
```

Backend-тесты и Playwright используют отдельные временные библиотеки и тестовый LLM-адаптер. Для проверки PostgreSQL задайте `E2E_POSTGRES_ADMIN_URL` и `TEST_SEARCH_POSTGRES_URL` на тестовый сервер с правом создавать тестовые БД. Исходные данные эксперимента на живой модели, сравнение четырёх режимов и примеры ошибок доступны в [отчёте оценки](evaluation/README.md).

На 54 размеченных вопросах dev-набора JOSS, использованного при исправлениях, гибридный поиск с реранжированием достиг Recall@5 0,979 и nDCG@10 0,910. Из 16 ответимых вопросов, выбранных для проверки живой Qwen 7B, сервис выдал 8 ответов. Все 9 ссылок в них вели к возвращённым фрагментам. На шести отрицательных вопросах зарегистрированы четыре явных отказа и две ошибки проверки цитат. Подробные результаты и неудачные конфигурации сохранены в [отчёте](evaluation/README.md).

Независимый от этих исправлений прогон охватывает три новые статьи и 60 вопросов. Отчёт включает показатели поиска и двух локальных Qwen, исходные ответы, разбор ошибок и снимки интерфейса. [Исследовательский релиз](evaluation/heldout/README.md)
