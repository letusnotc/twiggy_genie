# Twiggy Genie

Order food from any AI assistant over MCP. Three pieces:

- **Twiggy Commerce API**: restaurants, menus, carts, orders, order-status simulator (FastAPI + Postgres)
- **Twiggy MCP server**: remote Streamable HTTP at `/mcp`, bearer token per user
- **Genie**: Twiggy's own web agent (Next.js UI, Gemini agent on the same MCP tools)

How it is built and why: **[ARCHITECTURE.md](ARCHITECTURE.md)**.

> Work in progress. Sections marked _TBD_ land with later milestones.

![Genie flow: sign up, ask for food, watch the tool calls and cart, confirm, track the order](docs/genie-flow.gif)

_A live run: Genie searches, builds the cart and previews the order; the order is placed only after "Yes", by code rather than the model._

## Repo layout

```
backend/   FastAPI app, MCP server, Genie agent, tests (Python 3.11, uv)
web/       Next.js UI: landing page, sign-in, Genie chat, order tracking
docs/      demo GIF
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

## Run the web app locally

With the backend running on port 8000:

```bash
cd web
cp .env.example .env.local   # BACKEND_URL=http://127.0.0.1:8000
npm ci
npm run dev                  # http://localhost:3000
```

The browser never holds the API token: the Next.js server keeps it in an httpOnly cookie and forwards only an allowlist of `/api` routes.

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
- Rate limits: signup 5/min, login 10/min, eval token 30/min per IP; 20 failed logins/hour
  per account; per token 20 chats/min, 300 MCP requests/min and 120/min for the rest.
- Spending cap: Genie stops for the day at `LLM_USER_DAILY_INR` (60) per user or
  `LLM_TOTAL_DAILY_INR` (300) in total.
- `DELETE /api/me/mcp-tokens` revokes every MCP token; `DELETE /api/me` with `{password}` erases
  the account and everything in it.

## MCP server

Remote Streamable HTTP at **`/mcp`** (stateless, JSON responses), built with the official MCP
Python SDK. Every request needs `Authorization: Bearer <token>` (an eval token or a user's MCP
token); without one the server answers `401` before any MCP processing. Requests from a browser
`Origin` outside `CORS_ORIGINS` get `403`.

| Tool | What |
|---|---|
| `get_profile` | diet, allergens, city, budget, address |
| `search_restaurants` | open restaurants in the user's city with up to 3 matching dishes each (+ ETA) |
| `get_menu` | a restaurant's dishes that fit the profile |
| `get_usual` | most-ordered restaurant and dishes from past orders, checked against today's menu and profile |
| `add_to_cart` | add a dish; refuses unsafe dishes and closed restaurants |
| `update_cart_item` | set a quantity ("make it two"); 0 removes ("swap the paneer") |
| `clear_cart`, `view_cart` | |
| `preview_order` | checks the cart, returns `confirmation_id` (10 min, single use) |
| `place_order` | needs that `confirmation_id`; `acknowledge_high_value` above ₹2,000 / budget |
| `track_order`, `cancel_order` | `track_order` without an id shows the latest order |

All tools have typed input and output schemas and read-only/destructive annotations. Refusals
are tool errors whose text starts with the stable code, e.g. `unsafe_dish: ...`.

### Try it

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru"}' \
  | python -c "import sys,json;print(json.load(sys.stdin)['token'])")
npx @modelcontextprotocol/inspector   # Transport: Streamable HTTP, URL: http://localhost:8000/mcp,
                                      # Authentication: Bearer token = $TOKEN
```

Cursor (`~/.cursor/mcp.json`):

```json
{ "mcpServers": { "twiggy": { "url": "https://<backend>/mcp",
  "headers": { "Authorization": "Bearer tg_..." } } } }
```

Claude Desktop (`claude_desktop_config.json`, via the `mcp-remote` bridge):

```json
{ "mcpServers": { "twiggy": { "command": "npx",
  "args": ["mcp-remote", "https://<backend>/mcp", "--header", "Authorization:Bearer tg_..."] } } }
```

## Genie agent

`POST /api/chat` (session or eval token, not an MCP token) runs one Genie turn and streams Server-Sent Events:
`conversation`, `text_delta`, `text`, `tool_call`, `tool_result`, `cart`, `clarify`,
`preview`, `order`, `error`, `done` (with model calls, tool calls, tokens, cost in ₹, latency).
Body: `{conversation_id?, message}` or `{conversation_id, action: "confirm" | "cancel"}`.

- **Model**: Gemini (`GEMINI_MODEL`, default `gemini-3.6-flash`) via `google-genai`, thinking
  level `LOW`, retries with backoff on 429/5xx. The prompt is versioned (`PROMPT_VERSION`).
- **Same tools as everyone**: Genie connects to our own `/mcp` with the user's token, so it
  can do exactly what that user can do through any MCP client, and no more.
- **Why the confirmation lives in code**: the model is never given `place_order`. When it
  calls `preview_order`, the turn ends and the confirmation id is stored server-side with
  the conversation. Only a message the gate classifies as a bare "yes" (or the UI's confirm
  button) makes the orchestrator place the order with that stored id. "yes but make it two"
  is not a yes. Above ₹2,000 or the user's budget it asks twice. A prompt injection can't
  talk the model into ordering, because the model has no way to order.
- **Ask vs act**: the prompt tells the model to act on any concrete anchor (dish, cuisine,
  taste, price, time) and to call `ask_user` with one question only when there's nothing to go
  on. `ask_user` ends the turn in code, so it can't ask several questions in a row.
