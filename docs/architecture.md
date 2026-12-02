# SciSource
React/Vite → FastAPI → SQLAlchemy → PostgreSQL 16 + pgvector. PDF хранятся на локальном томе. Фоновый worker читает их PyMuPDF, сохраняет страницы, фрагменты и векторы. Открытый OpenAI-совместимый HTTP контракт связывает модуль ответов с выбранной LLM. Для тестов и однопользовательской разработки поддерживается SQLite.

## Контракты
Все пути начинаются с /api. Document содержит id (строка UUID), title, original_name, sha256, size_bytes, language, page_count, status, error, created_at, processed_at. Chunk содержит id, document_id, position, page, text, embedding. Номера страниц начинаются с 1. GET /documents и GET /documents/{id}/chunks возвращают массивы с limit/offset. Загрузка одного multipart file на POST /documents возвращает Document. PDF доступен по GET /documents/{id}/file#page=N. Ошибки имеют вид {"error":{"code":"...","message":"..."}}.
POST /search и /ask принимают {question, mode, document_id?, language?, limit?, offset?}. Режимы lexical, dense, hybrid, hybrid_rerank. Ответ поиска содержит results, latency_ms. Каждый результат содержит chunk_id, document_id, document_title, page, text, score, mode. Ответ /ask дополнительно содержит answer, grounded, status (answered, insufficient, unavailable), citations[{label,document_id,document_title,page,chunk_id,quote}].
SQLAlchemy объекты Document, Chunk, Base, SessionLocal определены в app.db. Маршруты модулей app.search и app.answers экспортируют router без префикса /api. Интерфейс app.providers.embed(texts: list[str]) возвращает список векторов длиной 384. Фоновый обработчик сохраняет векторы при индексации.

## Владельцы и порядок приёмки
0. Оркестратор — аудит, контракты, материалы для оценки. Исходные пользовательские файлы TASK.md и .DS_Store остаются локальными.
1. Инфраструктура — БД, миграции, API готовности, Compose, CI. Проверить миграции и запуск на пустой БД.
2. Обработка документов — фоновая обработка и ошибки, дубликаты, получение и удаление. Проверить PDF на русском и английском.
3. Поиск — провайдеры, четыре режима, фильтры. Проверить ранжирование и соответствие страниц.
4. Ответы — адаптер, проверка цитат и отказ. Проверить с тестовым провайдером и при его недоступности.
5. Интерфейс — библиотека, просмотр, поиск и источники. Проверить сборку и пользовательские сценарии.
6. Оркестратор — коллекция, разметка, сравнение на одинаковых запросах и отчёт. Демонстрационные документы — открытые англоязычные научные публикации JOSS (CC BY 4.0).
7. Оркестратор — интеграционные проверки, инструкции и ограничения. Проверить воспроизводимость с чистыми данными.

## Состояние поставки
Каркас, worker, четыре режима поиска, LLM-адаптер, веб-интерфейс и API оценки реализованы. Фактические контракты опубликованы в [справочнике API](api.md). Историю экспериментов, конфигурации и ограничения качества см. в [отчёте](../evaluation/README.md). Однопроцессный worker, физические страницы PDF и работа с доверенной общей библиотекой описаны в [ограничениях эксплуатации](limitations.md).
