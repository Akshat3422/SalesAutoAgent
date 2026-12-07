# SalesAutoAgent — Comprehensive Project Walkthrough

## 1. Executive Summary

**SalesAutoAgent** is an end-to-end autonomous B2B marketing and sales outreach platform powered by multi-agent reasoning, deep web crawling, LLM gap analysis, and human-in-the-loop email orchestration.

Given a simple high-level market query or industry keyword (e.g., *"EdTech India AI"*, *"Fintech SaaS Europe"*), the platform:
1. **Researches & Discovers** prospective target company domains and evaluates their domain health.
2. **Identifies Key Decision-Makers** (CEOs, CTOs, VPs, Heads of Engineering/Product) and enriches/verifies their direct email addresses.
3. **Deeply Crawls Company Websites** using automated crawlers to capture product features, architecture, and technology stack.
4. **Performs AI Gap Analysis** comparing each company's digital footprint against predefined capabilities (e.g., HabileLabs service offerings) to uncover concrete business and technology gaps.
5. **Drafts Personalized & Bulk Outbound Campaigns** complete with hyper-relevant value propositions and mapped solutions.
6. **Provides a Modern Human-in-the-Loop Web Interface** for sales executives to review, edit, approve, or discard emails.
7. **Dispatches Rich HTML Emails with Attachments** through an isolated, high-performance email microservice.

---

## 2. High-Level Architecture

The platform follows a modular, decoupled 3-tier architecture:

```
┌────────────────────────────────────────────────────────────────────────┐
│                        React Dashboard (Port 3000)                     │
│    Vite • TypeScript • TailwindCSS 4 • Zustand • React Query           │
└─────────────────────────────────▲──────────────────────────────────────┘
                                  │ REST API / Auth Token
┌─────────────────────────────────▼──────────────────────────────────────┐
│                    Django Orchestrator & API (Port 8000)               │
│  - Django REST Framework (DRF)                                         │
│  - SQLite / PostgreSQL Relational Database                             │
│  - LangGraph State Machine Workflow Engine                             │
│                                                                        │
│   [Strategy] ➔ [Research] ➔ [Buyers] ➔ [Hunter] ➔ [Crawler]            │
│                         ➔ [Gap Analysis] ➔ [Drafting] ➔ [Approval]     │
└─────────────────────────────────▲──────────────────────────────────────┘
                                  │ HTTP Internal Payload Dispatch
┌─────────────────────────────────▼──────────────────────────────────────┐
│                  Email Microservice (FastAPI - Port 8001)              │
│  - Asynchronous SMTP Worker (SendGrid / Gmail / Custom SMTP)           │
│  - Dynamic HTML Packaging & PDF Attachment Handling                    │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Technology Stack

| Layer | Technologies Used | Description |
|---|---|---|
| **Frontend** | React 18, TypeScript, Vite, Tailwind CSS 4, Zustand, TanStack Query, Lucide Icons | Responsive modern dashboard for monitoring agent pipelines, reviewing email drafts, and inspecting company analytics. |
| **Backend & ORM** | Python 3.12, Django 5.x, Django REST Framework | Central data store, authentication, session handling, and RESTful API endpoints. |
| **Agent Framework** | LangGraph, LangChain, Groq SDK (`openai/gpt-oss-120b`) | Multi-step agent graph coordinating search, scraping, gap identification, and personalized copywriting. |
| **Web Search & Crawling** | Tavily API, DuckDuckGo Search, Crawl4AI, BeautifulSoup4 | Live web queries, DNS validation, multi-depth asynchronous web page crawling. |
| **Contact Enrichment** | Hunter.io API | Decision-maker email discovery, domain search, and deliverability verification. |
| **Email Delivery** | FastAPI, Uvicorn, Python `smtplib`, Pydantic | Dedicated asynchronous microservice for dispatching rich HTML emails with PDF collateral. |

---

## 4. LangGraph Multi-Agent Pipeline Workflow

The core intelligence resides in `sales/agent/graph.py` as a stateful graph (`AgentState`) moving through sequential and parallelized stages:

```mermaid
flowchart TD
    START([Start: User Keyword]) --> SG[Strategy Generation Node]
    SG --> RN[Research Node: DuckDuckGo / Tavily]
    RN --> DBC[Discover Buyer Contacts Node]
    DBC --> HEC[Hunter Enrich Contacts Node]
    HEC --> SN[Scrape Node: Crawl4AI / BS4]
    SN --> AGA[AI Gap Analysis Node]
    AGA --> ON[Outreach Drafting Node]
    ON --> STC[Send to Companies Node]
    STC --> CAR[Create Approval Request Node]
    CAR --> ABE[Human-in-the-Loop Approval]
    ABE --> SPE[Send Personalized / Bulk Emails via FastAPI]
    SPE --> END_NODE([End: Pipeline Completed])
