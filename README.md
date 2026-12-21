# Twiggy Genie

Order food from any AI assistant over MCP. Three pieces:

- **Twiggy Commerce API**: restaurants, menus, carts, orders, order-status simulator (FastAPI + Postgres)
- **Twiggy MCP server**: remote Streamable HTTP at `/mcp`, bearer token per user
- **Genie**: Twiggy's own web agent (Next.js UI, Gemini agent on the same MCP tools)

> Work in progress. Sections marked _TBD_ land with later milestones.

## Repo layout

```
backend/   FastAPI app, MCP server, Genie agent, tests (Python 3.11, uv)
data/      seed dataset (120 restaurants, 3,000 dishes, 40 intents)
.github/   CI, CodeQL, Dependabot, keep-alive ping
```

## Run the backend locally

```bash
cd backend
uv sync
cp ../.env.example ../.env   # then fill in DATABASE_URL / DATABASE_URL_DIRECT
uv run alembic upgrade head  # create tables
uv run python -m scripts.seed  # load 120 restaurants, 3,000 dishes (safe to re-run)
uv run uvicorn app.main:app --reload
# http://localhost:8000/healthz , API docs at /docs
```

Checks (same as CI):

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy app tests scripts && uv run pytest -q
```

Tests need Postgres. They create a throwaway schema, run there and drop it, so they never touch
the app's tables. They use `TEST_DATABASE_URL`, else `DATABASE_URL_DIRECT`, else `DATABASE_URL`.

> On some Indian ISPs, DNS refuses `*.aws.neon.tech`. If the database host does not resolve
> locally, switch your DNS to 1.1.1.1 / 8.8.8.8. Deployed servers are not affected.

## Getting an MCP test token

```bash
curl -X POST https://<backend>/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
# -> {"token": "tg_..."}   use as:  Authorization: Bearer tg_...
```

Each call creates a fresh throwaway user with that profile (token valid 24 h, rate-limited).
`diet` is `veg | jain | eggetarian | nonveg`; common spellings (`non-veg`, `Bangalore`, `peanuts`,
`nuts`, `milk`) are normalized. Ambiguous allergens map to everything they might mean
(`nuts` → peanut + tree_nut).

Real users: `POST /api/auth/signup` or `/api/auth/login` returns a session token, then
`POST /api/me/mcp-tokens` mints a 30-day MCP token.

## Auth model

- Passwords: argon2id. Tokens: opaque `tg_` + 256 random bits; only the SHA-256 hash is stored.
- Token kinds: `session` (12 h, web), `mcp` (30 days), `eval` (24 h). Only a session can mint
  tokens or edit the profile, so a leaked MCP token can't escalate.
- Every request resolves the user from the token; no endpoint accepts a user id.
- Rate limits: signup 5/min, login 10/min, eval token 30/min, everything else 120/min per IP.

## Security baseline

- Secrets only in environment variables (`.env` is git-ignored; see `.env.example`)
- Security headers, request ids, request body size cap, CORS allowlist
- API docs disabled in production; production refuses to boot without `DATABASE_URL`
- CI: ruff, mypy (strict), pytest, pip-audit, gitleaks; CodeQL; Dependabot

## Deployment

_TBD (milestone 5)_: backend on Render (Singapore), Postgres on Neon (AWS Singapore), web on Vercel.
A scheduled GitHub Action pings `/healthz` every 10 minutes to keep the free Render instance awake.
