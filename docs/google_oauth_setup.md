# JARVIS — Google OAuth Setup (Dedicated Project Account Only)

> **Privacy Requirement:** Keep your **personal Gmail account disconnected** from JARVIS. Create or use a **separate, dedicated Gmail account** exclusively for JARVIS.

## 1. Install Optional Google API Dependencies
```powershell
.\.venv\Scripts\python.exe -X utf8 -m pip install -r requirements-optional.txt
```

## 2. Configure Desktop OAuth Client in Google Cloud Console
1. Sign in to Google Cloud Console with the **dedicated JARVIS project account** (do **not** enable billing — standard Gmail/Calendar APIs offer free personal quota).
2. Select your existing **`JARVIS`** project.
3. Confirm **Gmail API** and **Google Calendar API** are enabled.
4. Under **OAuth consent screen**, select **External (Testing)** and add ONLY the dedicated JARVIS Gmail address as a test user.
5. Under **Credentials → Create Credentials → OAuth client ID**, choose **Desktop app**.
6. Download the JSON file and save it locally as:
   - `config/gmail_credentials.json` (for Gmail)
   - `config/google_credentials.json` (for Calendar — separate file, separate token)
7. Confirm both files are ignored by `.gitignore` (they are). **Never commit them.**

## 3. Minimum Necessary Scopes (Default: Read-Only)
In `.env`:
```ini
GMAIL_READONLY_ONLY=true
CALENDAR_READONLY_ONLY=true
```
Sending emails and creating calendar events remain **disabled** until you explicitly set those flags to `false`, AND every send/modify action still requires interactive user approval via `PermissionManager`.

## 4. Token Storage & Disconnect
- OAuth tokens are encrypted at rest with **Windows DPAPI** (`gmail_oauth_token` and `calendar_oauth_token` stored separately in `data/.secrets/`).
- Disconnect anytime from **Dashboard → Communication Center → Disconnect Gmail / Disconnect Calendar**.
- To revoke remotely, visit the dedicated Google account's *Security → Third-party access*.
