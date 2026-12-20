# Bridgit AI

AI bookkeeping assistant for MA Associates. This repo is the **standalone** Bridgit
app. It is not the MA dashboard. We connect it to that dashboard only after the
engine works.

## Track progress
Full design docs live in `docs/ai-accounting/`.

## Layout

```
apps/api   FastAPI agent backend (Railway later)
apps/web   Next.js UI (own Vercel project later)
supabase   starter SQL for a new Bridgit Supabase project
docs       plan, architecture, client scope
```

## Run locally

API:

```
cd apps/api
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy ..\..\.env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

If you see **Symfony** or another app on port 8000, something else (often Docker) owns that port.
Bridgit on `127.0.0.1:8001` avoids the clash. You can still use `http://127.0.0.1:8000/app` only when
uvicorn is on 8000 **and** nothing else is listening there.

Web:

```
cd apps/web
npm install
npm run dev
```

Health check: http://127.0.0.1:8001/health (local default port **8001** — see note above)

**URLs (local, port 8001)**

| URL | Who |
|---|---|
| http://127.0.0.1:8001/app | Client UI for Faraz / MA (password gate). `/` redirects here. |
| http://127.0.0.1:8001/board | Internal dev board (engine testing) |

Set `BRIDGIT_PASSWORD` in `.env` before using `/app`.

## Deploy API to Railway

New Project → Deploy from GitHub → `bridgit-ai`. Use the **root Dockerfile**
(it copies `apps/api`). Leave Root Directory empty unless you know you want
`apps/api` as the Docker context.

In **Variables**:

- `SUPABASE_URL` — project URL only (`https://xxxx.supabase.co`, no `/rest/v1`)
- `SUPABASE_SERVICE_ROLE_KEY`
- `ANTHROPIC_API_KEY`
- `BRIDGIT_PASSWORD` — team password for `/app`
- `BRIDGIT_ENV=production`

Health: `https://<host>/health`

After deploy:

- **Faraz / accountants:** `https://<host>/app`
- **Developers:** `https://<host>/board`

Run on Bridgit Supabase first (if not already):

```sql
alter table ai_jobs add column if not exists engine jsonb;
alter table ai_jobs add column if not exists chat jsonb;
```

Do not commit `.env`. Full trial notes: `docs/ai-accounting/36-oct25-session.md`
(and `35-oct25-faraz-trial.md`).
