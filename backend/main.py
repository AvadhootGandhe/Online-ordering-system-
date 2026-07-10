"""
main.py — FastAPI app exposing the AI Meal Planner & Swiggy Ordering Agent
as a small chat-style API, plus serving the static frontend.

Endpoints:
  POST /api/plan         -> compute a meal plan for a given user profile
  POST /api/order        -> place an order for a previously computed meal plan
  GET  /api/track/{id}   -> advance delivery tracking for a placed order
  POST /api/cancel/{id}  -> cancel an order and return refund details
  GET  /api/history/{session_id} -> list order history for a session
"""

import os
import sys
import uuid
from typing import List, Literal, Optional

sys.path.append(os.path.dirname(__file__))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from planner.agent import build_meal_plan
from planner.nutrition import UserProfile

app = FastAPI(title="AI Meal Planner & Swiggy Ordering Agent (Mock MCP)")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory stores for demo simplicity
_LAST_PLAN = {}
_USERS = {}
_ORDERS = {}
_ORDER_HISTORY = {}


class AddressIn(BaseModel):
    name: str
    phone: str
    house_no: str
    area: str
    city: str
    pincode: str
    landmark: Optional[str] = ""
    address_type: Literal["Home", "Work", "Other"] = "Home"
    session_id: str = "demo-session"


class ProfileIn(BaseModel):
    weight_kg: float
    height_cm: float
    age: int
    gender: Literal["male", "female"]
    activity_level: Literal["sedentary", "light", "moderate", "active"]
    goal: Literal["lose_weight", "maintain", "gain_muscle"]
    diet: Literal["veg", "non_veg"]
    meals_per_day: int = 3
    budget_per_meal: float = 300.0
    session_id: str = "demo-session"


class OrderIn(BaseModel):
    session_id: str = "demo-session"
    address: Optional[str] = None
    items: Optional[List[dict]] = None
    coupon_code: Optional[str] = None
    payment_method: Literal["cod", "upi", "card"] = "cod"
    delivery_slot: Optional[str] = None
    note: Optional[str] = None


def _format_address(addr: dict) -> str:
    parts = [addr["house_no"], addr["area"]]
    if addr.get("landmark"):
        parts.append(f"near {addr['landmark']}")
    parts.append(addr["city"])
    parts.append(addr["pincode"])
    return ", ".join(p for p in parts if p)


def _meal_plan_to_cart_items(plan: dict) -> List[dict]:
    items = []
    for meal_name, meal in plan.get("meals", {}).items():
        item = meal.get("chosen_item")
        if not item:
            continue
        items.append(
            {
                "name": item["name"],
                "meal_name": meal_name,
                "restaurant_name": item["restaurant_name"],
                "price": item["price"],
                "calories": item["calories"],
                "protein_g": item["protein_g"],
                "carbs_g": item["carbs_g"],
                "fat_g": item["fat_g"],
                "qty": 1,
                "item_id": item["item_id"],
                "restaurant_id": item["restaurant_id"],
            }
        )
    return items


def _calculate_pricing(items: List[dict], coupon_code: Optional[str]) -> dict:
    subtotal = round(sum(item.get("price", 0) * item.get("qty", 1) for item in items), 2)
    discount = 0.0
    normalized_code = (coupon_code or "").strip().upper()
    if normalized_code == "SAVE10":
        discount = round(subtotal * 0.10, 2)
    elif normalized_code == "FIRST50":
        discount = min(50.0, round(subtotal * 0.50, 2))

    delivery_fee = 0.0 if subtotal >= 500 else 40.0
    tax = round(subtotal * 0.08, 2)
    total = round(subtotal - discount + delivery_fee + tax, 2)
    return {
        "subtotal": subtotal,
        "discount": round(discount, 2),
        "delivery_fee": round(delivery_fee, 2),
        "tax": tax,
        "total_price": total,
        "coupon_code": normalized_code or None,
    }


@app.post("/api/onboard")
def api_onboard(addr: AddressIn):
    """Capture guest delivery information for the session."""
    _USERS[addr.session_id] = addr.dict()
    return {
        "status": "ok",
        "formatted_address": _format_address(addr.dict()),
        "user": _USERS[addr.session_id],
    }


