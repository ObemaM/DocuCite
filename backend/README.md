# DocuCite RAG — Backend (FastAPI + PostgreSQL/pgvector + LM Studio)

Серверная реализация информационной системы поиска по версионированным документам и формирования ответов с проверяемыми цитатами. Полностью реализует замороженный контракт `openapi.yaml` (63 операции, префикс `/api/v1`) и реляционную схему `backend/app/db/schema.sql` (22 таблицы, `pgvector` + `tsvector`).

## Структура

- `app/core/` — конфигурация (`config.py`), единый формат ошибок (`errors.py`), Argon2id и сессии Bearer (`security.py`)
- `app/db/` — пул `psycopg` (`pool.py`), копия DDL (`schema.sql`), инициализатор и сидер (`init_db.py`)
- `app/schemas/` — строгие Pydantic-схемы по OpenAPI 3.1.0
- `app/services/` — парсеры PDF/DOCX/MD/TXT (`parsers.py`), 4 стратегии фрагментации (`chunking.py`), клиент LM Studio (`lm_studio.py`), фоновый индексатор (`indexer.py`), RBAC и правила публикации (`access.py`), pre-filtering (`prefilter.py`), BM25 + pgvector + RRF + реранкер (`hybrid_search.py`), обход графа связей и упаковка контекста (`graph_expander.py`), верификация цитат (`citation_verifier.py`), конвейер запросов (`query_pipeline.py`, `query_serializer.py`), отчёты и экспорт JSON/XLSX/CSV (`reports.py`, `exporters.py`)
- `app/routers/` — 10 модулей маршрутизации, покрывающих все 63 операции контракта
- `../scripts/eval/` — скрипт 4-осевого вычислительного эксперимента (`run_eval.py`, `metrics.py`)

## Запуск через Docker Compose (рекомендуемый способ с pgvector)

1. Запустите Docker Desktop и локальный LM Studio (включите Local Server на порту `18080` с загруженными моделями `qwen3.8-9b-distill-uncensored-heretic` и `text-embedding-qwen3-embedding-0.6b`).
2. Из директории `repo/`:
   ```powershell
   Copy-Item .env.example .env
   docker compose up -d db backend
   ```
3. Проверьте готовность: `GET http://localhost:8000/api/v1/health`.

## Локальный запуск (без Docker для backend)

> Внимание: базе PostgreSQL требуется расширение `pgvector` (`CREATE EXTENSION vector`). В локальной службе `postgresql-x64-19` на Windows `pgvector` нужно установить отдельно либо поднять только контейнер БД: `docker compose up -d db`.

```powershell
cd .\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe init_db.py
.\.venv\Scripts\python.exe run_server.py --host 127.0.0.1 --port 8000
```

> На Windows обязательно запускайте сервер через `run_server.py` (он включает `WindowsSelectorEventLoopPolicy()`, необходимую для асинхронного пула `psycopg` 3). В Linux / Docker используется стандартный `uvicorn app.main:app`.

## Учётные записи по умолчанию (после `init_db`)

| Роль | Email | Пароль (из `.env.example`) |
|---|---|---|
| `admin` | `admin@docucite.local` | `AdminPass2026!` |
| `editor` | `editor@docucite.local` | `EditorPass2026!` |
| `employee` | `employee@docucite.local` | `EmployeePass2026!` |

Сидер также создаёт 3 подразделения (`Центральный офис`, `Северный филиал`, `Южный филиал`), 3 версии ПО (`2.0`, `2.1`, `3.0`), записи моделей LM Studio и профиль индексации `default-fixed-256`.

## Переменные окружения

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `DATABASE_URL` | `postgresql://docucite:docucite_dev_pass@localhost:5432/docucite` | Строка подключения PostgreSQL + pgvector |
| `LM_STUDIO_BASE_URL` | `http://localhost:18080/v1` | Базовый URL локального LM Studio API |
| `DEFAULT_GENERATION_MODEL` | `qwen3.8-9b-distill-uncensored-heretic` | Основной локальный генератор |
| `DEFAULT_EMBEDDING_MODEL` | `text-embedding-qwen3-embedding-0.6b` | Основная модель эмбеддингов |
| `ALT_EMBEDDING_MODEL` | `text-embedding-nomic-embed-text-v1.5` | Альтернативная модель эмбеддингов |
| `ENABLE_CPU_RERANKER` | `false` | Включить компактный CPU-скорер для `hybrid_rerank` при отсутствии reranker-модели в LM Studio |
| `SESSION_TTL_HOURS` | `8` | Срок жизни Bearer-сессии |
| `APP_TIMEZONE` | `Asia/Yekaterinburg` | Часовой пояс границ дат и отчётов |
| `CORS_ORIGINS` | `http://localhost:3000,http://localhost:5173` | Разрешённые источники для frontend |

## Вычислительный эксперимент

```powershell
cd .\scripts\eval
..\..\backend\.venv\Scripts\python.exe run_eval.py `
  --gold ..\..\tests\corpus\gold_questions.json `
  --reindex --axis search --mode hybrid --strategy fixed_size --save-run
```
