# Free Deployment Guide: Render (Backend) + Vercel (Frontend)

## 1. Deploy Backend on Render (Free Tier)
1. Push this folder (`vercel_webapp`) to a GitHub repository.
2. In **Render** → **New +** → **Blueprint** (or **Web Service** → **Docker**), select your repo.
   - `render.yaml` and `Dockerfile` (with `ffmpeg`) are already configured.
3. Add the secret Environment Variables in Render:
   - `DATABASE_URL`
   - `OPENROUTER_API_KEY`
   - `GCS_BUCKET` (and any Google STT/Service Account env vars from your `.env`)
   - `PUNCHIN_SHEET_URL`
   - `GDRIVE_OAUTH_TOKEN_JSON` (paste the contents of your local `config/gdrive_oauth_token.json`)
   - `WEBAPP_ADMIN_EMAIL`, `WEBAPP_ADMIN_PASSWORD`, `WEBAPP_AUTH_SECRET`
4. Deploy and copy your Render URL (e.g. `https://accredian-qa-backend.onrender.com`).
5. Test `https://YOUR-RENDER-APP.onrender.com/health` → should return `{"status":"ok","version":"2.0.0"}`.

## 2. Deploy Frontend on Vercel (Free Tier)
1. Replace `https://YOUR-RENDER-APP.onrender.com` in `vercel.json` with your actual Render URL and push.
2. In **Vercel** → **Add New Project** → import the same GitHub repository (keep Root Directory at repo root; `vercel.json` handles building `webapp/frontend`).
3. *(Recommended for >4.5 MB audio uploads)* Add Environment Variable in Vercel:
   - `VITE_API_BASE_URL` = `https://YOUR-RENDER-APP.onrender.com`
   This sends requests directly from the browser to Render so large audio uploads never hit Vercel's 4.5 MB rewrite limit.
4. Click **Deploy**.
