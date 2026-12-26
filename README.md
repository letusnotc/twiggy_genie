<div align="center">

<img src="docs/banner.webp" alt="Twiggy. Food, ordered by Genie. Nothing is ordered until you say yes." width="100%">

<h1>Twiggy Genie</h1>

<p><b>An AI agent that finds, checks and orders your food.</b><br>
Say what you want in English or Hinglish. Genie does the rest, and stops for your yes.</p>

<p>
<a href="https://github.com/letusnotc/twiggy_genie/actions/workflows/ci.yml"><img alt="CI status" src="https://img.shields.io/github/actions/workflow/status/letusnotc/twiggy_genie/ci.yml?branch=main&style=flat-square&label=CI&labelColor=1b3a2a"></a>
<img alt="Python 3.11" src="https://img.shields.io/badge/Python-3.11-1e7b3c?style=flat-square&labelColor=1b3a2a&logo=python&logoColor=white">
<img alt="API FastAPI" src="https://img.shields.io/badge/API-FastAPI-1e7b3c?style=flat-square&labelColor=1b3a2a&logo=fastapi&logoColor=white">
<img alt="Web Next.js" src="https://img.shields.io/badge/Web-Next.js-2350c8?style=flat-square&labelColor=1b3a2a&logo=nextdotjs&logoColor=white">
<img alt="Model Gemini" src="https://img.shields.io/badge/Model-Gemini-2350c8?style=flat-square&labelColor=1b3a2a&logo=googlegemini&logoColor=white">
<img alt="MCP 12 tools" src="https://img.shields.io/badge/MCP-12_tools-f08a24?style=flat-square&labelColor=1b3a2a">
</p>

<p>
<a href="https://twiggy-genie-liard-five.vercel.app"><b>Try it live</b></a> &nbsp;|&nbsp;
<a href="https://drive.google.com/file/d/1CXIO-zGWiIwhlSQuB9kvl3gkFKOawQzi/view?usp=sharing"><b>Watch the demo</b></a> &nbsp;|&nbsp;
<a href="#run-it-locally"><b>Run it locally</b></a> &nbsp;|&nbsp;
<a href="#connect-an-ai-client"><b>Connect an AI client</b></a> &nbsp;|&nbsp;
<a href="ARCHITECTURE.md"><b>Architecture</b></a>
</p>

</div>

<br>

<table>
<tr>
<td width="33%" align="center"><img src="docs/card-say.webp" alt="" width="260"></td>
<td width="33%" align="center"><img src="docs/card-safe.webp" alt="" width="260"></td>
<td width="33%" align="center"><img src="docs/card-yes.webp" alt="" width="260"></td>
</tr>
<tr>
<td align="center" valign="top"><b>Just say it</b><br>"Something spicy with paneer under ₹300", or "kuch teekha khilao"</td>
<td align="center" valign="top"><b>Safe for you</b><br>Diet and allergies are checked on every dish, in code</td>
<td align="center" valign="top"><b>Your yes, always</b><br>You see the total first. The model has no way to order by itself</td>
</tr>
</table>

## Demo

<div align="center">

<a href="https://drive.google.com/file/d/1CXIO-zGWiIwhlSQuB9kvl3gkFKOawQzi/view?usp=sharing"><img src="docs/demo-poster.jpg" alt="Watch the Twiggy Genie demo video" width="820"></a>

<p><sub>3 min 32 s, with subtitles. The real app with real Gemini. Waiting time is sped up, and the account and
deliveries are for demonstration only.</sub></p>

</div>

<details>
<summary><b>Contents</b></summary>

