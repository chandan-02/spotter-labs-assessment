# Spotter

Spotter compares truck routes using forecast weather at each checkpoint's expected arrival time. A sample trip works without an API key; live routes require a HERE API key.

## Run locally

With Docker Compose, run from the project root:

```bash
cp -n .env.example .env
docker compose up -d --build
```

Open [http://localhost:8080](http://localhost:8080). Add `HERE_API_KEY` to `.env` to enable live routes and location suggestions.

## API routes

| Method | Route | What it does |
| --- | --- | --- |
| GET | `/api/health` | Returns service status and whether live routing is configured. |
| GET | `/api/assessments/demo` | Returns a labeled sample assessment. No HERE key needed. |
| GET | `/api/locations/suggest?q=...` | Suggests locations for a query of 2–160 characters. Requires a HERE key. |
| POST | `/api/assessments` | Assesses live routes and forecast weather for a trip. Requires a HERE key. |

`POST /api/assessments` accepts JSON with `origin`, `destination`, `departure` (ISO 8601, within the next 48 hours), `loadLb` (0–100,000), and optional `spacingMiles` (10, 25, or 50; default 25).

## How it works

Spotter excludes routes with No Travel conditions, then prioritizes fewer Severe and High miles. When those exposures are equal, it balances distance against Moderate miles: one Moderate mile counts as 1.25 Low-risk miles. Travel time breaks remaining ties.

```mermaid
flowchart LR
    A[Find truck routes] --> B[Score weather at arrival times]
    B --> C[Exclude No Travel routes]
    C --> D[Fewer Severe miles]
    D --> E[Fewer High miles]
    E --> F[Distance plus 25% of Moderate miles]
    F --> G[Shorter travel time breaks ties]
```
