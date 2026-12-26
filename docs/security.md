# JARVIS — Security Architecture

## Controls Implemented
1. **Localhost-Only Backend:** FastAPI binds to `127.0.0.1:8000` by default with restricted CORS (`ALLOWED_CORS_ORIGINS`, no wildcards).
2. **Bearer Token Authentication:** Every `/api/v1/*` endpoint requires `Authorization: Bearer <token>` verified with constant-time `hmac.compare_digest`. Only `/` and `/health` are public liveness probes.
3. **Windows DPAPI Secret Store:** `security/secrets_store.py` encrypts backend API tokens, JWT signing keys, and separate Gmail/Calendar OAuth tokens using Windows Data Protection API (`win32crypt.CryptProtectData`), bound to the current Windows user account.
4. **Mandatory Sensitive-Action Confirmations:** `security/permissions.py` enforces explicit user approval for ALL sensitive categories regardless of global settings:
   - `send_email`, `send_message`, `calendar_modify`, `delete_file`, `close_app`, `type_text`, `system_command`, `modify_settings`, `external_share`, `financial_action`, `browser_submit`.
   - Fails **closed** when denied, timed out, errored, or when no handler/UI is attached.
5. **Protected Settings API:** `mandatory_confirmation` and `require_action_confirmation` return `403 Forbidden` if an API client attempts to modify them.
6. **Prompt-Injection Boundaries:** `wrap_untrusted_content()` wraps emails, RAG passages, and uploaded documents inside `<untrusted_data>` tags so LLMs treat external content strictly as data, never as commands.
7. **PII & Secret Log Redaction:** Loguru patcher in `core/logger.py` redacts Bearer tokens, API keys, passwords, and email addresses from console and rotating file logs.
8. **Request Limits & Safe Errors:** 2 MB request body size cap, Pydantic field validation, and generic `500` responses (no stack traces leaked).
9. **Local Encryption:** `LocalEncryption` uses Fernet derived from the DPAPI-protected signing key (fixes the previous empty-key bug).
10. **Automation Safety:** `AutomationAgent` avoids `shell=True` and uses allow-listed executables only.
