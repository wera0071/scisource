# HTTP API SciSource

Адреса ниже начинаются с `/api`. При локальном запуске Uvicorn интерактивная документация FastAPI доступна на порту backend по пути `/docs`, схема OpenAPI — по пути `/openapi.json`.

| Метод | Путь | Результат |
| --- | --- | --- |
| GET | `/health` | `{"status":"ok"}` при работающем процессе |
| GET | `/ready` | `{"status":"ready"}` при доступной таблице документов, иначе 503 |
| POST | `/documents` | Multipart-поле `file`, код 202 и карточка документа |
| POST | `/demo` | Код 202 и объект `documents` с карточками демонстрационных PDF |
| GET | `/documents` | Список карточек в порядке от новых к старым |
| GET | `/documents/{id}` | Карточка с состоянием обработки |
| GET | `/documents/{id}/chunks` | Фрагменты в порядке чтения. Поле `page` начинается с 1 |
| GET | `/documents/{id}/file` | Исходный PDF. Добавьте `#page=2` к ссылке для открытия второй страницы в PDF-просмотрщике браузера |
| DELETE | `/documents/{id}` | Код 204 после удаления |
| POST | `/search` | Объект `results` и время поиска в `latency_ms` |
| POST | `/ask` | Ответ, статус, источники, найденные фрагменты и задержка |
| GET | `/evaluation/datasets` | Доступная разметка |
| POST | `/evaluation/runs` | Запуск оценки в фоне |
| GET | `/evaluation/runs/{id}` | Состояние и результат оценки |

Списки документов и фрагментов принимают `limit` от 1 до 200 (по умолчанию 50) и `offset` от 0. Повторная загрузка тех же байтов возвращает существующую карточку с тем же `id`. Опросите `/documents/{id}` до состояния `ready` или `failed`. В последнем случае причину содержит поле `error`.

```sh
curl -F file=@demo_data/documents/corner.pdf http://localhost:8080/api/documents
curl -X POST http://localhost:8080/api/demo
curl -X POST http://localhost:8080/api/search -H 'Content-Type: application/json' \
  -d '{"question":"scatterplot matrix","mode":"hybrid_rerank","language":"en","limit":3}'
curl -X POST http://localhost:8080/api/ask -H 'Content-Type: application/json' \
  -d '{"question":"Which Python library does corner use?","mode":"hybrid"}'
```

Поиск и вопросы принимают текст длиной 1–2000 символов, опциональные `document_id`, `language` (`ru` или `en`), `limit` (1–50, по умолчанию 5), `offset` (0–950) и `mode`. Доступны `lexical`, `dense`, `hybrid` и `hybrid_rerank`. Поле `score` отражает выбранный режим. Дополнительные поля показывают оценки участников поиска, если они вычислялись.

При `answered` текст содержит метки `[1]`, `[2]` со ссылками на элементы массива `citations`. В каждом элементе есть точная цитата, ID документа, ID фрагмента и страница PDF. При `insufficient` ответ содержит причину отказа. При `unavailable` сервис возвращает результаты поиска и сообщение об ошибке генерации. Все три состояния — успешные ответы HTTP. Некорректный запрос возвращает HTTP 422, неподдерживаемый тип файла — 415, превышение лимита — 413, неизвестный документ — 404. Ошибки содержат объект `{"error":{"code":"...","message":"..."}}`.

Для оценки сначала загрузите демоколлекцию и дождитесь обработки. Выполните POST `/api/evaluation/runs` с JSON `{"dataset":"joss"}`, затем опрашивайте GET `/api/evaluation/runs/{id}` до состояния `completed` или `failed`. Одновременно выполняется один запуск.
