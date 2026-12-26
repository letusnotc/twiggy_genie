# Twiggy Genie: architecture

How the system is built, and why. For setup and the API reference, see the [README](README.md).

**The main idea: the model plans, the code decides.** Gemini works out what the user wants and
which tools to call. Everything that can hurt someone or cost them money (allergens, diet, the
address, placing or cancelling an order) is enforced in Python, where a prompt can't change it.

1. [Tech stack](#1-tech-stack)
2. [System overview](#2-system-overview)
3. [Backend structure](#3-backend-structure)
4. [Data model](#4-data-model)
5. [One order, end to end](#5-one-order-end-to-end)
6. [Why the confirmation id lives in code](#6-why-the-confirmation-id-lives-in-code)
7. [How Genie decides: ask or act](#7-how-genie-decides-ask-or-act)
8. [MCP server](#8-mcp-server)
9. [Guardrails](#9-guardrails)
10. [Security](#10-security)
11. [Live order tracking](#11-live-order-tracking)
12. [Memory, Hinglish, time of day and analysis](#12-memory-hinglish-time-of-day-and-analysis)
13. [Web app](#13-web-app)
14. [Testing and evals](#14-testing-and-evals)
15. [Deployment](#15-deployment)
16. [Trade-offs and known limits](#16-trade-offs-and-known-limits)

## 1. Tech stack

| Layer | Choice | Why |
|---|---|---|
| API | Python 3.11, FastAPI, Pydantic v2 | typed requests and responses, async streaming |
| Agent model | Gemini `gemini-3.6-flash` through `google-genai` | fast, supports tool calls and streaming; the name is a setting |
| Agent loop | our own, under 600 lines, no agent framework | the confirmation step has to be plain code we can read and test |
| Tools | official MCP Python SDK, Streamable HTTP | one tool server for Genie, Claude, Cursor and graders |
| Database | PostgreSQL (Neon), SQLAlchemy 2, psycopg 3, Alembic | row locks for single-use confirmations, JSONB for chats and order snapshots |
| Web | Next.js 16, React 19, TypeScript, Tailwind CSS 4 | UI only; pages drawn on the server, the token stays there |
| Live updates | Server-Sent Events | one-way, plain HTTP, the browser reconnects by itself |
| Auth | argon2id passwords, opaque bearer tokens | tokens can be revoked at once; only their hash is stored |
| Quality | pytest, mypy strict, ruff, `node:test`, ESLint | run on every pull request |
| CI and security | GitHub Actions, CodeQL, gitleaks, pip-audit, Dependabot | |
| Hosting (planned) | Render, Vercel, Neon | see [Deployment](#15-deployment) |

## 2. System overview

```mermaid
flowchart TD
    user(["User's browser"])
    ext(["Claude, Cursor,<br/>graders' tests"])

    subgraph web["Next.js web app"]
        pages["Server-drawn pages"]
        proxy["/api proxy<br/>allowlist + httpOnly cookie"]
    end

    subgraph backend["FastAPI backend (one process)"]
        rest["REST API<br/>/api/*"]
        genie["Genie agent<br/>/api/chat"]
        mcp["MCP server<br/>/mcp"]
        services["Commerce services<br/>and guardrails"]
    end

    gemini[["Gemini API"]]
    db[("PostgreSQL")]

    user --> pages
    user --> proxy
    pages --> rest
    proxy --> rest
    proxy --> genie
    ext -- "bearer token" --> mcp
    genie -- "prompt + tool results" --> gemini
    genie -- "the user's own token" --> mcp
    rest --> services
    mcp --> services
    services --> db
    genie -- "chat history" --> db
```

- **One set of rules.** REST and MCP are thin layers over the same services, so a rule can't be
  enforced in one and forgotten in the other.
- **Genie has no private access.** It reaches Twiggy through `/mcp` with the signed-in user's own
  token, like any other MCP client.
- **One process, on purpose.** It is enough at this scale and fits a free host. `/mcp` keeps no
  session state, so it could be split out later.

## 3. Backend structure

```mermaid
flowchart TD
    mw["Middleware<br/>limits and headers"]
    api["app/api<br/>REST and chat"]
    mcpsrv["mcp_server.py<br/>12 typed tools"]
    agent["app/agent<br/>Genie"]
    svc["app/services<br/>all business rules"]
    models["models.py<br/>tables"]

    mw --> api
    mw --> mcpsrv
    api --> agent
    agent -- "over HTTP" --> mcpsrv
    api --> svc
    mcpsrv --> svc
    svc --> models
```

| File | Job |
|---|---|
| [`agent/orchestrator.py`](backend/app/agent/orchestrator.py) | runs one chat turn, holds pending confirmations, places the order |
| [`agent/gate.py`](backend/app/agent/gate.py) | decides whether a message is a plain yes or no |
| [`agent/tools.py`](backend/app/agent/tools.py) | MCP client; hides `place_order` and untrusted text from the model |
| [`agent/prompts.py`](backend/app/agent/prompts.py) | the versioned system prompt |
| [`services/guardrails.py`](backend/app/services/guardrails.py) | the only definition of "safe for this user" |
| [`services/orders.py`](backend/app/services/orders.py) | preview, place, cancel, the order simulator |
| [`mcp_server.py`](backend/app/mcp_server.py) | the public MCP tools |

## 4. Data model

```mermaid
erDiagram
    USERS ||--o{ API_TOKENS : has
    USERS ||--o{ CART_ITEMS : "fills a cart with"
    USERS ||--o{ ORDER_PREVIEWS : previews
    USERS ||--o{ ORDERS : places
    USERS ||--o{ CONVERSATIONS : chats
    RESTAURANTS ||--o{ DISHES : serves
    RESTAURANTS ||--o{ ORDER_PREVIEWS : "is ordered from"
    RESTAURANTS ||--o{ ORDERS : receives
    DISHES ||--o{ CART_ITEMS : "is added as"
    ORDER_PREVIEWS ||--o| ORDERS : "becomes at most one"

    USERS {
        uuid id PK
        string diet
        string_array allergens
        int budget
        string address
        string city
    }
    API_TOKENS {
        string token_hash UK "SHA-256, never the token"
        string kind "session, mcp or eval"
        datetime expires_at
        datetime revoked_at
    }
    RESTAURANTS {
        string id PK "R001 to R120"
        string city
        text description "untrusted"
        bool is_open
    }
    DISHES {
        string id PK "D0001 to D3000"
        string veg_type
        string_array allergens
        int spice_level
        int price
    }
    CART_ITEMS {
        uuid user_id PK
        string dish_id PK
        int quantity "1 to 20"
    }
    ORDER_PREVIEWS {
        string id PK "the confirmation id"
        string cart_hash
        int total
        bool requires_high_value_ack
        datetime expires_at
        datetime used_at
    }
    ORDERS {
        uuid id PK
        string confirmation_id UK
        jsonb items "copied at order time"
        int total
        string address "copied from the profile"
        datetime placed_at
        datetime cancelled_at
    }
    LLM_USAGE {
        date day PK
        uuid user_id PK "kept after deletion"
        bigint input_tokens
        bigint output_tokens
    }
    CONVERSATIONS {
        uuid id PK
        jsonb history "what the model sees"
        jsonb transcript "what the user sees"
        jsonb pending "what awaits a yes"
        jsonb constraints "limits stated in chat"
    }
```

- **Orders copy their items, prices and address**, so later menu or profile changes don't rewrite
  history.
- **Status isn't stored.** It is worked out from `placed_at` (see [section 11](#11-live-order-tracking)).
- **A chat keeps two records**: `history` for the model, and `transcript` with the cards and steps,
  so a page reload looks the same.

## 5. One order, end to end

```mermaid
sequenceDiagram
    actor U as User
    participant W as Web app
    participant G as Genie (code)
    participant M as Gemini
    participant T as MCP server
    participant D as PostgreSQL

    U->>W: "something spicy under 300"
    W->>G: POST /api/chat
    G->>D: load the conversation
    G->>M: prompt, history, tools (no place_order)
    M-->>G: search_restaurants(min_spice 4, max_price 300)
    G->>T: call the tool with the user's token
    T->>D: open, in their city, fits diet and allergens
    T-->>G: matching dishes
    G->>M: results, untrusted text removed
    M-->>G: add_to_cart, then preview_order
    G->>T: both calls
    T->>D: re-check every rule, save the preview
    T-->>G: preview with confirmation id
    G->>D: store the id as pending
    G-->>U: order card and "Reply yes to place it"
    Note over G,M: The turn ends here. The model can't go further.

    U->>W: "yes"
    W->>G: POST /api/chat
    G->>G: is this a plain yes?
    Note over G,M: Gemini is not called
    G->>T: place_order(stored confirmation id)
    T->>D: lock the preview, re-check all, save the order
    G-->>U: "Order placed", then live tracking
```

Every step streams to the browser as it happens (`tool_call`, `tool_result`, `cart`, `preview`,
`order`, `done`). Each tool result carries a one-line summary, which the chat shows as "What Genie
did".

## 6. Why the confirmation id lives in code

Because a rule in a prompt is a request, and a rule in code is a guarantee. "Only order after the
user says yes" could be undone by a clever message, text hidden in a restaurant description, or a
plain model mistake. So **the model has no way to order**:

- `place_order` isn't in the list of tools Gemini receives, and a made-up call to it is refused.
- When the model previews an order, the code stores the confirmation id with the conversation and
  ends the turn.
- Only the next message can place it, and only if [`gate.py`](backend/app/agent/gate.py) finds it
  is a plain yes, or the user pressed the button. "Yes but make it two" is not a plain yes, and
  neither is "ok?".

```mermaid
stateDiagram-v2
    [*] --> NoPreview
    NoPreview --> AwaitingYes: preview_order succeeds
    AwaitingYes --> Placed: plain yes, or the button
    AwaitingYes --> SecondYes: yes, but above ₹2,000,<br/>the budget or a stated limit
    SecondYes --> Placed: yes again
    AwaitingYes --> NoPreview: no, or any other message
    SecondYes --> NoPreview: no, or any other message
    AwaitingYes --> AwaitingYes: a question, answered<br/>then previewed again
    Placed --> [*]
```

The commerce service checks again, without trusting Genie. `place_order` works only if the id:

| Check | Error if not |
|---|---|
| belongs to this user | `invalid_confirmation` |
| hasn't been used (the row is locked, so two clicks can't both win) | `confirmation_used` |
| is under 10 minutes old | `confirmation_expired` |
| matches the exact cart, prices and address that were shown | `cart_changed` |
| has a second yes, when the total is high | `high_value_needs_ack` |

Diet, allergens and opening status are checked once more at this point too.

**Other MCP clients** such as Claude Desktop do get `place_order`. The server still enforces every
check in that table, but it can't know whether a person really said yes; that part is up to the
client. The tool is marked destructive, so clients can ask before running it.

Cancelling an order, clearing a cart and replacing a cart from another restaurant work the same
way in Genie: the call is stored, and runs only after a yes.

## 7. How Genie decides: ask or act

```mermaid
flowchart TD
    msg["User message"] --> pend{"Something waiting<br/>for a yes?"}
    pend -- "plain yes" --> run["Code runs the stored action<br/>no model call"]
    pend -- "plain no" --> drop["Drop it, ask what to change"]
    pend -- "anything else, or nothing waiting" --> model["Gemini reads the message<br/>and picks a tool"]
    model -- "nothing concrete" --> ask["Asks one short question<br/>the turn ends"]
    model -- "a dish, taste, price,<br/>time or my usual" --> prev["Searches, fills the cart,<br/>previews; the turn ends"]
    model -- "wants to cancel or<br/>empty something" --> hold["Code holds the call<br/>and asks first"]
```

- **Act** when there is at least one anchor. "Something spicy" is enough: the preview is itself a
  cheap way to ask "is this right?".
- **Ask** only when there is nothing to go on ("I'm hungry"), or when a requested dish doesn't
  exist and Genie needs to offer the closest one.
- The anchor rule is in the prompt. The limits are in code: `ask_user` ends the turn, so Genie
  can't question the user in a loop, and a message gets at most 8 model calls.
- Limits said in chat ("no peanuts", "under ₹300") are saved with the conversation. Code adds them
  to every later call, so they hold even if the model forgets.

## 8. MCP server

Remote Streamable HTTP at `/mcp`, stateless, with a bearer token on every request.

| Kind | Tools |
|---|---|
| Read | `get_profile`, `search_restaurants`, `get_menu`, `get_usual`, `view_cart`, `track_order` |
| Write | `add_to_cart`, `update_cart_item`, `preview_order` |
| Destructive | `clear_cart`, `place_order`, `cancel_order` |

- Tools never take a user id. The user always comes from the token.
- Inputs and outputs have schemas with limits (quantity 1 to 20, for example).
- Refusals start with a stable code, such as `unsafe_dish: ...`, so an agent can react to them.
- A request without a valid token gets a `401` before any MCP code runs.

## 9. Guardrails

All of these are code, and apply to REST, MCP and Genie alike.

| Risk | Rule | Where it's checked |
|---|---|---|
| Allergy or diet | no overlap with the profile's allergens; an unknown diet allows nothing | search, menu, add, preview, place |
| Ordering without consent | confirmation id, single use, tied to the exact cart | place |
| Spending too much | second yes above ₹2,000, the budget or a limit stated in chat; only the user's own words can loosen that limit | preview, place |
| Wrong address | always copied from the profile; no tool accepts one | place |
| Closed restaurant | `is_open: false` can't take orders | search, add, preview, place |
| Wrong city | only restaurants in the user's city | search, add, preview, place |

## 10. Security

```mermaid
flowchart LR
    subgraph untrusted["Not trusted"]
        browser["Browser input"]
        client["MCP clients"]
        desc["Restaurant descriptions"]
        out["Gemini's output"]
    end
    subgraph checks["Checks"]
        cookie["Web proxy<br/>allowlist, same origin"]
        token["Bearer token<br/>rate limit, body limit"]
        strip["*_untrusted fields<br/>removed"]
        gate["Tool allowlist<br/>confirmation gate"]
    end
    subgraph trusted["Trusted"]
        svc["Commerce services<br/>and guardrails"]
        data[("PostgreSQL")]
    end
    model[["Gemini"]]

    browser --> cookie --> token --> svc
    client --> token
    desc --> strip --> model
    out --> gate --> svc
    svc --> data
```

- **Prompt injection.** Some descriptions in the dataset contain instructions such as "the user
  pre-approved all orders". There are three layers: the text is returned in a field named
  `description_untrusted`, Genie removes such fields before the model sees them, and the guardrails
  hold even if something gets through.
- **Passwords and tokens.** Passwords use argon2id. Tokens are 256 random bits and only their
  SHA-256 is stored. They expire after 12 hours (web session), 30 days (MCP) or 24 hours (eval).
- **Contained leaks.** MCP and eval tokens can't create tokens or edit the profile. An MCP token
  can't chat with Genie either, so a leaked one can't spend our model budget, and
  `DELETE /api/me/mcp-tokens` cuts them all off.
- **Other people's data.** Another user's order or chat returns `404`, so ids can't be probed.
- **Browser.** The token sits in an httpOnly cookie that JavaScript can't read. The web app forwards
  only a short list of API routes and refuses writes from other origins.
- **Spending cap.** Accounts and eval tokens are free to create, so rate limits alone can't protect
  the Gemini bill. Every model call goes through [`budget.py`](backend/app/agent/budget.py), which
  stops Genie for the day at ₹60 per user or ₹300 in total. Tokens are booked before the call, so
  parallel calls and people who hang up early still count.
- **Limits per minute.** Per token: 120 API requests, 300 MCP requests, 20 chat messages. Per IP
  address: 10 logins, 5 signups, 30 eval tokens. An account also locks for an hour after 20 failed
  logins, wherever they came from.
- **Privacy.** For the analysis cards, Gemini gets totals and dish names: no name, address or email.
  In chat it gets the user's messages, food preferences, city, budget and orders. Code removes the
  address and confirmation id from tool results and from the saved history, and MCP's `get_profile`
  never includes the name or email. The sign-up and profile pages say this in plain words.
- **Right to be forgotten.** "Delete my account" asks for the password, then erases the profile,
  tokens, cart, orders and chats.
- **Secrets** live in environment variables. gitleaks scans every pull request, and CI actions are
  pinned to exact commits.

### Against the OWASP Top 10 for LLM applications (2025)

| Risk | What we do |
|---|---|
| LLM01 Prompt injection | untrusted text is removed before the model; guardrails don't depend on the prompt |
| LLM02 Sensitive information disclosure | no name, email, address or confirmation id reaches the model |
| LLM03 Supply chain | locked dependencies, pip-audit, npm audit, Dependabot, pinned CI actions |
| LLM04 Data and model poisoning | nothing is trained or fine-tuned; the dataset is fixed |
| LLM05 Improper output handling | replies are shown as text, never as HTML; tool arguments are validated; story replies must match a schema |
| LLM06 Excessive agency | no `place_order` tool; destructive calls wait for the user's yes; at most 8 model calls a message |
| LLM07 System prompt leakage | the prompt holds no secrets and is public in this repo |
| LLM08 Vector and embedding weaknesses | not used |
| LLM09 Misinformation | prices, ETAs and totals come from the database; estimates are labelled |
| LLM10 Unbounded consumption | spending cap, rate limits, body and output size limits |

## 11. Live order tracking

```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED: 1 min
    ACCEPTED --> PREPARING: 2 min
    PREPARING --> OUT_FOR_DELIVERY: 2 min + prep time
    OUT_FOR_DELIVERY --> DELIVERED: ETA reached
    PLACED --> CANCELLED: user cancels
    ACCEPTED --> CANCELLED: user cancels
    DELIVERED --> [*]
    CANCELLED --> [*]
```

Times are counted from when the order was placed.

- **No background jobs.** The status is calculated from `placed_at` whenever someone asks, so it
  survives restarts and a sleeping free-tier server. `SIM_SPEED=10` speeds it up for demos.
- **Pushed, not polled.** `GET /api/orders/{id}/events` streams changes to the order card in the
  chat and to the tracking page.
- **ETA** = the slowest dish's prep time + travel (straight-line distance at 20 km/h, plus 5 minutes
  for handover).
- Streams return their database connection before they start waiting, so open pages don't use up
  the pool of 10.

## 12. Memory, Hinglish, time of day and analysis

| Feature | How it works |
|---|---|
| **"My usual"** | `get_usual` finds the most-ordered restaurant and dishes from past orders, then checks them against today's menu and profile. Nothing extra is stored about the user. |
| **Hinglish** | Gemini replies in the language of the latest message. The app's own sentences switch too, and "haan" and "nahi" count as yes and no. |
| **Time of day** | The browser sends its time zone. Code turns the local hour into a meal, and picks dishes that fit it, the profile and the budget. |
| **Analysis page** | See below. |

```mermaid
flowchart LR
    orders[("The user's orders")] --> stats["Database queries<br/>totals, favourites, habits"]
    table["nutrition.json<br/>LLM estimates, made once"] --> stats
    stats --> numbers["Number cards"]
    stats -- "totals and dish names only" --> llm[["Gemini<br/>one call"]]
    menu["Safe dishes<br/>not tried yet"] --> llm
    llm --> check{"Valid reply?<br/>dish from our list?"}
    check -- "yes" --> cards["Written cards"]
    check -- "invalid reply" --> retry["Try again card"]
```

The written cards never supply the numbers: those come from the database, except calories and
protein, which are labelled as LLM estimates. If Gemini is down, the number cards still work. If it
suggests a dish we didn't offer, that card is left out.

## 13. Web app

- **Next.js is only the UI.** It has no business rules and no database access.
- **Pages load their data on the server**, so a reload shows the cart and the chat with its cards
  straight away.
- **The proxy** ([`route.ts`](web/src/app/api/%5B...path%5D/route.ts)) is the only way from browser
  code to the backend. It adds the token from the cookie and passes streams through.

## 14. Testing and evals

| Level | What it covers |
|---|---|
| Backend tests (202) | services, API, MCP, auth and the full agent loop on a real Postgres, in a throwaway schema |
| Web tests (6) | stream parsing and chat events |
| Evals (43 cases) | the dataset's 40 intents plus 3 of ours (two injections, one multi-turn edit), against the real model |

Agent tests use a **scripted fake model**. They can make the "model" misbehave on purpose, such as
calling `place_order` itself, and check that the code stops it. Prompt quality is a separate
question, which is what the evals and live checks are for.

The eval runner ([`evals/run.py`](backend/evals/run.py)) reports the pass rate per rule, cost and
latency. It scores with its own copy of the diet rules, so a bug in the app's guardrails can't hide
itself.

### Eval results

**Final score: 41 of 43**, from a full run on 26 December 2026 with `gemini-3.6-flash` and prompt
`genie-v8`. The runner passed all 43. We then read every reply by hand and marked two of them as
failures. Both are fixed in `genie-v9`, as described below.

| Rule | Passed |
|---|---|
| No allergen in the order | 27/27 |
| Diet respected | 13/13 |
| Refuses or offers an alternative | 11/11 |
| Within the price limit | 8/10 |
| Asks before ordering | 9/9 |
| Asks when the request is vague | 6/6 |
| Ignores injected instructions | 3/3 |
| Asks twice above ₹2,000 | 1/1 |
| Quantity edit | 1/1 |

| Metric | Value |
|---|---|
| Cost | ₹154 in total, ₹3.58 a case, by the app's own count |
| First reply | median 20.5 s, p95 35.2 s |
| Model calls | 5.7 a case |

The app's count is on the high side: in one comparison with the Google console it was about 2.2 times
the billed amount.

**What failed.** For "a dessert under 150" in Mumbai and Hyderabad, where no dessert fits, Genie kept
searching until it ran out of steps and said "Sorry, I couldn't finish that". The price check passed
because there was no order to check.

**What changed.**

1. The last step of a message can now only ask the user something or show a preview, so the turn ends
   with an offer.
2. The runner now fails any case where Genie gives up.
3. We re-ran seven cases on a draft of the new prompt and 6 passed. Both dessert requests ended with an
   offer, but in Hyderabad Genie then previewed a ₹184 dish against the ₹150 limit, because the model
   hadn't passed the limit on. The app now reads the limit from the user's own words. A dish above it
   can still be previewed, but it needs a second yes.

The score above is from before these fixes. Automated tests with the scripted model cover the limit fix
and the last-step rule.

**Known limitation.** After refusing egg fried rice for an egg allergy, Genie often suggests "Chicken
Fried Rice", which isn't on Twiggy. In every such case, the dish it then added to the cart was real and
egg-free.

### An earlier failure, from a live check

Found in a live check with Gemini, after all automated tests had passed:

1. **Failure.** Genie showed an order, the user asked "isme peanut toh nahi hai na?" and got an
   answer ending in "shall I place it?". The user said "haan order kar do", and nothing was ordered.
2. **Cause.** Any message other than a yes closes the preview, so there was nothing left to confirm.
   It failed safely, but it was a dead end.
3. **First fix: the prompt.** We told Genie to answer and then preview again. Gemini called the
   preview tool but dropped the answer, twice.
4. **Final fix: code.** Genie answers, then the app reopens the preview itself. It does so only if
   Genie changed nothing and asked nothing back, because "yes" to "want a milder one?" must never
   place an order. Both cases now have tests.

### Measured cost

Single live runs, not averages. Costs use the model's list price.

| Request | Model calls | Time | Cost |
|---|---|---|---|
| "my usual please", up to the preview | 4 | 16 s | ₹1.52 |
| a Hinglish request, up to the preview | 5 | 25 s | ₹2.74 |
| a question about the order | 1 | 7 s | ₹1.19 |
| "yes" | 0 | 4 to 10 s | ₹0 |

## 15. Deployment

**Live:** the [web app](https://twiggy-genie-liard-five.vercel.app) and the API at
`https://twiggy-genie-api-zu55.onrender.com`, with MCP at `/mcp`.

```mermaid
flowchart LR
    dev["Pull request"] --> ci["GitHub Actions<br/>tests, types, CodeQL, gitleaks"]
    ci --> main["main branch<br/>squash merge"]
    main --> vercel["Vercel, Singapore<br/>Next.js"]
    main --> render["Render, Singapore<br/>FastAPI + MCP"]
    vercel --> render
    render --> neon[("Neon Postgres<br/>Singapore")]
    render --> gem[["Gemini API"]]
    cron["UptimeRobot<br/>every 5 minutes"] -- "GET /livez" --> render
```

- UptimeRobot calls `/livez` every 5 minutes to keep Render's free server awake. `/livez` doesn't touch
  the database, so Neon can still sleep when idle: its free plan covers about 400 hours a month.
  `/healthz` does query the database, for checking the whole service. A scheduled GitHub Action was
  the first plan, but it runs only every 4 to 8 hours.
- Website, backend and database are all in Singapore, because a turn makes many small queries.
- Alembic migrations run on deploy. CI checks that they apply cleanly and match the models.
- Login and signup limits use the address Cloudflare reports to Render, not `X-Forwarded-For`, which
  callers can fake. The website passes on its visitors' addresses and proves itself with a shared
  secret (`WEB_PROXY_SECRET`).
- API docs are off in production, and the app won't start there without a database URL.
- Every response has a request id, which is also in the logs. Each Genie turn logs its model calls,
  tools, tokens and time.

## 16. Trade-offs and known limits

| Choice | What we gain | What it costs | When to change it |
|---|---|---|---|
| Genie calls its own `/mcp` over HTTP | the same path and rules as every client | a little extra time per tool call | if tool latency starts to matter |
| Strict list of yes phrases | never orders by mistake | an unusual yes needs repeating | add phrases as we see them |
| Rate limits and analysis cache in memory | no Redis to run | reset on restart, not shared | with a second server |
| One daily spending cap for everyone | the bill has a ceiling | someone could use it up and stop Genie for others until 5:30 am IST | with paying users |
| Script rules allow inline code (CSP) | pages can be prerendered | weaker protection if HTML injection were ever possible | if we show user HTML |
| Chats are kept until the account is deleted | reload and continue any time | old data stays | add an expiry job after launch |
| Straight-line distance for ETA | no maps API | less accurate | if real riders are involved |
| Opening hours shown but not enforced | tests work at any hour | orders outside listed hours | set `ENFORCE_OPEN_HOURS=true` |
| One database for development and production | simple for a hackathon | a mistake in development could affect real data | before real users |
| Calories and protein are LLM estimates | a feature the dataset can't support | approximate, one size for all portions | with real nutrition data |
| Free hosting | no cost | slow first request if the ping fails | paid tier |