```

### Detailed Node Execution:

1. **`strategy_generation_node`**:
   - Takes user keyword and uses LLM reasoning to generate targeted search queries, ideal customer profiles (ICPs), and industry-specific angles.
2. **`research_node`**:
   - Executes search queries via DuckDuckGo and Tavily.
   - Cleans domain URLs, verifies DNS resolution, and filters out non-qualifying domains.
   - Saves qualified targets into the `Company` database table.
3. **`discover_buyer_contacts_node`**:
   - Queries search engines to locate leadership and decision-makers (CTO, VP of Tech, Founder, Head of Product).
   - Generates contact profiles with names, suspected roles, and LinkedIn/web references.
4. **`hunter_enrich_contacts_node`**:
   - Queries Hunter.io API using company domains to find verified corporate email addresses and match them to discovered buyer roles.
   - Persists records into the `Contact` table.
5. **`scrape_node`**:
   - Concurrently crawls target domains up to depth 2 using Crawl4AI or BeautifulSoup.
   - Cleans HTML, extracts body text, meta tags, and feature summaries.
   - Stores raw data in `DataSource` and chunks in `DataChunkProcess`.
6. **`ai_gap_analysis_node`**:
   - Compares company crawled features with the capability catalog (e.g., HabileLabs Services PDF).
   - Identifies concrete operational bottlenecks, missing modern tech stacks, or scaling gaps.
   - Populates `Company.ai_gaps_detected` and `Company.ai_recommendations`.
7. **`outreach_node`**:
   - Generates hyper-personalized HTML outreach drafts tailored to specific buyer personas, referencing the company's exact tech gaps and potential ROI.
   - Creates `Outreach` records with `email_type="personalized"`, flagged as `status="drafted"`.
8. **`send_to_companies_node`**:
   - Generates aggregated corporate-level pitch emails (`email_type="bulk"`).
9. **`create_approval_request_node` & Human Review**:
   - Feeds all drafted emails into the approval queue for manual review and modification via the React UI.
10. **`send_personalized_email_node` & `send_bulk_generalized_email_node`**:
    - Dispatches approved emails to the FastAPI service (`http://localhost:8001/api/send-email`), including automatic attachment of the services brochure (`HabileLabs_Services.pdf`).

---

## 5. Core Data Model & Database Schema

The database uses Django ORM (SQLite for development, PostgreSQL-ready):

- **`Campaign` (`sales/campaigns/models.py`)**:
  - `name`: Campaign identifier.
  - `keyword`: Target keyword/query.
  - `status`: Execution state (`active`, `completed`, `paused`).
  - `total_companies`, `total_email_send`: Aggregated analytics.
- **`Company` (`sales/companies/models.py`)**:
  - `name`, `domain`, `website_url`.
  - `ai_score`: Relevancy score.
  - `ai_gaps_detected`: JSON/Text summary of identified pain points.
  - `ai_recommendations`: Proposed solutions.
- **`Contact` (`sales/contacts/models.py`)**:
  - `company`: Foreign key to `Company`.
  - `first_name`, `last_name`, `role`, `email`.
  - `is_verified`: Deliverability indicator from Hunter.io.
- **`Outreach` (`sales/outreach/models.py`)**:
  - `company`: FK to `Company`.
  - `contact`: FK to `Contact` (nullable for bulk).
  - `campaign`: FK to `Campaign`.
  - `email_type`: `personalized` or `bulk`.
  - `subject`, `body`: AI-generated content.
  - `edited_subject`, `edited_body`: Human-modified content.
  - `status`: `drafted` ➔ `approved` / `skipped` ➔ `sent` / `failed`.
- **`DataSource` & `DataChunkProcess`**:
  - Stores crawled HTML payloads, extracted metadata, and text chunks for auditability and RAG context.

---

## 6. Frontend Dashboard & Features

The React frontend (`/frontend`) provides an executive cockpit:
- **Metrics Bar**: Total companies scraped, contacts enriched, drafts ready for review, and delivered emails.
- **Campaign Launcher**: Modal to trigger new agent runs with custom keywords and campaign tags.
- **Pipeline Progress Tracker**: Live step-by-step indicator showing current agent execution state.
- **Personalized Approvals Tab**:
  - Side-by-side view of company context, detected gaps, and generated email.
  - Live rich-text/HTML editing for subject line and email body.
  - **Approve**, **Skip**, or **Send Now** buttons.
- **Bulk Outreach Tab**: View grouped pitches by company for broad campaign dispatches.
- **Data Tables**: Searchable, filterable views of discovered Companies, Contacts, and Audit Logs.

---

## 7. Email Microservice (`email_service.py`)

A standalone FastAPI service operating on port `8001`:
- **Endpoint**: `POST /api/send-email` and `POST /api/send-bulk-email`.
- **Packaging**: Builds MIME multipart emails with `text/html` bodies and attached sales decks (`HabileLabs_Services.pdf`).
- **Resilience**: Independent error handling, asynchronous dispatch, and decoupled failure isolation from the main Django application.

---

## 8. Step-by-Step Installation & Running Guide

### Step 1: Environment Configuration
Create a `.env` file in the root directory:
```env
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
HUNTER_API_KEY=your_hunter_api_key
TAVILY_API_KEY=your_tavily_api_key
SMTP_HOST=smtp.sendgrid.net
SMTP_PORT=587
SMTP_USER=apikey
SMTP_PASS=your_sendgrid_api_key
FROM_EMAIL=outreach@yourdomain.com
```

### Step 2: Backend (Django) Setup
```bash
cd sales
python -m venv .venv
# On Windows:
.venv\Scripts\activate
# On Linux/macOS:
source .venv/bin/activate

pip install -r requirements.txt
python manage.py makemigrations
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 8000
```

### Step 3: Email Microservice (FastAPI) Setup
In a new terminal:
```bash
# With virtual environment activated in root:
uvicorn email_service:app --host 0.0.0.0 --port 8001 --reload
```

### Step 4: Frontend (React + Vite) Setup
In a third terminal:
```bash
cd frontend
npm install
npm run dev
```

Visit **`http://localhost:3000`** in your browser, log in, and launch a campaign!
