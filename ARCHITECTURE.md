# Architecture — NutriAgent

## 1. Problem statement

Build an AI agent that plans a user's daily meals to hit personalized
calorie/macro targets, and orders those meals from a food-delivery platform
(Swiggy), exposed through a chat-style web interface. Since Swiggy has no
public ordering API, the ordering layer is implemented as a **mock MCP
(Model Context Protocol) server** — a tool-call interface shaped exactly
like a real MCP integration would be, so it is a drop-in replacement point.

## 2. High-level architecture

```
┌─────────────────────────┐        HTTP (JSON)        ┌───────────────────────────┐
│   Frontend (chat UI)     │ ─────────────────────────▶│   FastAPI backend (main.py)│
│   frontend/index.html    │◀───────────────────────── │                           │
└─────────────────────────┘                            │  ┌─────────────────────┐  │
                                                         │  │ Agent (planner/agent)│  │
                                                         │  └─────────┬───────────┘  │
                                                         │            │              │
                                                         │  ┌─────────▼───────────┐  │
                                                         │  │ Nutrition Engine     │  │
                                                         │  │ (planner/nutrition)  │  │
                                                         │  └──────────────────────┘  │
                                                         │            │              │
                                                         │  ┌─────────▼───────────┐  │
                                                         │  │ Mock MCP Tool Server │  │
                                                         │  │ (mock_mcp/server.py) │  │
                                                         │  │ + MockMCPClient      │  │
                                                         │  └──────────────────────┘  │
                                                         └───────────────────────────┘
```

## 3. Component breakdown

### 3.1 Nutrition Engine (`planner/nutrition.py`)
Pure, deterministic, rule-based module:
- **BMR**: Mifflin-St Jeor equation (industry-standard, more accurate than
  Harris-Benedict for most populations).
- **TDEE**: BMR × activity multiplier.
- **Goal adjustment**: −20% (lose weight) / 0% (maintain) / +15% (gain
  muscle) calorie adjustment — standard safe ranges for sustainable change.
- **Macro split**: goal-specific % breakdown of protein/carbs/fat, converted
  to grams (protein/carbs = 4 kcal/g, fat = 9 kcal/g).
- **Per-meal split**: daily totals divided across 3 or 4 meals using fixed
  distribution percentages (e.g. lunch gets the largest share).
- **Scoring function**: weighted absolute deviation of a candidate menu item
  from a meal's target macros, plus a price-over-budget penalty. Protein is
  weighted highest (0.30) since it's the macro most tied to the stated
  fitness goals; calories highest overall (0.35) since it's the primary
  constraint.

This module has **no dependency on MCP or FastAPI** — it's independently
unit-testable and could be reused in a CLI, a cron job, or a different UI.

### 3.2 Mock MCP Tool Server (`mock_mcp/server.py`)
Simulates the tool surface a real Swiggy MCP integration would expose:

| Tool               | Description                                      |
|---------------------|--------------------------------------------------|
| `list_restaurants`  | Filter restaurants by cuisine / veg_only          |
| `get_menu`           | Get menu + nutrition data for a restaurant        |
| `add_to_cart`        | Add an item to a session's cart                   |
| `view_cart`          | View cart contents + computed totals              |
| `place_order`        | Convert cart → order, clears cart                 |
| `track_order`        | Simulated delivery status/ETA                     |

Each tool is a plain Python function registered in a `TOOLS` manifest with
a `description` and `input_schema` — deliberately mirroring how a real MCP
server advertises `tools/list` and handles `tools/call` over JSON-RPC.
`MockMCPClient.call_tool(name, **kwargs)` is the single interface the agent
depends on, so a **real MCP client (stdio/HTTP JSON-RPC to an actual MCP
server) can be substituted with zero changes to `planner/agent.py`.**

State (carts/orders) is in-memory, keyed by `session_id`, mimicking a
stateful backend service without requiring a database for this scope.

### 3.3 Agent (`planner/agent.py`)
The orchestrator. Deliberately **not** an LLM agent for this scope (rule-
based was the chosen approach) — it's a deterministic pipeline:

1. `build_meal_plan(profile)`:
   - Calls `per_meal_targets()` from the nutrition engine.
   - Calls MCP tools `list_restaurants` + `get_menu` to build a candidate
     item pool filtered by diet preference.
   - Scores every candidate against each meal's target, picks the best.
