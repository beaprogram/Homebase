# Homebase

Toronto housing search that combines structured filters, saved listings and natural-language questions answered from the same listing data.

[![CI](https://github.com/beaprogram/Homebase/actions/workflows/ci.yml/badge.svg)](https://github.com/beaprogram/Homebase/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/github/license/beaprogram/Homebase)](LICENSE)
[![Top language](https://img.shields.io/github/languages/top/beaprogram/Homebase)](https://github.com/beaprogram/Homebase)

## Live demo

**[Open the demo](https://homebase-frontend-54zw.onrender.com)** to search the 20 seeded listings, filter them, create a throwaway account and save listings. It sleeps when idle, so the first visit can take up to four minutes.

The demo runs the real Spring Boot backend on an in-memory database, so accounts and saved listings disappear when it restarts. AI questions are not part of it, because they need PostgreSQL with pgvector. The Docker Compose setup below runs the complete stack.

![Homebase search page with the AI question box, filters and 20 seeded Toronto listings](docs/images/search-results.jpg)

| Listing detail | Account creation |
|---|---|
| ![Listing detail page with photo, price, rooms and description](docs/images/listing-detail.jpg) | ![Account creation form](docs/screenshots/register.png) |

## What it does

- **Search and save.** Filter listings by neighbourhood, type, price and bedrooms, open a detail page, and save listings to an account (Spring Boot REST API with JWT authentication).
- **Ask in plain language.** A FastAPI service reads price, type, bedrooms and area from the question, filters in PostgreSQL and ranks the rest with pgvector. Claude answers from those listings and cites them. An answer with an unknown listing or an unsupported number is rejected.
- **Run without an AI key.** Demo mode answers a fixed set of example questions. Their answers were generated ahead of time and are labelled as cached, while the listings beside them come from a live pgvector search.
- **Analyse the market.** Python ingestors load Toronto Open Data and transit data, dbt models transform it, and a Streamlit dashboard reports on it.

## Key results

| Result | Measured | Source |
|---|---|---|
| Automated tests | 433 in total: 37 backend, 24 frontend, 341 AI service, 6 ingestion and 25 browser tests. About 230 of the AI service tests are three checks repeated for each evaluation question | [CI workflow](.github/workflows/ci.yml) |
| Database coverage | One browse, filter, register and save workflow runs through the full backend on both PostgreSQL 16 (Testcontainers) and the in-memory demo database | [integration tests](backend/src/test/java/com/homebase/integration) |
| Seed data | 20 Toronto listings with coordinates, loaded by a Flyway migration | [V2__seed_listings.sql](backend/src/main/resources/db/migration/V2__seed_listings.sql) |
| End-to-end suite | 25 Playwright tests covering home, auth, search and save, listing detail, AI questions and mobile, run in CI against the backend's demo profile | [playwright/tests](playwright/tests) |
| Retrieval | 32 held-out questions over 20 listings, before and after adding filters: Recall@3 0.56 to 0.93, and listings that break a stated condition 74% to 0%. 30 development questions: Recall@3 0.87 to 0.91 | [Evaluation](ai-service/eval/README.md) |
| Answers without a language model | 0.44 correct on 25 questions written after the code was frozen | [Evaluation](ai-service/eval/README.md) |

Answers from the language model have not been scored yet.

The free demo was measured on December 26, 2026 from Halifax. After it had been asleep, the first search took **162 seconds** in one run and more than 190 seconds in another. The next 13 searches took 117 to 398 ms, 272 ms in the middle. The first number is what a visitor waits for, so the page now shows the time waited and keeps asking for up to five minutes.

The start itself is now shorter too. The image stores the classes that a start needs and uses only the fast compiler. In GitHub Actions, limited to 0.1 CPU and 512 MB, the backend was ready after **42 seconds instead of 181** (average of two runs each, [log](https://github.com/beaprogram/Homebase/actions/runs/52055213476)). A visitor also waits for the host to start the container, which this does not include.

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
cd backend && mvn test                                                   # 37 tests, needs Docker
cd frontend && npm ci && npm test && npm run build                       # 24 tests
cd ai-service && pip install -r requirements.txt && python -m pytest     # 341 tests, 170 of them need TEST_DATABASE_URL
cd data/ingestion && pip install -r requirements.txt && python -m pytest # 6 tests
```

Current count: **433 tests**, including the 25-test [Playwright suite](playwright/README.md), passing in [CI](.github/workflows/ci.yml) on every push and pull request. CI also runs the evaluations that need no language model and prints the results in the log.

## Tech stack

| Layer | Tools |
|---|---|
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, Zustand |
| Backend | Java 21, Spring Boot 3.3, Spring Data JPA, Spring Security, OpenAPI |
| AI service | Python 3.12, FastAPI, sentence-transformers, Anthropic API |
| Data | PostgreSQL 16, pgvector, Flyway, dbt, Prefect, Streamlit |
| Testing | JUnit, Mockito, Testcontainers, Vitest, Testing Library, pytest, Playwright |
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

The running backend serves the full OpenAPI contract at `/api-docs` and Swagger UI at `/swagger-ui.html`.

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

`render.yaml` deploys two free services: the Spring Boot API with its `demo` profile, and the static frontend.

**Why the demo has no database service.** It used Render's free PostgreSQL, which expires after 30 days. When it did, the backend could not start, and the page waited on it without an error. The `demo` profile applies the same Flyway migrations to an in-memory H2 database instead. The cost is that demo accounts do not persist and that H2 is not PostgreSQL, which is why the same integration tests run on both.

For a deployment that keeps data, leave the `demo` profile off and set `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` and `JWT_SECRET` for a PostgreSQL database with pgvector.

`infra/` contains Terraform for an Azure reference architecture. Review `terraform plan`, cost, credentials and the target subscription before any `terraform apply`.

## Limitations

- The public demo runs without PostgreSQL and without the AI service, and it forgets accounts on restart.
- The AI answer path needs an Anthropic API key and generated embeddings.
- Filters cover price, type, bedrooms, bathrooms, size and area. Anything else, such as "a pool", is matched by similarity with no minimum, so a weak match is possible. If the search itself fails, the service answers `503` instead of guessing.
- The Prefect flow and Azure infrastructure exist as code and are not running as public infrastructure.
- The Playwright suite runs in CI against the demo profile, so it does not cover live AI answers.

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). Do not commit `.env` files, cloud credentials, database passwords or API keys.

## License

[MIT](LICENSE).
