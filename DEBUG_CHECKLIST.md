# Debugging checklist

Work through these in order when something doesn't work. The [README](README.md) has a short troubleshooting table; this goes into more detail.

## 1. Is everything running?

**Docker:**

```bash
docker compose ps                    # every service should be "Up"; db "healthy"
docker compose logs -f backend email # watch errors as you retry
```

**Without Docker:** you need Django (`runserver`), the email service (`uvicorn email_service:app --port 8001`, unless you send with Brevo) and `npm run dev`.

To see what is using a port on Windows:

```powershell
Get-NetTCPConnection -LocalPort 8000 -State Listen | ForEach-Object { (Get-Process -Id $_.OwningProcess).ProcessName }
```

`com.docker.backend` means Docker has it. Windows reports a port that's already in use as "You don't have permission to access that port".

## 2. Do the health checks answer?

These need no login:

| URL | Expected |
|---|---|
| `http://localhost:8000/` (or your backend's address) | `{"status": "ok", "message": "SalesAuto API is running"}` |
| `http://localhost:8000/api/agent/test/` | `{"status": "ok", "message": "Agent API is accessible"}` |
| `http://localhost:8001/api/health` | `{"status": "ok", "service": "Email Microservice", ...}` |
| `http://localhost:3000/` (dev) or `http://localhost/` (Docker) | the login page |

On Render, open the backend's `onrender.com` address. The first request after 15 idle minutes can take about a minute while it wakes up.

## 3. Is the frontend reaching the right backend?

Open the app, press **F12**, go to the **Network** tab and retry the action.

- **Request goes to `/api/...` and returns 401:** you're not signed in, or the token is from another database. Sign out and in again.
- **404 on an `/api/...` request:** check the path in [client.ts](frontend/src/api/client.ts) against the URLs in [sales/sales/urls.py](sales/sales/urls.py) and [sales/agent/urls.py](sales/agent/urls.py).
- **Error page from Vite, or "http proxy error" in its terminal:** the backend isn't on the port set in [vite.config.ts](frontend/vite.config.ts).
- **On Render, `/api` returns the app's HTML:** the `/api/*` rewrite is missing or below `/*`.

To call the API yourself from the browser console while signed in:

```javascript
const token = localStorage.getItem('auth_token');
fetch('/api/agent/status/', { headers: { Authorization: `Token ${token}` } })
  .then(r => r.json()).then(console.log);
```

## 4. The pipeline

**Check your run's status** with the snippet above. `is_running`, `queued` and `last_error` tell you where it is.

| Symptom | Cause |
|---|---|
| "You already have a campaign running or waiting in the queue" | each user can have one run at a time. Wait, or press **Leave queue** if it hasn't started |
| Run stays queued | someone else's run is in progress; the header shows the estimated start |
| Run stopped halfway | a deploy or restart stops the run and clears the queue. Start it again |
| `last_error` mentions an API | check `GROQ_API_KEY`, `TAVILY_API_KEY` and `HUNTER_API_KEY`, and their usage limits |
| Few or no contacts found | Hunter found no email addresses, or no search result named a decision-maker. Try a broader keyword |

Watch the run in the backend logs (`docker compose logs -f backend`, or the Render **Logs** tab). Each step logs lines such as `[Node 1]` and `[Node 1B]`.

## 5. Email

First, which path is in use? `EMAIL_PROVIDER` decides:

- **`microservice`** (the default) → the email service → Gmail. Needs `GMAIL` and `EMAIL_HOST_PASSWORD` (a Gmail app password), and the email service reachable at `EMAIL_MICROSERVICE_URL` (default `http://127.0.0.1:8001`).
- **`brevo`** → Brevo's API directly. Needs `BREVO_API_KEY` and `FROM_EMAIL`. Used on Render, whose free plan blocks SMTP.

While `EMAIL_TEST_MODE` is on, every email goes to `EMAIL_TEST_RECIPIENT`, and it may land in spam.

| Message | Fix |
|---|---|
| "Set BREVO_API_KEY and FROM_EMAIL to send with Brevo." | one of the two is missing where the backend runs. On Render, set both under **Environment** |
| "Brevo returned 401 … unrecognised IP address" | in Brevo, **Security → Authorised IPs**: add the addresses from Render's **Connect → Outbound** tab, or turn the check off |
| "Brevo returned 401" for another reason | the API key is wrong |
| "Brevo returned 400" | usually `FROM_EMAIL` isn't a verified sender in Brevo |
| Connection refused to port 8001 | the email service isn't running |
| SMTP authentication error | `EMAIL_HOST_PASSWORD` must be a Gmail **app password**, not your normal password |

To send a test email without the dashboard (Docker, test mode applies):

```bash
docker compose exec backend python sales/manage.py shell -c "from sales.agent.email_sender import send_email_payload as s; print(s('x@example.com', 'Test', 'Hello'))"
```

## 6. Database

| Symptom | Cause |
|---|---|
| Backend log says `connection to server at "localhost" … refused` on Render | `DATABASE_URL` is missing or misspelled |
| Data you expect isn't there | local `runserver` uses `POSTGRES_HOST` (your Windows PostgreSQL), Docker uses its own `db`, Render uses Neon. They are three separate databases |
| "relation … does not exist" | run `python sales/manage.py migrate` (Render and Docker do this on start) |
| `No module named …` | run `pip install -r requirements.txt` in your virtual environment |

To look at the Docker database: http://localhost:8080 (Adminer, server `db`), or `docker compose exec db psql -U postgres -d postgres`.

## 7. Render deploys

| Log message | Fix |
|---|---|
| `Exited with status 127`, or `sh: 1: python … not found` | set the Docker command to `sh render-start.sh` |
| `ImproperlyConfigured: Set DJANGO_SECRET_KEY` | add `DJANGO_SECRET_KEY` under **Environment** |
| `DisallowedHost` | the request's address isn't allowed. The backend's own `onrender.com` address is added automatically; add custom domains to `DJANGO_ALLOWED_HOSTS` |
| Out of memory, or restarts during a run | the free plan has 512 MB; scraping large sites can exceed it |

## Still stuck?

Collect these before asking for help:
1. the backend log around the error, from `docker compose logs backend` or Render's **Logs** tab
2. the failing request from the browser's **Network** tab: its URL, status and response
3. which setup you're using: Docker, `runserver`, or Render

Never paste the contents of `.env`; it holds your passwords and API keys.
