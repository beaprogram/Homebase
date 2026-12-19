# Homebase

Toronto housing search that combines structured filters, saved listings and natural-language questions answered from the same listing data.

[![CI](https://github.com/beaprogram/Homebase/actions/workflows/ci.yml/badge.svg)](https://github.com/beaprogram/Homebase/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/github/license/beaprogram/Homebase)](LICENSE)
[![Top language](https://img.shields.io/github/languages/top/beaprogram/Homebase)](https://github.com/beaprogram/Homebase)

## Live demo

The [public frontend preview](https://homebase-frontend-54zw.onrender.com) shows the interface. It is the interface only: listings, sign-in and AI answers need the backend, database and AI service, which did not respond when checked on December 19, 2026. The Docker Compose setup below is the reproducible way to evaluate the complete stack.

![Homebase search page with the AI question box, filters and 20 seeded Toronto listings](docs/images/search-results.jpg)

| Listing detail | Account creation |
|---|---|
| ![Listing detail page with photo, price, rooms and description](docs/images/listing-detail.jpg) | ![Account creation form](docs/screenshots/register.png) |

## What it does

- **Search and save.** Filter listings by neighbourhood, type, price and bedrooms, open a detail page, and save listings to an account (Spring Boot REST API with JWT authentication).
- **Ask in plain language.** A FastAPI service embeds the question, retrieves matching listings from PostgreSQL with pgvector, and asks Claude to answer from those listings.
- **Run without an AI key.** Demo mode answers a fixed set of example questions. Their answers were generated ahead of time and are labelled as cached, while the listings beside them come from a live pgvector search.
- **Analyse the market.** Python ingestors load Toronto Open Data and transit data, dbt models transform it, and a Streamlit dashboard reports on it.

## Key results

| Result | Measured | Source |
|---|---|---|
| Automated tests | 44 passing in CI: 20 JUnit and Mockito backend tests, 6 Vitest frontend tests, 12 pytest AI service tests, 6 pytest ingestion tests | [CI workflow](.github/workflows/ci.yml) |
| Seed data | 20 Toronto listings with coordinates, loaded by a Flyway migration | [V2__seed_listings.sql](backend/src/main/resources/db/migration/V2__seed_listings.sql) |
| End-to-end suite | 25 Playwright tests covering home, auth, search and save, listing detail, AI questions and mobile; they need the full stack and are not yet run in CI | [playwright/tests](playwright/tests) |

No retrieval-quality or latency measurements have been taken yet.

## Architecture

```mermaid
flowchart LR
    U["Web browser"] --> FE["React + TypeScript"]
    FE --> API["Spring Boot REST API"]
    FE --> AI["FastAPI retrieval service"]
    API --> DB[("PostgreSQL + pgvector")]
    AI --> DB

    INGEST["Toronto data ingestors"] --> DB
    DB --> DBT["dbt models"]
    DBT --> DASH["Streamlit analytics"]

    COMPOSE["Docker Compose"] -. local orchestration .-> FE
    COMPOSE -.-> API
    COMPOSE -.-> AI
    RENDER["Render blueprint"] -. deployment config .-> FE
    AZURE["Azure Terraform"] -. optional reference architecture .-> API
```

Solid lines are application and data flows in the code. Dotted lines are delivery configuration. The Azure resources under `infra/` are an optional reference architecture and are not deployed.

## Quick start

Requires Docker with Docker Compose. An Anthropic API key is needed only for generated AI answers.

```bash
cp .env.example .env    # add ANTHROPIC_API_KEY for AI answers
docker compose up --build
```

After the services are healthy:

- Frontend: http://localhost:3000
- Backend API docs: http://localhost:8080/swagger-ui.html
- AI service docs: http://localhost:8000/docs

Stop with `docker compose down`. Add `-v` only to delete the local database volume.

## Tests

```bash
cd backend && mvn test                                                   # 20 tests
cd frontend && npm ci && npm test && npm run build                       # 6 tests
cd ai-service && pip install -r requirements.txt && python -m pytest     # 12 tests
cd data/ingestion && pip install -r requirements.txt && python -m pytest # 6 tests
```

Current verified count: **44 tests**, passing in [CI](.github/workflows/ci.yml) on every push and pull request. The [Playwright suite](playwright/README.md) runs against a full local stack.

## Tech stack

| Layer | Tools |
|---|---|
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, Zustand |
| Backend | Java 21, Spring Boot 3.3, Spring Data JPA, Spring Security, OpenAPI |
| AI service | Python 3.12, FastAPI, sentence-transformers, Anthropic API |
| Data | PostgreSQL 16, pgvector, Flyway, dbt, Prefect, Streamlit |
| Testing | JUnit, Mockito, Vitest, Testing Library, pytest, Playwright |
| Delivery | Docker, Docker Compose, GitHub Actions, Render, Terraform |

## Project structure

```text
backend/             Spring Boot API, Flyway migrations and tests
frontend/            React application and component tests
ai-service/          FastAPI retrieval service and tests
data/ingestion/      Toronto Open Data and transit ingestors and tests
data/dbt/            Transformations and data-quality tests
data/orchestration/  Prefect flow
analytics/           Streamlit dashboard
playwright/          End-to-end browser tests
infra/               Optional Azure Terraform
docs/                Screenshots
```

## API overview

```text
POST   /api/auth/register
POST   /api/auth/login
GET    /api/listings
GET    /api/listings/{id}
GET    /api/saved-listings
POST   /api/saved-listings/{listingId}
DELETE /api/saved-listings/{listingId}

POST   /ask                    # AI service
```

The running backend serves the full OpenAPI contract at `/v3/api-docs` and Swagger UI at `/swagger-ui.html`.

## Data and analytics

Run the ingestion and transformations explicitly; no hosted nightly schedule is claimed:

```bash
cd data/ingestion
python ingest_toronto.py
python ingest_transit.py

cd ../dbt
dbt run
dbt test
```

## Deployment

`render.yaml` defines the Spring Boot service, the FastAPI service in demo mode, and a static frontend. The database is external: Neon's free PostgreSQL, which includes pgvector. Enter the database connection details and the two public service URLs (`VITE_API_BASE_URL` and `VITE_AI_SERVICE_URL`) in the Render dashboard, then check every health endpoint before sharing the site as a live demo.

`infra/` contains Terraform for an Azure reference architecture. Review `terraform plan`, cost, credentials and the target subscription before any `terraform apply`.

## Limitations

- The public frontend preview is not proof that the backing services are healthy.
- The AI answer path needs an Anthropic API key and generated embeddings.
- Semantic search returns the nearest listings with no minimum similarity. If the vector query fails, the service falls back to unranked listings, so an unrelated result is possible.
- The Prefect flow and Azure infrastructure exist as code and are not running as public infrastructure.
- The Playwright suite needs the full local stack and is not part of CI yet.

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). Do not commit `.env` files, cloud credentials, database passwords or API keys.

## License

[MIT](LICENSE).
