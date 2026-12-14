# SalesAutoAgent

An AI agent for B2B outreach. Give it a keyword such as *EdTech India AI* and it finds matching companies, identifies their decision-makers, reads their websites, spots where your services fit, and drafts personalised emails. Nothing is sent until you approve it.

## Features

- **Accounts:** users sign up and sign in. Each user sees only their own campaigns, companies, contacts and emails.
- **Agent pipeline:** research → buyer contacts → website scraping → email lookup → gap analysis → email drafts.
- **Approval workflow:** review, edit, skip or approve each draft before it is sent.
- **Run queue:** one pipeline runs at a time. Further runs wait their turn, with queue position, estimated start time and time remaining.
- **Test mode:** on by default. Every email goes to one test address instead of real contacts.

## How it fits together

```
Browser ──► Frontend (React) ──/api──► Backend (Django + agent pipeline) ──► PostgreSQL
                                              │
                                              ├──► Groq (LLM), Tavily / DuckDuckGo (search), Hunter (emails)
                                              └──► Email: Gmail via the email service, or Brevo API
```

| Part | Folder or file | Built with |
|---|---|---|
| Frontend | [frontend/](frontend/) | React 19, Vite, TailwindCSS 4, Zustand, React Query |
| Backend and API | [sales/](sales/) | Django 6, Django REST Framework, token login |
| Agent pipeline | [sales/agent/graph.py](sales/agent/graph.py) | LangGraph, Groq, Tavily (DuckDuckGo fallback), Hunter, crawl4ai + Chromium |
| Run queue | [sales/agent/run_queue.py](sales/agent/run_queue.py) | in-process queue, one run at a time |
| Email service | [email_service.py](email_service.py) | FastAPI, Gmail SMTP. Used by local Docker only |
| Email sender | [sales/agent/email_sender.py](sales/agent/email_sender.py) | sends through the email service or Brevo's API |

The frontend always calls `/api` on its own address. What forwards those calls depends on where it runs: the Vite dev server ([vite.config.ts](frontend/vite.config.ts)), Caddy in Docker ([Caddyfile](frontend/Caddyfile)), or a rewrite rule on Render.

## The pipeline

| Step | What it does |
|---|---|
| Strategy | turns your keyword into search queries |
| Research | finds company websites and scores how well each fits |
| Buyer contacts | finds sales, growth or marketing heads, or the CEO or founder |
| Scrape | reads each company's website with a headless browser |
| Hunter enrich | looks up the contacts' email addresses |
| AI gap analysis | matches each company's gaps to the services in `Company_Services.pdf` |
| Outreach | drafts a personalised email per contact |
| Send to companies | drafts one summary email per company for bulk sending |

The pipeline only creates drafts. Emails are sent when you approve them in the dashboard.

## Data model

```
User (Django's auth_user)
 └─ 1 : many ─ Campaign
                └─ 1 : many ─ Company
                               ├─ 1 : many ─ Contact
                               └─ 1 : many ─ Outreach (one email, to one contact)
```

| Table | Key fields |
|---|---|
| `campaigns_campaign` | `id` (primary key), `user`, `name` (unique per user), totals, `last_run_started_at`, `last_run_finished_at` |
| `companies_company` | `domain` (unique), `company_name`, `ai_score`, `ai_gaps_detected`, `ai_recommendations`, `campaign` |
| `contacts_contact` | `contact_name`, `contact_role`, `contact_email`, `linkedin_url`, `company` |
| `outreach_outreach` | `email_type` (`personalized` or `bulk`), `status` (`drafted`, `approved`, `sent`, `failed`, `skipped`), edited subject and body, `campaign` |

A company is stored once per website domain. If two campaigns find the same company, it moves to the most recent one.

## Running locally

### Option A: Docker (recommended)

You need Docker Desktop.

```bash
cp .env_example .env     # then fill it in, see Configuration below
docker compose up -d --build
```

| Address | What it is |
|---|---|
| http://localhost/ | the app. Sign up, or create an admin user (below) |
| http://localhost/admin/ | Django admin |
| http://localhost:8001/docs | email service API docs |
| http://localhost:8080 | Adminer, a database viewer (server `db`) |
| `localhost:5433` | PostgreSQL, for pgAdmin or DBeaver |

These ports only accept connections from your own computer.

Useful commands:

```bash
docker compose exec backend python sales/manage.py createsuperuser
docker compose logs -f backend email
docker compose up -d --build      # after changing code
```

Rebuilding restarts the backend, which stops any campaign that is running.

### Option B: without Docker

You need Python 3.12, Node.js 20 or newer, and PostgreSQL. Run these from the repository root.

```bash
python -m venv venv
venv\Scripts\activate          # Windows; on macOS or Linux: source venv/bin/activate
pip install -r requirements.txt
playwright install chromium

python sales/manage.py migrate
python sales/manage.py runserver 8000
```

In a second terminal, start the email service, unless you send with Brevo:

```bash
uvicorn email_service:app --port 8001
```

In a third terminal, start the frontend:

```bash
cd frontend
npm install
npm run dev                    # http://localhost:3000
```

The frontend's dev server forwards `/api` to port 8000. If Docker is also running, it already uses ports 8000 and 8001: stop it, or run Django on another port and change `target` in [vite.config.ts](frontend/vite.config.ts) to match.

## Configuration

Settings come from `.env` in the repository root. [.env_example](.env_example) lists them all.