2. `order_meal_plan(session_id, meal_plan, address)`:
   - Calls `add_to_cart` for each chosen item.
   - Calls `view_cart` then `place_order`.
3. `track(order_id)`:
   - Calls `track_order`.

### 3.4 API layer (`backend/main.py`)
FastAPI wrapper exposing five endpoints and serving the static frontend:

- `POST /api/onboard` — captures name, phone, and a structured delivery
  address (house/flat, area, city, pincode, landmark, Home/Work/Other) per
  `session_id`. No authentication — this is a **guest-checkout pattern**,
  the same shape real food-delivery apps use before login/signup, just
  without persisting across devices.
- `GET /api/user/{session_id}` — fetch the saved address (used to restore
  the "deliver to" bar).
- `POST /api/plan` — as before.
- `POST /api/order` — if no `address` is explicitly passed, falls back to
  the session's onboarded address (formatted via `_format_address()`), so
  the user never re-types their address when ordering.
- `GET /api/track/{order_id}` — as before.

State (`_USERS`, `_LAST_PLAN`) is in-memory, keyed by `session_id`.

### 3.5 Frontend (`frontend/index.html`)
Single-page UI (no framework, vanilla JS + fetch) with two states:

1. **Onboarding screen** — collects name, phone, and address fields with
   client-side validation (10-digit phone, 6-digit pincode, required
   fields) before any planning/ordering is possible. Mirrors a realistic
   delivery-app entry flow.
2. **Main app** — a form pane for the nutrition profile, and a chat pane
   that renders the agent's meal plan as cards (per-meal target vs. chosen
   dish), an order review card showing the saved address and total, and
   the order confirmation + live tracking line after placing an order.

A persistent "Delivering to …" bar in the header (with a **Change** link)
reflects the saved address once onboarding is complete, and lets the user
jump back to edit it at any point — consistent with how Swiggy/Zomato
surface the active delivery address throughout the app.

## 4. Design decisions & trade-offs

| Decision | Rationale |
|---|---|
| Rule-based planning instead of LLM | Deterministic, explainable, no external API cost/latency/key required for core logic; scope decision for this iteration. |
| Mock MCP instead of real Swiggy API | No public Swiggy ordering API exists; mocking with an MCP-shaped contract keeps the integration point realistic and swappable. |
| In-memory state (no DB) | Scoped as a demo/internship project; swap for Redis/Postgres would be a natural next step for multi-user production use. |
| Single FastAPI service | Small surface area; no need for microservices at this scale. |
| Vanilla JS frontend | Avoids build tooling overhead for a small chat UI; easy to read/demo. |

## 5. Extension points (future work)

- **Real MCP integration**: replace `MockMCPClient` with a real MCP client
  (e.g. `mcp` Python SDK) pointed at an actual Swiggy/Zomato MCP server, if
  and when one exists — `planner/agent.py` requires no changes since it
  only depends on `call_tool(name, **kwargs)`.
- **LLM layer**: add a conversational LLM (e.g. via Claude API) *in front*
  of the deterministic agent to handle free-text profile input ("I want to
  lose weight, I'm vegetarian, budget ₹250") and turn it into a structured
  `UserProfile`, while keeping the underlying nutrition math rule-based and
  auditable.
- **Persistence**: move carts/orders/user profiles to a real database for
  multi-user, multi-session support.
- **Global optimization**: replace greedy per-meal item selection with a
  knapsack-style optimizer across the full day's menu pool to jointly
  satisfy daily macro totals and budget.
- **Auth & real user accounts**, order history, and repeat-order shortcuts.

## 6. Data flow (single request)

```
User fills profile → POST /api/plan
   → UserProfile constructed
   → nutrition.per_meal_targets() computes per-meal calorie/macro targets
   → agent._candidate_items() calls MCP tools list_restaurants + get_menu
   → agent scores every candidate item per meal, picks best match
   → response: { daily_totals, meals: { breakfast: {...}, lunch: {...}, dinner: {...} } }
User clicks "Order" → POST /api/order
   → agent.order_meal_plan() calls MCP tools add_to_cart × N, view_cart, place_order
   → response: { cart_summary, order_result }
```
