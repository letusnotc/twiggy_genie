# Twiggy Genie

Twiggy is a food delivery app you talk to. Tell its agent, Genie, "something spicy with paneer under
₹300" and it finds a dish that fits your diet, allergies and budget, builds the cart and shows you
the total. It orders only after you say yes.

You can use Genie on the web, or connect your own AI assistant to the same tools over
[MCP](https://modelcontextprotocol.io).

[![Watch the Twiggy Genie demo video](docs/demo-poster.jpg)](https://drive.google.com/file/d/1CXIO-zGWiIwhlSQuB9kvl3gkFKOawQzi/view?usp=sharing)

[Watch the demo](https://drive.google.com/file/d/1CXIO-zGWiIwhlSQuB9kvl3gkFKOawQzi/view?usp=sharing) (3 min 32 s, with subtitles). It's the real app with real Gemini. Waiting time is
sped up, and the account and deliveries are for demonstration only.

**Contents:** [What it does](#what-it-does) · [How it works](#how-it-works) ·
[Run it locally](#run-it-locally) · [Connect an AI client](#connect-an-ai-client) ·
[Genie](#genie) · [Commerce API](#commerce-api) · [Safety and privacy](#safety-and-privacy) ·
[Tests and evals](#tests-and-evals) · [Deployment](#deployment)

## What it does

- Takes orders in English or Hinglish, and replies in the language you used last.
- Shows each step it took: what it searched for, what it added and what was refused.
- Checks diet and allergies on every dish, and asks twice when a total goes over ₹2,000, your budget
  or a limit you set in the chat.
- Remembers your usual order and suggests food for the time of day where you are.
- Tracks an order live until it's delivered. Restaurants and deliveries are simulated.
- Turns your past orders into cards about your spending, favourites and habits.

## How it works

| Part | What it is | Built with |
|---|---|---|
| Commerce API | restaurants, menus, carts, orders and a delivery simulator | FastAPI, Postgres |
| MCP server | 12 tools at `/mcp`, with a token for each user | the official MCP Python SDK |
| Genie | the agent, which uses that same MCP server | Gemini |
| Web app | landing page, chat, order tracking, analysis and profile | Next.js |

The model plans and the code decides. Gemini works out what you want and which tools to call. Diet,
allergies, spending limits and the final yes are enforced in Python, where a prompt can't change
them.

[ARCHITECTURE.md](ARCHITECTURE.md) has the diagrams, the design decisions and their trade-offs.

```
backend/   FastAPI app, MCP server, Genie, tests and evals
web/       Next.js app
data/      dataset: 120 restaurants, 3,000 dishes, 40 test requests
docs/      media for this page
.github/   CI, CodeQL, Dependabot and the keep-alive ping
```

## Run it locally

You need Python 3.11, [uv](https://docs.astral.sh/uv/), Node.js, a Postgres database (we use
[Neon](https://neon.tech)) and a Gemini API key for the chat.

### Backend

```bash
cd backend
uv sync
cp ../.env.example ../.env     # then fill in the database URLs and GEMINI_API_KEY
uv run alembic upgrade head    # create the tables
uv run python -m scripts.seed  # load the restaurants and dishes; safe to run again
uv run uvicorn app.main:app --reload
```

The API is now at `http://localhost:8000`, with docs at `/docs`.

Some Indian internet providers block `*.aws.neon.tech`. If the database host can't be found, change
your DNS to 1.1.1.1 or 8.8.8.8.

### Web app

With the backend running, in a second terminal:

```bash
cd web
cp .env.example .env.local
npm ci
npm run dev
```

Open `http://localhost:3000`.

### Useful settings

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

### Get a token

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

### Set up your client

Cursor, in `~/.cursor/mcp.json`:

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

Claude Desktop, in `claude_desktop_config.json`, through the `mcp-remote` bridge:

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

To try the tools by hand, run `npx @modelcontextprotocol/inspector`, choose Streamable HTTP, and enter
the URL and token.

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

### Chat API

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

## Commerce API

These endpoints accept any kind of token, except where noted.

### Restaurants and cart

| Method | Path | What it does |
|---|---|---|
| GET | `/api/restaurants` | search by `query`, `cuisine`, `veg_only`, `max_price`, `min_rating`, `max_eta_minutes`, `min_spice`, `max_spice`, `avoid_allergens` and `limit` |
| GET | `/api/restaurants/{id}/menu` | menu with a delivery time for each dish |
| GET | `/api/cart` | show the cart |
| POST | `/api/cart/items` | add `{dish_id, quantity, avoid_allergens?, replace_cart?}` |
| PUT | `/api/cart/items` | set `{dish_id, quantity}`; 0 removes the dish |
| DELETE | `/api/cart` | empty the cart |

### Orders

| Method | Path | What it does |
|---|---|---|
| POST | `/api/orders/preview` | check the cart and get a `confirmation_id` |
| POST | `/api/orders` | place the order: `{confirmation_id, acknowledge_high_value?}` |
| GET | `/api/orders` | list orders |
| GET | `/api/orders/usual` | the usual order |
| GET | `/api/orders/{id}` | one order and its status |
| GET | `/api/orders/{id}/events` | live status, as Server-Sent Events |
| POST | `/api/orders/{id}/cancel` | cancel, only while `PLACED` or `ACCEPTED` |

### Suggestions and analysis

| Method | Path | What it does |
|---|---|---|
| GET | `/api/suggestions` | dishes for the time of day in `time_zone`, such as `Asia/Kolkata` |
| GET | `/api/insights` | order statistics |
| POST | `/api/insights/story` | cards written by Gemini; no MCP tokens |

### Account

| Method | Path | What it does |
|---|---|---|
| POST | `/api/auth/signup`, `/api/auth/login` | get a session token; no token needed |
| POST | `/api/auth/logout` | end the session |
| GET | `/api/me` | the profile |
| PATCH | `/api/me` | edit the profile; session token only |
| POST | `/api/me/mcp-tokens` | create an MCP token; session token only |
| DELETE | `/api/me/mcp-tokens` | revoke every MCP token; session token only |
| DELETE | `/api/me` | erase the account and its data, given `{password}`; session token only |

### Errors

A refusal looks like `{"error": "<code>", "detail": "..."}`. The main codes are `unsafe_dish`,
`restaurant_closed`, `cart_has_other_restaurant`, `quantity_limit`, `empty_cart`, `cart_changed`,
`invalid_confirmation`, `confirmation_used`, `confirmation_expired`, `high_value_needs_ack`,
`not_cancellable` and `not_found`.

### Delivery times and status

The delivery time is the slowest dish's preparation time, plus the straight-line distance at 20 km/h,
plus 5 minutes.

An order moves through `PLACED`, `ACCEPTED`, `PREPARING`, `OUT_FOR_DELIVERY` and `DELIVERED`. The status
is worked out from when the order was placed, so it survives a restart and needs no background job.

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

There's also the daily spending cap on Gemini, listed under [Useful settings](#useful-settings).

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

The evals send 43 requests to the real model and score the results. They need a running backend and
spend Gemini credit:

```bash
uv run python -m evals.run --ids 1,5,E1   # a few cases
uv run python -m evals.run                # all of them
```

The full run hasn't been done yet. Its results will go in
[ARCHITECTURE.md](ARCHITECTURE.md#14-testing-and-evals).

Every pull request runs the tests, type checks, dependency audits, a secret scan and CodeQL.

## Deployment

Not live yet. The plan is Render for the backend, Vercel for the web app and Neon for Postgres. A
scheduled GitHub Action will call `/healthz` every 10 minutes to keep the free Render server awake.
