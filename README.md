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
cp ../.env.example ../.env   # then fill in values
uv run uvicorn app.main:app --reload
# http://localhost:8000/healthz , API docs at /docs
```

Checks (same as CI):

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy app tests && uv run pytest -q
```

## Getting an MCP test token

_TBD (milestone 2)_: `POST /api/eval/token` with a profile returns `{"token": "..."}` for use as the MCP bearer token.

## Security baseline

- Secrets only in environment variables (`.env` is git-ignored; see `.env.example`)
- Security headers, request ids, request body size cap, CORS allowlist
- API docs disabled in production; production refuses to boot with a weak `JWT_SECRET`
- CI: ruff, mypy (strict), pytest, pip-audit, gitleaks; CodeQL; Dependabot

## Deployment

_TBD (milestone 5)_: backend on Render (Singapore), Postgres on Neon (AWS Singapore), web on Vercel.
A scheduled GitHub Action pings `/healthz` every 10 minutes to keep the free Render instance awake.