- **Injection and privacy**: restaurant-supplied text (`*_untrusted` fields), the delivery address
  and the confirmation id are stripped before tool results reach the model, and the server-side guardrails still apply whatever the model does.
- **Limits**: at most `AGENT_MAX_STEPS` (8) model calls per message; 20 chat requests per
  minute per token; messages up to 2,000 characters; conversations keep the last 60 turns.
- **Readable trace**: every `tool_result` carries a one-line `summary` ("Searched for paneer,
  under ₹300 → 4 restaurants"), shown as "What Genie did" and saved with the chat.
- **Preference memory**: "my usual" calls `get_usual`, which works from past orders (cancelled
  ones don't count). Reordering still goes through the cart checks, a preview and a yes.
- **Hinglish**: Genie answers in the language of the latest message. The app's own sentences
  (confirmations, refusals) switch too, and "haan" / "nahi" count as yes and no.
- **Time of day**: the browser sends its time zone; Genie and the chat page's picks suggest
  breakfast, lunch, snacks, dinner or late-night food for the user's local hour (default: India).
- **Analysis page**: the numbers come from database queries over the user's own orders. One Gemini
  call then writes a few cards from those totals: no name, address or email is sent, and it can
  only recommend a dish the code already checked. Calories and protein are
  Gemini's estimates per typical serving, asked for once and saved in
  [`nutrition.json`](backend/app/services/nutrition.json) (the dataset has none). The result is reused until the next order.
- History is stored server-side (`conversations` table), so a client can't forge a "yes".

Tests drive the orchestrator with a scripted fake model, so the rules above are verified
without depending on what an LLM decides.

## Commerce API

All endpoints take `Authorization: Bearer <token>` (session, MCP or eval token).

| Method | Path | What |
|---|---|---|
| GET | `/api/restaurants` | search: `query, cuisine, veg_only, max_price, min_rating, max_eta_minutes, min_spice, max_spice, avoid_allergens, limit` |
| GET | `/api/restaurants/{id}/menu` | menu with per-dish ETA (`max_eta_minutes` optional) |
| GET / DELETE | `/api/cart` | view / clear the cart |
| POST | `/api/cart/items` | add `{dish_id, quantity, avoid_allergens?, replace_cart?}` |
| PUT | `/api/cart/items` | set `{dish_id, quantity}` (0 removes): "make it two" |
| POST | `/api/orders/preview` | returns a `confirmation_id` (10 min, single use) |
| POST | `/api/orders` | place `{confirmation_id, acknowledge_high_value?}` |
| GET | `/api/orders`, `/api/orders/{id}` | list / track |
| GET | `/api/orders/{id}/events` | live tracking (Server-Sent Events): `order` on every change until delivered or cancelled |
| GET | `/api/suggestions` | dishes for the time of day (`time_zone`, e.g. `Asia/Kolkata`) |
| GET | `/api/insights` | order statistics for the analysis page (`time_zone`) |
| POST | `/api/insights/story` | Genie's cards about them (5 per minute) |
| GET | `/api/orders/usual` | the usual, as in `get_usual` |
| POST | `/api/orders/{id}/cancel` | cancel (only while PLACED or ACCEPTED) |

Refusals come back as `{"error": "<code>", "detail": "..."}` with stable codes:
`unsafe_dish`, `restaurant_closed`, `cart_has_other_restaurant`, `empty_cart`,
`invalid_confirmation`, `confirmation_used`, `confirmation_expired`, `cart_changed`,
`high_value_needs_ack`, `not_cancellable`, `not_found`.

**Guardrails live in code** ([`services/guardrails.py`](backend/app/services/guardrails.py)), not in a prompt:

- Diet: veg → veg dishes; jain → veg and Jain-friendly; eggetarian → veg or egg; nonveg → any.
  Allergens: no overlap with the profile's (plus any added in chat; those can only add).
  Checked in search, menu, add to cart, preview *and* again at place (the profile may change).
- Confirmation id: random, single use (row lock), 10-minute expiry, bound to the user and a
  hash of the exact cart. Any cart change after the preview invalidates it.
- Above ₹2,000 or above the user's budget, `place` also needs `acknowledge_high_value: true`.
- The delivery address always comes from the profile; no tool input can change it.
  Restaurant descriptions are returned as `description_untrusted`.
- Closed restaurants (`is_open: false`) can't be added, previewed or ordered.

**ETA** = slowest dish's prep time + travel (haversine distance at 20 km/h + 5 min handling).
Search only returns open restaurants in the user's city.

**Order simulator**: status is derived from `placed_at`, no background jobs (survives restarts):
PLACED → ACCEPTED (1 min) → PREPARING (2 min) → OUT_FOR_DELIVERY (2 + prep) → DELIVERED (ETA).
`SIM_SPEED=10` makes it 10× faster for demos.

## Security baseline

- Secrets only in environment variables (`.env` is git-ignored; see `.env.example`)
- Security headers, request ids, request body size cap, CORS allowlist
- API docs disabled in production; production refuses to boot without `DATABASE_URL`
- CI: ruff, mypy (strict), pytest, pip-audit, gitleaks; CodeQL; Dependabot

## Deployment

_TBD (milestone 5)_: backend on Render (Singapore), Postgres on Neon (AWS Singapore), web on Vercel.
A scheduled GitHub Action pings `/healthz` every 10 minutes to keep the free Render instance awake.
