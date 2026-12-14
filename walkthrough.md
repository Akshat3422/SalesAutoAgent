# SalesAutoAgent: project walkthrough

How the project works inside: what each part does and where its code is. To install and run it, see the [README](README.md).

## 1. What it does

You give it a market keyword, such as *"EdTech India AI"*. It then:

1. **Finds companies** that match, using web search, and scores how well each one fits.
2. **Finds decision-makers** (founders, CEOs, CTOs, VPs, heads of engineering or product) and their work email addresses.
3. **Reads each company's website** to learn what the company does.
4. **Finds gaps**: the AI compares each company with the services you offer.
5. **Writes emails**: a personal email for each contact, and one company-level email for each company.
6. **Waits for you.** Nothing is sent until someone reviews, edits and approves each email in the dashboard.
7. **Sends approved emails**, as HTML with your services brochure (`Company_Services.pdf`) attached.

Each person signs up for their own account and sees only their own campaigns, companies, contacts and emails.

## 2. Architecture

```
┌────────────────────────────────────────────────────────────┐
│  React dashboard   (Vite dev server :3000, or Caddy :80)   │
└──────────────────────────────┬─────────────────────────────┘
                               │ /api/... with "Authorization: Token ..."
┌──────────────────────────────▼─────────────────────────────┐
│  Django + DRF   (:8000)                                    │
│   accounts and token sign-in · per-user data               │
│   run queue: one pipeline at a time                        │
│   LangGraph pipeline (sales/agent/graph.py)                │
│   PostgreSQL (Docker, local, or Neon)                      │
└───────────────┬───────────────────────────┬────────────────┘
                │ EMAIL_PROVIDER=microservice│ EMAIL_PROVIDER=brevo
┌───────────────▼──────────────┐   ┌────────▼───────────────┐
│ Email service (FastAPI :8001)│   │ Brevo HTTPS API        │
│ Gmail SMTP                   │   │ (used on Render)       │
└──────────────────────────────┘   └────────────────────────┘
```

## 3. Technology

| Part | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite 8, Tailwind CSS 4, Zustand, TanStack Query, Lucide icons |
| Backend | Python 3.12, Django 6, Django REST Framework (token sign-in), gunicorn, whitenoise |
| Agent | LangGraph, LangChain, Groq (model set by `GROQ_MODEL`, default `openai/gpt-oss-120b`) |
| Search and crawling | Tavily, with DuckDuckGo as a fallback; Crawl4AI with Chromium |
| Email addresses | Hunter.io |
| Sending email | FastAPI email service with Gmail SMTP, or Brevo |
| Database | PostgreSQL |

## 4. The pipeline

The pipeline is built in `build_pipeline()` in [sales/agent/graph.py](sales/agent/graph.py). It runs these steps in order:

```mermaid
flowchart TD
    START([Keyword]) --> SG[strategy_generation]
    SG --> RN[research]
    RN --> DBC[discover_buyer_contacts]
    DBC --> SC[scrape]
    SC --> HEC[hunter_enrich_contacts]
    HEC --> AGA[ai_gap_analysis]
    AGA --> ON[outreach]
    ON --> STC[send_to_companies]
    STC --> END_NODE([End: drafts wait for review])
```

| Step | What it does |
|---|---|
| `strategy_generation` | The AI turns the keyword into search queries and a picture of the ideal customer. |
| `research` | Runs the searches, cleans up the domains, skips do-not-contact companies, scores each company's fit (0–100) and saves the good ones as `Company` rows in this campaign. |
| `discover_buyer_contacts` | Searches for decision-makers at each company. Only buyer roles are kept: founder, CEO, CTO, VP, head of engineering, product or technology, and similar. It understands variants such as "Vice President" and "SVP". |
| `scrape` | Crawls each company's website and stores the pages (`DataSource`, `DataChunkProcess`). |
| `hunter_enrich_contacts` | Asks Hunter.io for email addresses and matches them to the people found, then saves `Contact` rows. |
| `ai_gap_analysis` | Compares the website with your services and fills in `Company.ai_gaps_detected` and `ai_recommendations`. |
| `outreach` | Writes a personal email for each contact (`Outreach`, `email_type="personalized"`, `status="drafted"`). |
| `send_to_companies` | Writes one company-level email per company (`email_type="bulk"`, also `drafted`). Despite its name, **it does not send anything**. |