| Setting | Needed | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | yes, unless `DJANGO_DEBUG=true` | a long random value |
| `DJANGO_DEBUG` | | `true` only for local development |
| `DJANGO_ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` | on a server | your domain or IP |
| `DATABASE_URL` | hosted database | a connection string, e.g. from Neon. Replaces the `POSTGRES_*` settings |
| `POSTGRES_DB_NAME`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` | local database | used when `DATABASE_URL` is not set |
| `GROQ_API_KEY` | yes | the language model |
| `TAVILY_API_KEY` | recommended | web search; DuckDuckGo is the fallback |
| `HUNTER_API_KEY` | yes | finding email addresses |
| `EMAIL_PROVIDER` | | `microservice` (default: Gmail via the email service) or `brevo` |
| `GMAIL`, `EMAIL_HOST_PASSWORD` | with `microservice` | Gmail address and app password |
| `BREVO_API_KEY`, `FROM_EMAIL` | with `brevo` | API key, and a sender address verified in Brevo |
| `EMAIL_TEST_MODE` | | `true` (default) sends every email to the test address |
| `EMAIL_TEST_RECIPIENT` | | the test address |
| `COMPANY_NAME` | | your company name, used in prompts and email signatures |

Keep `EMAIL_TEST_MODE=true` until you are ready to email real people. Never commit `.env`.

## Deployment

### Render (free plan)

The backend runs as a free Docker web service and the frontend as a free static site. The database is on [Neon](https://neon.tech) and email goes through [Brevo](https://www.brevo.com), because Render's free plan blocks SMTP. [render.yaml](render.yaml) describes both services.

1. **Neon:** create a project and copy its connection string.
2. **Brevo:** verify a sender address and create an API key.
3. **Backend:** create a Render web service from this repository.
   - Runtime: Docker. Root directory: empty. Docker command: `sh render-start.sh`
   - Environment: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=false`, `DATABASE_URL`, `EMAIL_PROVIDER=brevo`, `BREVO_API_KEY`, `FROM_EMAIL`, `EMAIL_TEST_MODE`, `EMAIL_TEST_RECIPIENT`, and the API keys.
   - [render-start.sh](render-start.sh) applies migrations, collects static files and starts the server on each deploy.
4. **Admin user:** set `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_EMAIL` and `DJANGO_SUPERUSER_PASSWORD` and deploy. Then delete the password variable. Users can also sign up in the app.
5. **Frontend:** create a Render static site.
   - Root directory: `frontend`. Build command: `npm ci && npm run build`. Publish directory: `dist`. Environment: `NODE_VERSION=24`.
   - Under **Redirects/Rewrites**, add in this order:
     1. `/api/*` → `https://<your-backend>.onrender.com/api/*` (Rewrite)
     2. `/*` → `/index.html` (Rewrite)
6. **Brevo IP check:** in Brevo, under **Security → Authorised IPs**, add the addresses from your backend's **Connect → Outbound** tab in Render, or turn the check off.

Limits of the free plan:
- The backend sleeps after 15 minutes without visitors and takes about a minute to wake up.
- It has 512 MB of memory, so only one pipeline runs at a time.
- A deploy or restart stops the run in progress and clears the queue.

### A single server (EC2 or similar)

Docker Compose runs the whole stack on one server, with HTTPS through Caddy. See [DEPLOY.md](DEPLOY.md). On a server, remove the `adminer` service and the local-only `ports` entries from [docker-compose.yml](docker-compose.yml).

## API overview

All endpoints except sign-up and login need an `Authorization: Token <token>` header.

| Endpoint | Purpose |
|---|---|
| `POST /api/auth/signup/` | create an account; returns a token |
| `POST /api/auth/login/`, `POST /api/auth/logout/`, `GET /api/auth/user/` | sign in, sign out, current user |
| `GET, POST /api/campaigns/` | your campaigns |
| `GET /api/campaigns/{id}/stats/` | one campaign's numbers |
| `GET /api/companies/`, `/api/contacts/`, `/api/outreach/` | your data, read-only; filter with `?campaign=<id>` |
| `POST /api/agent/trigger/` | start a run, or join the queue |
| `GET /api/agent/status/` | your run: running, queue position, time estimates |
| `POST /api/agent/queue/cancel/` | leave the queue |
| `GET /api/agent/approvals/` | personalised drafts waiting for review |
| `POST /api/agent/approvals/{id}/approve/`, `.../edit/`, `.../skip/` | act on one draft |
| `GET /api/agent/bulk-queue/`, `POST /api/agent/send-bulk/` | review and send bulk emails |
| `GET /api/dashboard/stats/` | your dashboard numbers |

## Troubleshooting

| Problem | Cause and fix |
|---|---|
| `runserver`: "You don't have permission to access that port" | the port is in use, usually by Docker. Use another port, e.g. `runserver 8002` |
| `No module named 'whitenoise'` (or another module) | run `pip install -r requirements.txt` in your virtual environment |
| Render deploy exits with status 127 | set the Docker command to `sh render-start.sh` |
| Render backend connects to `localhost` | `DATABASE_URL` is missing or misspelled in Render |
| "Set BREVO_API_KEY and FROM_EMAIL" | one of the two is missing where the backend runs |
| Brevo 401 "unrecognised IP address" | authorise Render's outbound IPs in Brevo, see Deployment step 6 |
| "You already have a campaign running or waiting" | each user can have one run at a time; wait, or leave the queue |
