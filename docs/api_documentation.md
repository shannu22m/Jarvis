# JARVIS — Internal FastAPI Documentation

The internal REST API runs strictly on localhost (`http://127.0.0.1:8000` by default).
Interactive OpenAPI docs are automatically served when running at:
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

Key endpoints defined in `backend/main.py`:
- `GET /` — API health check
- `GET /api/v1/status` — CPU, RAM, disk, battery, and JARVIS state
- Conversation, memory, task, reminder, finance, and health routes backed by SQLite & `MemoryStore`.

> Note: Keep `BACKEND_HOST=127.0.0.1` so the API is never exposed to external networks.
