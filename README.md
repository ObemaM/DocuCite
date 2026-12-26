# DocuCite RAG

Локальный поиск по версиям инструкций с проверяемыми цитатами. Учебный корпус содержит 36 синтетических редакций и 48 контрольных вопросов. Для вопроса задают коллекцию, подразделение, версию программы и дату. Сервер отбирает применимые редакции, объединяет BM25 и косинусный поиск через RRF, учитывает дополнения, ограничения и отмены. Генератор выбирает номера опор. Сервер восстанавливает точные интервалы текста. Дословное совпадение не гарантирует правильность вывода.

## Компоненты

- [Сервер](backend/README.md) – FastAPI, фоновая индексация, роли, журнал и выгрузки.
- [Клиент](frontend/README.md) – React, TypeScript и Vite.
- [Схема PostgreSQL 16](backend/app/db/schema.sql) – pgvector, полнотекстовый индекс и история редакций.
- [OpenAPI 3.1](openapi.yaml) – базовый путь `/api/v1`. UI обращается к API из браузера.

## Подготовка

В LM Studio запустите локальный сервер на порту 18080. Загрузите `qwen3.8-9b-distill-uncensored-heretic` и `text-embedding-qwen3-embedding-0.6b`. Для сравнения нужна также `text-embedding-nomic-embed-text-v1.5`. Генератор должен поддерживать структурированный JSON. Для Qwen используется `reasoning_effort=none`. Имена и адреса задаются в [.env.example](.env.example). Для контейнера проверьте доступ к LM Studio по `host.docker.internal`.

Учётные данные из примеров предназначены только для одноразового локального стенда. До ввода собственных данных замените пароли в локальных настройках и передайте соответствующие значения в окружение тестов. Не публикуйте файлы .env. Не открывайте учебный сервер в интернет.

## Docker Compose

Команды выполняются из корня проекта в PowerShell. Создавайте локальные .env только при первом запуске.

```powershell
Copy-Item .env.example .env
docker compose up -d --build
Invoke-RestMethod http://localhost:8000/api/v1/health
```

После запуска откройте http://localhost:5173. Проверка готовности должна вернуть два истинных значения. Для остановки с сохранением тома используйте `docker compose down`.

## Windows с локальным сервером

Вместо контейнеров приложения можно оставить в Docker только базу. Нужны Python 3.12 или 3.13 и Node.js с npm.

```powershell
docker compose up -d db
Set-Location backend
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe init_db.py
.\.venv\Scripts\python.exe run_server.py --host 127.0.0.1 --port 8000
```

Во втором терминале откройте `frontend`, выполните `npm ci` и `npm run dev`. Используйте адрес http://localhost:5173. Для предпросмотра на другом порту добавьте точный адрес клиента в CORS_ORIGINS. Одновременно запускайте только один исполнитель очереди для одной БД.

## Корпус и тесты

В отдельном терминале из корня репозитория подготовьте окружение. При контейнерном запуске создайте его командой `python -m venv backend/.venv`.

```powershell
$py = (Resolve-Path backend/.venv/Scripts/python.exe).Path
& $py -m pip install -r backend/requirements.txt pytest pymupdf
$env:DOCUCITE_API_URL = 'http://127.0.0.1:8000/api/v1'
& $py tests/load_corpus.py
& $py -m pytest -v tests
```

Тесты создают записи и меняют профиль коллекции. Используйте отдельную учебную базу. Для проверки выберите «Заявки», Северный филиал, 2.1 и 15.02.2027. Спросите, как повторно отправить заявку. Проверьте согласование с инженером и фиксацию исходного номера. С 01.03.2027 применяется очередь повторов.

## Четыре оси эксперимента

В том же терминале запустите [скрипт](scripts/eval/run_eval.py). При изменении стратегии или модели эмбеддингов необходимо заново построить индекс.

```powershell
Set-Location scripts/eval
& $py run_eval.py --api-url $env:DOCUCITE_API_URL --axis search --strategy heading_aware --mode hybrid --reindex --repeats 3 --save-run
& $py run_eval.py --api-url $env:DOCUCITE_API_URL --axis search --strategy heading_aware --mode dense --no-prefilter --no-graph --retrieval-only --repeats 1
& $py run_eval.py --api-url $env:DOCUCITE_API_URL --axis chunking --strategy parent_child --reindex --repeats 1
& $py run_eval.py --api-url $env:DOCUCITE_API_URL --axis models --strategy heading_aware --embedding-model text-embedding-nomic-embed-text-v1.5 --reindex --repeats 1
& $py run_eval.py --api-url $env:DOCUCITE_API_URL --axis prompt --strategy heading_aware --prompt baseline --reindex --repeats 1
```

На первой оси сравнивают bm25, dense, hybrid и hybrid_rerank с четырьмя сочетаниями двух флагов. Локальный CPU-реранкер оценивает совпадение слов, биграмм и префиксов. На второй оси доступны fixed_size, recursive_sentence, heading_aware и parent_child. Третья меняет локальные модели, четвёртая – strict и baseline. Без `--reindex` проверьте совпадение параметров с активной сборкой. Если меняли доступы, задайте `--email` и `--password` учётной записи администратора.

По умолчанию в results сохраняются условия, JSONL наблюдений и сводки JSON и CSV. `--retrieval-only` исключает генерацию. `--save-run` загружает условия и наблюдения через API. Технические метрики не заменяют проверки смысла ответов и причин отказа. Время и память зависят от стенда.
