# Frontend guide

The dashboard in [frontend/](frontend/) is a React 19 app written in TypeScript, built with Vite and styled with TailwindCSS 4. For running the whole project, see the [README](README.md).

## Run it for development

You need Node.js 20 or newer, and the backend running on port 8000 (Docker or `runserver`).

```bash
cd frontend
npm install
npm run dev          # http://localhost:3000
```

Other commands:

| Command | What it does |
|---|---|
| `npm run build` | type-checks, then writes the production files to `dist/` |
| `npm run preview` | serves `dist/` locally to check a build |
| `npm run lint` | runs ESLint |

## How it reaches the backend

Every API call goes to `/api/...` on the frontend's own address ([client.ts](frontend/src/api/client.ts)). The app never contains the backend's address. Whatever serves the frontend forwards those calls:

| Where | Forwarded by | To |
|---|---|---|
| `npm run dev` | Vite, `server.proxy` in [vite.config.ts](frontend/vite.config.ts) | `http://localhost:8000` |
| Docker | Caddy, [Caddyfile](frontend/Caddyfile) | `backend:8000` |
| Render | the static site's rewrite rule `/api/*` | your backend's `onrender.com` address |

So the browser only ever talks to one address, and no CORS setup is needed.

To use a backend on another port during development, change `target` in [vite.config.ts](frontend/vite.config.ts) and restart `npm run dev`. Docker's backend uses port 8000, so a local `runserver` usually needs another port, such as 8002.

`VITE_API_BASE` can override the `/api` prefix at build time, but none of the setups above need it.

## Code layout

```
frontend/src/
├── main.tsx, App.tsx       entry point; shows LoginPage until signed in
├── api/client.ts           every backend call, with its response type
├── hooks/useApi.ts         React Query hooks: polling, triggers, mutations
├── store/
│   ├── authStore.ts        token and user, saved in localStorage
│   └── campaignStore.ts    active campaign, workflow steps, logs
├── components/
│   ├── LoginPage.tsx       sign in and create account
│   ├── Header.tsx          keyword search, Run Campaign, queue status, sign out
│   ├── CampaignModal.tsx   choose or create a campaign before a run
│   ├── WorkflowSidebar.tsx pipeline steps
│   ├── MainPanel.tsx       tabs: Campaigns, Companies, Contacts, AI Gap Analysis, Outreach, Logs
│   ├── *Tab.tsx            one file per tab
│   └── MetricsPanel.tsx    dashboard numbers
└── types/index.ts          shared types
```

## Signing in

- **Sign in** and **create account** both call the backend (`/api/auth/login/`, `/api/auth/signup/`) and receive a token.
- [authStore.ts](frontend/src/store/authStore.ts) keeps the token in `localStorage`, and every request sends it as `Authorization: Token <token>`.
- Signing out clears the token, the React Query cache and the selected campaign, so the next person on the same browser sees none of the previous user's data.

## Pipeline status and the queue

[useApi.ts](frontend/src/hooks/useApi.ts) polls `GET /api/agent/status/` every 3 seconds.

| Field | Meaning |
|---|---|
| `is_running` | **your** run is in progress |
| `queued`, `queue_position` | your run is waiting, and its place in line |
| `estimated_start_seconds` | about how long until your run starts |
| `estimated_remaining_seconds` | about how long your running run has left |
| `pipeline_busy`, `queue_length` | someone's run is in progress, and how many are waiting |

The header shows these as **Pipeline Active · about 12 min left**, **#2 in queue · starts in about 35 min** with a **Leave queue** button, or **Ready**. The workflow sidebar's step-by-step progress is inferred from the campaign's numbers as they grow, because the backend doesn't report individual steps.

## Production build

`npm run build` writes plain HTML, JavaScript and CSS to `dist/`. Vite isn't running in production, so its proxy setting doesn't apply there.

- **Docker:** [frontend/Dockerfile](frontend/Dockerfile) builds the app and serves it with Caddy.
- **Render:** a static site with root directory `frontend`, build command `npm ci && npm run build`, publish directory `dist`, and `NODE_VERSION=24`. Add the rewrites `/api/*` → backend, then `/*` → `/index.html`, in that order. The app has a single page, so the second rule only makes any other path load it too.

## Troubleshooting

| Problem | Likely cause |
|---|---|
| Every API call fails in dev, and the terminal shows "http proxy error" | the backend isn't running on the port in `vite.config.ts` |
| Calls reach the wrong backend | `vite.config.ts` still points at Docker's port 8000 |
| 401 on every call | the saved token is invalid, for example after switching databases; sign out and in again |
| Sign-in works locally but not on Render | the `/api/*` rewrite is missing, or comes after `/*` |
| A change doesn't appear | restart `npm run dev` after editing `vite.config.ts`; rebuild for Docker or Render |