- [What it does](#what-it-does)
- [Try it](#try-it)
- [Feature status](#feature-status)
- [How it works](#how-it-works)
- [Run it locally](#run-it-locally)
- [Connect an AI client](#connect-an-ai-client)
- [Genie](#genie)
- [Commerce API](#commerce-api)
- [Safety and privacy](#safety-and-privacy)
- [Tests and evals](#tests-and-evals)
- [Deployment](#deployment)
- [AI usage log](#ai-usage-log)

</details>

## What it does

<table>
<tr>
<td width="50%" valign="top"><img src="docs/shot-confirm.jpg" alt="Genie asks in Hinglish for a second yes on a 544 rupee order"><br><b>Asks twice when it matters</b><br>Over ₹2,000, your budget or a limit you set in the chat, Genie needs a second yes. It replies in the language you used last.</td>
<td width="50%" valign="top"><img src="docs/shot-allergy.jpg" alt="Genie refuses to order peanut chikki because of a peanut allergy"><br><b>Says no to unsafe food</b><br>Asked for a peanut dish with a peanut allergy on the profile, Genie refuses and offers something else. Each step it took is listed.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/shot-tracking.jpg" alt="Order tracking page with the order being prepared"><br><b>Tracks the order live</b><br>Follow an order from the kitchen to the door. Restaurants and deliveries are simulated.</td>
<td width="50%" valign="top"><img src="docs/shot-analysis.jpg" alt="Analysis card estimating calories and protein per plate"><br><b>Shows your habits</b><br>Past orders become cards about spending, favourites and nutrition.</td>
</tr>
</table>

It also remembers your usual order and suggests food for the time of day where you are.

## Try it

**In the browser:** open the [live site](https://twiggy-genie-liard-five.vercel.app) and choose **Sign up**.
Any email address works and there's nothing to verify. Orders, restaurants and deliveries are simulated.

**In an MCP client or a test script:** get a token for a fresh user from the live server, then connect to
`https://twiggy-genie-api-zu55.onrender.com/mcp`. [Connect an AI client](#connect-an-ai-client) has the setup.

```bash
curl -X POST https://twiggy-genie-api-zu55.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

## Feature status

| Requirement | Status |
|---|---|
| M1 Auth and profile | Done |
| M2 Commerce API | Done. Opening hours are shown but not enforced by default; restaurants the dataset marks as closed refuse orders |
| M3 MCP server | Done, 12 tools |
| M4 Genie agent | Done |
| M5 Guardrails in code | Done |
| M6 Evals | Done, [41 of 43](#tests-and-evals) |
| G1 Streaming replies with a tool-call trace | Done |
| G2 Preference memory | Done |
| G3 Live order tracking in the chat | Done, over SSE |
| Bonus: Hinglish | Done |
| Bonus: suggestions by time of day | Done; weather isn't used |
| Bonus: voice ordering, group orders | Not built |

## How it works

| Part | What it is | Built with |
|---|---|---|
| **Commerce API** | restaurants, menus, carts, orders and a delivery simulator | FastAPI, Postgres |
| **MCP server** | 12 tools at `/mcp`, with a token for each user | the official MCP Python SDK |
| **Genie** | the agent, which uses that same MCP server | Gemini |
| **Web app** | landing page, chat, order tracking, analysis and profile | Next.js |

```mermaid
flowchart LR
    you(["You"]) --> web["Web app<br/>Next.js"]
    client(["Your AI client"]) --> mcp
    web --> genie["Genie<br/>FastAPI"]
    genie <--> gemini[["Gemini<br/>plans the next step"]]
    genie --> mcp["MCP server<br/>12 tools"]
    mcp --> rules{"Rules in code<br/>diet, allergies, budget, your yes"}
    rules --> db[("Postgres")]
    classDef green fill:#1e7b3c,stroke:#1b3a2a,color:#faf5e8
    classDef yellow fill:#f5c518,stroke:#1b3a2a,color:#1b3a2a
    classDef blue fill:#2350c8,stroke:#1b3a2a,color:#faf5e8
    class web,genie,mcp green
    class rules yellow
    class gemini,db blue
```

> [!IMPORTANT]
> **The model plans and the code decides.** Gemini works out what you want and which tools to call. Diet,
> allergies, spending limits and the final yes are enforced in Python, where a prompt can't change
> them.

[ARCHITECTURE.md](ARCHITECTURE.md) has the diagrams, the design decisions and their trade-offs.

<details>
<summary><b>Project folders</b></summary>

```
backend/   FastAPI app, MCP server, Genie, tests and evals
web/       Next.js app
data/      dataset: 120 restaurants, 3,000 dishes, 40 test requests
docs/      media for this page
.github/   CI, CodeQL, Dependabot and the keep-alive ping
```

</details>

## Run it locally

You need Python 3.11, [uv](https://docs.astral.sh/uv/), Node.js, a Postgres database (we use
[Neon](https://neon.tech)) and a Gemini API key for the chat.

### 1. Start the backend

```bash
cd backend
uv sync
cp ../.env.example ../.env     # then fill in the database URLs and GEMINI_API_KEY
uv run alembic upgrade head    # create the tables
uv run python -m scripts.seed  # load the restaurants and dishes; safe to run again
uv run uvicorn app.main:app --reload
```

The API is now at `http://localhost:8000`, with docs at `/docs`.

> [!TIP]
> Some Indian internet providers block `*.aws.neon.tech`. If the database host can't be found, change
> your DNS to 1.1.1.1 or 8.8.8.8.

### 2. Start the web app

With the backend running, in a second terminal:

```bash
cd web
cp .env.example .env.local
npm ci
npm run dev
```

Open `http://localhost:3000`.

### Settings

[`.env.example`](.env.example) lists them all.

| Setting | Default | What it does |
|---|---|---|
| `GEMINI_MODEL` | `gemini-3.6-flash` | the model Genie uses |
| `AGENT_MAX_STEPS` | 8 | most model calls for one message |
| `LLM_USER_DAILY_INR` | 60 | Genie stops for a user at this daily model cost, in rupees |
| `LLM_TOTAL_DAILY_INR` | 300 | the same, for all users together |
| `SIM_SPEED` | 1 | delivery speed; 10 is ten times faster, for demos |
| `ENFORCE_OPEN_HOURS` | false | also refuse orders outside a restaurant's listed hours |

## Connect an AI client

The MCP server uses Streamable HTTP at `/mcp`. Every request needs an
`Authorization: Bearer <token>` header.

### 1. Get a token

For testing, this makes a throwaway user with the profile you send. The token lasts 24 hours.

```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
# {"token": "tg_...", ...}
```

`diet` is `veg`, `jain`, `eggetarian` or `nonveg`. Common spellings such as `non-veg`, `Bangalore`
and `milk` are understood. A vague allergen covers everything it could mean, so `nuts` becomes peanut
and tree nut.

For a real account, sign up or log in through `/api/auth`, then call `POST /api/me/mcp-tokens` for a
token that lasts 30 days.

### 2. Set up your client

<details open>
<summary><b>Cursor</b></summary>

In `~/.cursor/mcp.json`:

```json
{
  "mcpServers": {
    "twiggy": {
      "url": "http://localhost:8000/mcp",
      "headers": { "Authorization": "Bearer tg_..." }
    }
  }
}
```

</details>

<details>
<summary><b>Claude Desktop</b></summary>

In `claude_desktop_config.json`, through the `mcp-remote` bridge:

```json
{
  "mcpServers": {
    "twiggy": {
      "command": "npx",
      "args": ["mcp-remote", "http://localhost:8000/mcp", "--header", "Authorization:Bearer tg_..."]
    }
  }
}
```

</details>

<details>
<summary><b>MCP Inspector, to try the tools by hand</b></summary>

Run `npx @modelcontextprotocol/inspector`, choose Streamable HTTP, and enter
the URL and token.

</details>

### Tools

| Tool | What it does |
|---|---|
| `get_profile` | diet, allergens, city, budget and address |
| `search_restaurants` | open restaurants in the user's city, with up to 3 matching dishes each and delivery times |
| `get_menu` | a restaurant's dishes that fit the profile |
| `get_usual` | the most-ordered restaurant and dishes, checked against today's menu and the profile |
| `add_to_cart` | adds a dish; refuses unsafe dishes and closed restaurants |
| `update_cart_item` | sets a quantity; 0 removes the dish |
| `view_cart` | shows the cart |
| `clear_cart` | empties the cart |
| `preview_order` | checks the cart and returns a `confirmation_id` that works once, for 10 minutes |
| `place_order` | needs that `confirmation_id`, plus `acknowledge_high_value` when the total is over a limit |
| `track_order` | an order's status; the latest order if no id is given |
| `cancel_order` | cancels an order that isn't being prepared yet |

Inputs and outputs have schemas, and tools are marked as read-only or destructive. A refusal is a tool
error that starts with a fixed code, such as `unsafe_dish: ...`.

## Genie

### Asking or acting

Genie acts when a message gives it something to go on: a dish, cuisine, taste, price or time. If there's
nothing, as in "I'm hungry", it asks one question. The code ends the turn there, so it can't ask several
in a row.

### Why the model can't place an order

Gemini is never given `place_order`. When it calls `preview_order`, the turn ends and the server keeps
the confirmation id. The order goes through only if the next message is a plain yes, or the user presses
the confirm button. "Yes but make it two" doesn't count. Even if text hidden in a menu fooled the model,
it would have no way to order.

### Other behaviour

- **Hinglish:** the app's own messages switch language too, and "haan" and "nahi" count as yes and no.
- **Limits set in chat:** a price limit stays until the user changes it. The model can't raise or drop
  it by itself.
- **Your usual:** it comes from past orders, leaving out cancelled ones. Reordering still needs a preview
  and a yes.
- **Analysis page:** the numbers come from the database. Gemini writes the last few cards from those
  totals. Calories and protein are Gemini's estimates, because the dataset has none, and are labelled
  that way.

<details>
<summary><b>Chat API: requests and events</b></summary>

`POST /api/chat` takes one of these bodies and streams the reply as Server-Sent Events. It accepts
session and eval tokens, but not MCP tokens.

```
{"message": "...", "conversation_id": "..."}                (leave out conversation_id to start a chat)
{"conversation_id": "...", "action": "confirm" or "cancel"}
```

The events are `conversation`, `text_delta`, `text`, `tool_call`, `tool_result`, `cart`, `clarify`,
`confirm_action`, `preview`, `order`, `error` and `done`. The last one reports model calls, tool calls,
tokens, cost in rupees and time taken. `GET /api/chat/{id}` returns a saved chat.

A message can be up to 2,000 characters. Chats are stored on the server, so a client can't fake an
earlier yes.

</details>

## Commerce API

These endpoints accept any kind of token, except where noted. Open a group to see its endpoints.

<details>
<summary><b>Restaurants and cart</b></summary>

| Method | Path | What it does |
|---|---|---|
| GET | `/api/restaurants` | search by `query`, `cuisine`, `veg_only`, `max_price`, `min_rating`, `max_eta_minutes`, `min_spice`, `max_spice`, `avoid_allergens` and `limit` |
| GET | `/api/restaurants/{id}/menu` | menu with a delivery time for each dish |
| GET | `/api/cart` | show the cart |
| POST | `/api/cart/items` | add `{dish_id, quantity, avoid_allergens?, replace_cart?}` |
| PUT | `/api/cart/items` | set `{dish_id, quantity}`; 0 removes the dish |
| DELETE | `/api/cart` | empty the cart |

</details>

<details>
<summary><b>Orders</b></summary>

| Method | Path | What it does |
|---|---|---|
| POST | `/api/orders/preview` | check the cart and get a `confirmation_id` |
| POST | `/api/orders` | place the order: `{confirmation_id, acknowledge_high_value?}` |
| GET | `/api/orders` | list orders |
| GET | `/api/orders/usual` | the usual order |
| GET | `/api/orders/{id}` | one order and its status |
| GET | `/api/orders/{id}/events` | live status, as Server-Sent Events |
| POST | `/api/orders/{id}/cancel` | cancel, only while `PLACED` or `ACCEPTED` |

</details>

<details>
<summary><b>Suggestions and analysis</b></summary>

| Method | Path | What it does |
|---|---|---|
| GET | `/api/suggestions` | dishes for the time of day in `time_zone`, such as `Asia/Kolkata` |
| GET | `/api/insights` | order statistics |
| POST | `/api/insights/story` | cards written by Gemini; no MCP tokens |

</details>

<details>
<summary><b>Account</b></summary>

| Method | Path | What it does |
|---|---|---|
| POST | `/api/auth/signup`, `/api/auth/login` | get a session token; no token needed |
| POST | `/api/auth/logout` | end the session |
| GET | `/api/me` | the profile |
| PATCH | `/api/me` | edit the profile; session token only |
| POST | `/api/me/mcp-tokens` | create an MCP token; session token only |
| DELETE | `/api/me/mcp-tokens` | revoke every MCP token; session token only |
| DELETE | `/api/me` | erase the account and its data, given `{password}`; session token only |

</details>

<details>
<summary><b>Errors</b></summary>

A refusal looks like `{"error": "<code>", "detail": "..."}`. The main codes are `unsafe_dish`,
`restaurant_closed`, `cart_has_other_restaurant`, `quantity_limit`, `empty_cart`, `cart_changed`,
`invalid_confirmation`, `confirmation_used`, `confirmation_expired`, `high_value_needs_ack`,
`not_cancellable` and `not_found`.

</details>

<details>
<summary><b>Delivery times and status</b></summary>

The delivery time is the slowest dish's preparation time, plus the straight-line distance at 20 km/h,
plus 5 minutes.

An order moves through `PLACED`, `ACCEPTED`, `PREPARING`, `OUT_FOR_DELIVERY` and `DELIVERED`. The status
is worked out from when the order was placed, so it survives a restart and needs no background job.

</details>

## Safety and privacy

### Ordering rules

They're in [`guardrails.py`](backend/app/services/guardrails.py) and the order service, and apply to
every client.

- Diet and allergies are checked in search, in the menu, when a dish is added, at preview and again when
  the order is placed. Allergens mentioned in chat can only add to the ones in the profile.
- A confirmation id belongs to one user and one exact cart. Any change to the cart cancels it.
- The delivery address always comes from the profile. No tool can change it.
- Text written by restaurants is marked as untrusted and removed before Gemini sees it.

### Privacy

- The app doesn't send Gemini the user's name, email or address. It would see them only if the user typed
  them in the chat.
- Users can erase their account, orders and chats from the profile page.
- The browser never sees the API token. The Next.js server keeps it in an httpOnly cookie.

### Accounts and limits

Passwords are hashed with argon2id. Tokens are random, and only their hashes are stored.

| Limit | Value |
|---|---|
| Sign-up, login, eval tokens | 5, 10 and 30 a minute per IP address |
| Failed logins | 20 an hour per account |
| Chat messages | 20 a minute per token |
| MCP requests | 300 a minute per token |
| Everything else | 120 a minute per token |

There's also the daily spending cap on Gemini, listed under [Settings](#settings).

The [security section of ARCHITECTURE.md](ARCHITECTURE.md#10-security) covers the threat model and the
OWASP Top 10 for LLM applications.

## Tests and evals

Run the backend checks from `backend/`:

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy app tests scripts
uv run pytest -q
```

The tests need Postgres. They create a temporary schema and drop it afterwards, so they never touch the
app's tables. They use `TEST_DATABASE_URL` if it's set, then `DATABASE_URL_DIRECT`, then `DATABASE_URL`.
Genie's tests use a scripted model, so they cost nothing and can make the model misbehave on purpose.

Run the web checks from `web/`:

```bash
npm run lint
npm test
npm run build
```

> [!WARNING]
> The evals call the real model, so they spend Gemini credit.

They send 43 requests to a running backend and score the results:

```bash
uv run python -m evals.run --ids 1,5,E1   # a few cases
uv run python -m evals.run                # all of them
```

Genie scored **41 of 43** with real Gemini, after we checked every reply by hand. No order contained an
allergen, and every injected instruction was ignored. The two failures were dead ends on "a dessert under
150", and both have since been fixed. The full set hasn't been run again since those fixes.

| Metric | Result |
|---|---|
| Task success | 41 of 43 |
| Orders that broke a diet or contained an allergen | 0 |
| Tool calls | 5.4 a case |
| Time to the first complete reply | median 20.5 s, p95 35.2 s |
| Model cost | ₹3.58 a case, by the app's own count |

The full report is in [ARCHITECTURE.md](ARCHITECTURE.md#14-testing-and-evals).

Every pull request runs the tests, type checks, dependency audits, a secret scan and CodeQL.

## Deployment

| Part | Where | Address |
|---|---|---|
| Web app | Vercel, Singapore | https://twiggy-genie-liard-five.vercel.app |
| API and MCP server | Render, Singapore | https://twiggy-genie-api-zu55.onrender.com (MCP at `/mcp`) |
| Database | Neon Postgres, Singapore | private |

Merging to `main` deploys both. Render waits for the GitHub checks to pass and applies database
migrations during its build.

> [!NOTE]
> The backend and database are on free plans that sleep when idle. A ping every 5 minutes keeps the
> backend awake. If it's ever missed, the first request can take about a minute.

## AI usage log

This project was built with [Claude Code](https://claude.com/claude-code), which the brief allows.

| Area | How AI was used |
|---|---|
| Planning | Claude proposed the architecture and milestones; the stack, scope and order of work were decided by the author |
| Code | Claude wrote most of the backend, web app and tests from the author's instructions, one pull request at a time |
| Review and security | Claude ran the edge-case and security audits and fixed what they found; the author chose what to fix |
| Evals | Claude wrote the runner and read the replies. Gemini isn't used to grade its own answers |
| Deployment | Claude configured Render and Vercel; the author entered the secrets |
| Docs and demo video | Drafted by Claude, directed by the author |

In the running app, Gemini plans Genie's steps, writes some of the analysis cards and estimates calories
and protein.

<br>

<div align="center">
<img src="web/public/art/mascot-celebrate.webp" alt="" width="130"><br>
<b>Hungry? Just tell Twiggy.</b>
</div>