The pipeline ends there. Approving and sending happen later, from the dashboard. `graph.py` also contains approve and send steps, but the pipeline never reaches them.

### Run queue

[sales/agent/run_queue.py](sales/agent/run_queue.py) runs **one pipeline at a time** across the whole server, because a run uses a lot of memory and the free Render plan has only 512 MB. Each user can have one run running or waiting. Other runs wait in line, and the dashboard shows each user their place in the line and an estimated start time. The estimate is the average length of the last few runs, or 20 minutes when there are no past runs. The queue is kept in memory, so a restart or deploy clears it.

## 5. Data model

| Model | Main fields |
|---|---|
| `Campaign` ([campaigns/models.py](sales/campaigns/models.py)) | `user` (owner), `name` (unique per user), `description`, `total_companies`, `total_companies_found`, `email_extracted`, `total_email_send`, `is_active`, `last_run_started_at`, `last_run_finished_at` |
| `Company` ([companies/models.py](sales/companies/models.py)) | `campaign`, `domain` (unique), `company_name`, `industry`, `ai_score`, `ai_score_reasoning`, `ai_gaps_detected`, `ai_recommendations`, `services_offered`, `crawl_status`, `do_not_contact` |
| `Contact` ([contacts/models.py](sales/contacts/models.py)) | `company`, `contact_name`, `contact_email` (unique), `contact_role`, `contact_phone`, `linkedin_url`, `source_page` |
| `Outreach` ([outreach/models.py](sales/outreach/models.py)) | `campaign`, `company`, `contact`, `email_type` (`personalized` or `bulk`), `email_subject`, `email_body`, `edited_subject`, `edited_body`, `status`, `approved_at`, `approved_by`, `sent_at` |
| `DataSource`, `DataChunkProcess` | the crawled pages, kept as a record of what the AI read |

An email's `status` goes from `drafted` to `approved` or `skipped`, and from `approved` to `sent` or `failed`.

Users are Django's built-in `User` model. A user has many campaigns, and everything else belongs to a campaign, so each API view shows only rows whose campaign belongs to the signed-in user. A company's domain is unique across the whole database: if a later campaign finds the same company, the company moves to that campaign.

## 6. The dashboard

The React app is in [frontend/](frontend/). The [frontend guide](FRONTEND_SETUP.md) has the details.

- **Sign in and sign up** (`LoginPage.tsx`)
- **Header**: start a campaign, see whether it's running or queued with its estimated start, leave the queue, sign out
- **Metrics**: companies, contacts, drafts and sent emails for the selected campaign
- **Tabs**: Campaigns, Companies, Contacts, AI Gap Analysis, Outreach (review, edit, approve, skip and send), and Logs

## 7. Sending email

[sales/agent/email_sender.py](sales/agent/email_sender.py) sends every email. `EMAIL_PROVIDER` chooses how:

- **`microservice`** (default): posts to the FastAPI service in [email_service.py](email_service.py) (`POST /api/send-email`), which sends through Gmail SMTP.
- **`brevo`**: calls Brevo's HTTPS API directly. Render's free plan blocks SMTP, so Render uses this.

Both attach `Company_Services.pdf` and add an unsubscribe header. While `EMAIL_TEST_MODE=true`, every email goes to `EMAIL_TEST_RECIPIENT` instead of the real contact.

## 8. Running it

See the [README](README.md): it covers Docker, running without Docker, every setting in `.env`, and deploying to Render or EC2. When something breaks, see the [debugging checklist](DEBUG_CHECKLIST.md).
