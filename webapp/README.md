# Accredian Sales Call QA — React + FastAPI Webapp

This folder contains the new React + FastAPI migration isolated from the existing Streamlit application.

## Structure

- `webapp/backend/` — Standalone FastAPI server (`main.py` + `routes.py`) reusing the existing `src/` pipeline, HITL, catalog, sheet, and report log services.
- `webapp/frontend/` — React 19 + TypeScript + Vite + Tailwind CSS v4 frontend with a blue accent theme.

## Running in Development

### 1. Start the Python Backend (from project root)

```bash
uvicorn webapp.backend.main:app --reload --port 8000
```

Interactive API docs: http://localhost:8000/docs

### 2. Start the React Frontend

```bash
cd webapp/frontend
npm install
npm run dev
```

Frontend runs at http://localhost:5173 and proxies `/api` and `/health` requests to `http://127.0.0.1:8000`.

## Admin Login

Sign in at the login screen using:
- **Email:** `admin@accredian.com`
- **Password:** `admin123`

To customize credentials, add these optional variables to your `.env`:
```env
WEBAPP_ADMIN_EMAIL=your-admin@accredian.com
WEBAPP_ADMIN_PASSWORD=your-strong-password
WEBAPP_ADMIN_NAME=Your Name
WEBAPP_AUTH_SECRET=a-long-random-secret
```

## Report Storage Backend (`db` vs `gdrive`)

Developers can choose where generated QA reports are saved and read from (including **Report Logs**, **Executive Dashboard**, and **Sales Rep Analysis**):

```env
REPORT_STORAGE_BACKEND=db        # 'db' (default), 'gdrive', or 'both'
GDRIVE_REPORTS_FOLDER_ID=1aTkLgWWiFE419cVEvil3XXnxaPjkuZnc
GDRIVE_OAUTH_CLIENT_PATH=active_report_drive_saving.json
GDRIVE_OAUTH_TOKEN_PATH=config/gdrive_oauth_token.json
GDRIVE_OAUTH_EMAIL=harshita.sharma01@accredian.com
```

### One-time Google Drive Authorization
1. In Google Cloud Console for `active_report_drive_saving.json`, ensure `http://localhost:8765/` (or `http://localhost:8000/api/storage/gdrive/callback`) is listed under **Authorized redirect URIs**.
2. Run:
   ```bash
   python3 scripts/authorize_gdrive.py
   ```
   and sign in with `harshita.sharma01@accredian.com`. This saves a refresh token to `config/gdrive_oauth_token.json` (or paste its JSON into `GDRIVE_OAUTH_TOKEN_JSON` in cloud deployments).
3. Optional: migrate existing `report_logs` rows to Drive with:
   ```bash
   python3 scripts/migrate_reports_to_gdrive.py
   ```

## Production Build

```bash
cd webapp/frontend
npm run build
```

When `webapp/frontend/dist` exists, `uvicorn webapp.backend.main:app --port 8000` serves both the API and the built React app from a single server.