@app.get("/api/user/{session_id}")
def api_get_user(session_id: str):
    user = _USERS.get(session_id)
    if not user:
        return {"error": "No onboarded user for this session"}
    return {"user": user, "formatted_address": _format_address(user)}


@app.post("/api/plan")
def api_plan(profile_in: ProfileIn):
    profile = UserProfile(
        weight_kg=profile_in.weight_kg,
        height_cm=profile_in.height_cm,
        age=profile_in.age,
        gender=profile_in.gender,
        activity_level=profile_in.activity_level,
        goal=profile_in.goal,
        diet=profile_in.diet,
        meals_per_day=profile_in.meals_per_day,
        budget_per_meal=profile_in.budget_per_meal,
    )
    plan = build_meal_plan(profile)
    _LAST_PLAN[profile_in.session_id] = plan
    return plan


@app.post("/api/order")
def api_order(order_in: OrderIn):
    plan = _LAST_PLAN.get(order_in.session_id)
    if not plan:
        return {"error": "No meal plan found for this session. Call /api/plan first."}

    address = order_in.address
    if not address:
        user = _USERS.get(order_in.session_id)
        if not user:
            return {"error": "No delivery address on file. Complete onboarding or pass an address."}
        address = _format_address(user)

    items = order_in.items or _meal_plan_to_cart_items(plan)
    if not items:
        return {"error": "Your cart is empty. Generate a plan first."}

    pricing = _calculate_pricing(items, order_in.coupon_code)
    order_id = str(uuid.uuid4())[:8]
    order = {
        "order_id": order_id,
        "items": items,
        "address": address,
        "subtotal": pricing["subtotal"],
        "discount": pricing["discount"],
        "delivery_fee": pricing["delivery_fee"],
        "tax": pricing["tax"],
        "total_price": pricing["total_price"],
        "coupon_code": pricing["coupon_code"],
        "payment_method": order_in.payment_method,
        "payment_status": "PAID" if order_in.payment_method != "cod" else "PENDING",
        "delivery_slot": order_in.delivery_slot or "ASAP",
        "note": order_in.note or "",
        "status": "ACCEPTED",
        "eta_mins": 25,
    }
    _ORDERS[order_id] = order
    _ORDER_HISTORY.setdefault(order_in.session_id, []).append(order_id)

    return {
        "cart_summary": {
            "items": items,
            "subtotal": pricing["subtotal"],
            "discount": pricing["discount"],
            "delivery_fee": pricing["delivery_fee"],
            "tax": pricing["tax"],
            "total_price": pricing["total_price"],
        },
        "order_result": {"order": order},
    }


@app.get("/api/track/{order_id}")
def api_track(order_id: str):
    order = _ORDERS.get(order_id)
    if not order:
        return {"error": f"No such order_id: {order_id}"}
    if order["status"] in {"CANCELLED", "DELIVERED"}:
        return {"order_id": order_id, "status": order["status"], "eta_mins": 0}

    stages = ["ACCEPTED", "PREPARING", "PICKED_UP", "OUT_FOR_DELIVERY", "DELIVERED"]
    current_index = stages.index(order["status"])
    if current_index < len(stages) - 1:
        next_index = current_index + 1
        order["status"] = stages[next_index]
        order["eta_mins"] = max(25 - next_index * 5, 8)

    return {
        "order_id": order_id,
        "status": order["status"],
        "eta_mins": order["eta_mins"],
    }


@app.post("/api/cancel/{order_id}")
def api_cancel(order_id: str):
    order = _ORDERS.get(order_id)
    if not order:
        return {"error": f"No such order_id: {order_id}"}
    order["status"] = "CANCELLED"
    return {
        "order_id": order_id,
        "status": "CANCELLED",
        "refund": round(order.get("total_price", 0), 2),
    }


@app.get("/api/history/{session_id}")
def api_history(session_id: str):
    order_ids = _ORDER_HISTORY.get(session_id, [])
    history = []
    for order_id in order_ids:
        order = _ORDERS.get(order_id)
        if order:
            history.append(order)
    return {"orders": history}


# Serve frontend
_FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")


@app.get("/")
def index():
    return FileResponse(os.path.join(_FRONTEND_DIR, "index.html"))


app.mount("/static", StaticFiles(directory=_FRONTEND_DIR), name="static")
