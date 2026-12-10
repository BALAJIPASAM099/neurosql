# Deploying NeuroSQL

## Which host?

NeuroSQL is a long-running Flask server (sessions, a Gemini client, an
in-memory schema index, SQLite/Postgres access). That decides it:

| Host | Fit | Why |
|------|-----|-----|
| **Render** | ✅ Use this | Runs a normal Python web service, free tier, free Postgres, `render.yaml` blueprint included. |
| Vercel | ❌ | Serverless functions: no persistent process, read-only filesystem, 250 MB bundle limit (scikit-learn + numpy + reportlab are close), short timeouts for Gemini calls. |
| Netlify | ❌ | Static hosting + functions. No Python server. |

Railway, Fly.io and any Docker host also work (a `Dockerfile` is included).

## Deploy on Render (about 10 minutes)

1. **Rotate your Gemini key** if it was ever pasted in chat/email/a commit, then
   create a fresh one at <https://aistudio.google.com/apikey> (real keys start
   with `AIza`).
2. Push this project to its **own** GitHub repo. Make sure `.env` is not
   committed (`.gitignore` already excludes it) and run `git status` first.
3. Render dashboard → **New → Blueprint** → select the repo. Render reads
   `render.yaml` and creates the web service plus a Postgres database.
4. When prompted, paste `GEMINI_API_KEY`. `SECRET_KEY` is generated for you and
   `DATABASE_URL` is wired to the database automatically.
5. Open the service URL. `/healthz` should return `{"status":"ok"}`.

### Things to know on the free tier
* The service sleeps after ~15 min idle; the first request takes ~30-60 s.
* Free Postgres expires after 30 days - upgrade it or re-create it. Accounts,
  history, bookmarks etc. are stored there.
* Uploaded datasets and the sample store live on the web service's **ephemeral
  disk** and are wiped on redeploy (the sample store rebuilds itself; uploads
  must be re-uploaded). Attach a paid persistent disk to keep them.
* Keep **one** gunicorn worker (as configured): the schema index and rate
  limiter are per-process.

## Environment variables

| Name | Required | Notes |
|------|----------|-------|
| `SECRET_KEY` | yes (prod) | App refuses to boot in production without it. Also derives the key that encrypts saved DB passwords - changing it orphans saved connections. |
| `GEMINI_API_KEY` | for AI mode | Without it the app still works in Demo mode. |
| `DATABASE_URL` | recommended | Postgres URL; `postgres://` is auto-fixed. Defaults to local SQLite. |
| `FLASK_ENV` | yes | `production` turns on secure cookies, HTTPS headers, proxy trust and the connection policy below. |
| `GEMINI_DEFAULT_MODEL` / `GEMINI_COMPLEX_MODEL` | no | Override if Google retires a model name. |
| `QUERY_RATE_LIMIT` | no | AI queries per user per minute (default 30). |
| `ALLOW_ANY_SQLITE` / `BLOCK_PRIVATE_HOSTS` | no | Override the production connection policy. |

## Production connection policy

On a public server, "connect to my database" must not mean "read any file or
reach any internal host". With `FLASK_ENV=production`:
* SQLite connections are limited to the bundled sample store and the user's own
  uploaded datasets (so nobody can point at the app's own user table).
* MySQL/PostgreSQL hosts that resolve to private/loopback addresses are refused.

To let visitors query *their own* data on a hosted demo, they use **Datasets**
(CSV/Excel upload) or connect a publicly reachable MySQL/Postgres.

## Docker

```bash
docker build -t neurosql .
docker run -p 8000:8000 -e SECRET_KEY=$(openssl rand -hex 32) -e GEMINI_API_KEY=AIza... neurosql
```

## Local development
```bash
cd backend
python -m venv venv && venv\Scripts\activate      # source venv/bin/activate on macOS/Linux
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env                              # then fill in the values
python run.py                                     # http://127.0.0.1:5000
pytest tests
```
