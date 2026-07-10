# NutriAgent — AI Meal Planner & Swiggy Ordering Agent (Mock MCP)

An internship project demonstrating an agentic system that:
1. Computes personalized calorie/macro targets from a user profile (rule-based).
2. Uses a **mock MCP (Model Context Protocol) tool server** simulating Swiggy
   (restaurant/menu/cart/order tools) to find the best-fit dish per meal.
3. Orders the plan and tracks it — all through a chat-style web UI.

> **Why "mock" MCP?** Swiggy has no public API/MCP for programmatic ordering.
> This project simulates one with the same tool-call contract a real MCP
> server would expose (`list_restaurants`, `get_menu`, `add_to_cart`,
> `place_order`, `track_order`), so the mock layer can be swapped for a real
> MCP client later without touching the planning/agent logic.

## Project structure

```
project/
├── backend/
│   ├── main.py                 # FastAPI app (API + serves frontend)
│   ├── requirements.txt
│   ├── mock_mcp/
│   │   ├── server.py           # Mock MCP tool server + MockMCPClient
│   │   └── data.json           # Mock restaurants & menus (with nutrition data)
│   └── planner/
│       ├── nutrition.py        # Rule-based BMR/TDEE/macro engine
│       └── agent.py            # Orchestrates nutrition engine + MCP tools
├── frontend/
│   └── index.html              # Chat-style single-page UI
├── ARCHITECTURE.md
└── README.md
```

## Running it

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Open **http://localhost:8000**:

1. **Onboarding (no login)** — enter your name, phone, and delivery address
   (house/flat, area, city, pincode, landmark, Home/Work/Other) — a guest
   checkout flow, same as ordering on Swiggy without an account. This is
   validated (10-digit phone, 6-digit pincode) and saved server-side against
   your session.
2. **Profile** — fill in weight/height/age/activity/goal/diet on the left,
   click **Generate meal plan**.
3. **Review** — the agent shows per-meal targets, the chosen dish per meal,
   and an order review card showing your saved delivery address and total.
4. **Order** — click **Place order on Swiggy (mock)**. The agent adds items
   to cart and places the order via the mock MCP tools, using your saved
   address automatically (no re-typing it). Delivery status/ETA is fetched
   immediately after.
5. Use **Change** (top-right delivery bar, or in the order review card) to
   go back and edit your address at any time.

## API reference

| Method | Path                     | Purpose                                                  |
|--------|--------------------------|-----------------------------------------------------------|
| POST   | `/api/onboard`           | Save name, phone, and delivery address for a session      |
| GET    | `/api/user/{session_id}` | Fetch the saved user/address for a session                 |
| POST   | `/api/plan`              | Compute meal plan for a user profile                       |
| POST   | `/api/order`             | Place order for the last computed plan (uses saved address if none passed) |
| GET    | `/api/track/{order_id}`  | Simulated delivery tracking                                 |

### Example: `/api/onboard` request body
```json
{
  "name": "Aditi Sharma",
  "phone": "9876543210",
  "house_no": "B-204, Sunrise Apartments",
  "area": "Baner Road",
  "city": "Pune",
  "pincode": "411045",
  "landmark": "City Mall",
  "address_type": "Home",
  "session_id": "demo-session"
}
```

### Example: `/api/plan` request body
```json
{
  "weight_kg": 70,
  "height_cm": 172,
  "age": 24,
  "gender": "male",
  "activity_level": "moderate",
  "goal": "lose_weight",
  "diet": "non_veg",
  "meals_per_day": 3,
  "budget_per_meal": 300,
  "session_id": "demo-session"
}
```

## How the meal planning logic works

1. **BMR** — Mifflin-St Jeor equation.
2. **TDEE** — BMR × activity multiplier (sedentary → active).
3. **Goal adjustment** — ±% calorie adjustment for lose/maintain/gain.
4. **Macro split** — goal-specific % of calories from protein/carbs/fat.
5. **Per-meal split** — daily target divided across breakfast/lunch/(snack)/dinner.
6. **Item scoring** — every candidate menu item (from the mock MCP's
   `get_menu` tool, filtered by diet) is scored by weighted deviation from
   the meal's calorie/protein/carb/fat target, with a price-over-budget
   penalty. Lowest score wins.

This is deliberately rule-based (no LLM) so results are deterministic,
explainable, and auditable — see `ARCHITECTURE.md` for why, and how an LLM
layer could sit on top for conversational flexibility.

## Testing the core logic directly

```bash
cd backend
python3 -c "
from planner.nutrition import UserProfile
from planner.agent import build_meal_plan
p = UserProfile(weight_kg=70, height_cm=172, age=24, gender='male',
                 activity_level='moderate', goal='lose_weight',
                 diet='non_veg', meals_per_day=3, budget_per_meal=300)
import json; print(json.dumps(build_meal_plan(p), indent=2))
"
```

## Known limitations (by design, for a scoped internship project)

- Mock MCP data is a small static JSON dataset (4 restaurants, ~16 items).
- No persistence layer — sessions/carts/orders live in memory and reset on
  server restart.
- No auth/user accounts.
- Item scoring is greedy per-meal (not a global daily optimizer).
