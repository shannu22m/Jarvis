# JARVIS — Internal FastAPI Documentation

The internal REST API runs strictly on localhost (`http://127.0.0.1:8000` by default) with restricted localhost-only CORS and a 2 MB request size limit.

## Authentication
- Public liveness probes only: `GET /` and `GET /health`.
- **All `/api/v1/*` endpoints** require `Authorization: Bearer <token>` (stored encrypted via Windows DPAPI).
- Retrieve the local token for debugging:
  ```powershell
  .\.venv\Scripts\python.exe -c "from security.auth import get_api_token; print(get_api_token())"
  ```
- Protected settings (`mandatory_confirmation`, `require_action_confirmation`) return `403 Forbidden` on write attempts.

Interactive OpenAPI docs when running:
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

Key endpoint groups: `/api/v1/auth/verify`, `/api/v1/status`, `/api/v1/chat`, `/api/v1/conversations`, `/api/v1/tasks`, `/api/v1/reminders`, `/api/v1/finances`, `/api/v1/health-logs`, `/api/v1/memories` (incl. `PUT`/`DELETE`/`search`), `/api/v1/activities`, `/api/v1/settings`.
