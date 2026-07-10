"""
planner/agent.py

The "agent" that ties together:
  1. Rule-based nutrition engine (planner/nutrition.py)
  2. Mock Swiggy MCP tool server (mock_mcp/server.py)

Responsibilities:
  - Compute per-meal nutrition targets for a user profile
  - Query the MCP tool server for restaurants/menus matching diet preference
  - Score & pick the best-fit item per meal
  - Build a cart via MCP tool calls
  - Place the order via MCP tool calls

This is intentionally NOT an LLM agent — it's a deterministic orchestrator,
per the "rule-based" scope decision. The architecture doc explains how an
LLM layer could be added on top for conversational flexibility without
touching this core logic.
"""

from typing import List
from planner.nutrition import UserProfile, per_meal_targets, score_item
from mock_mcp.server import MockMCPClient

mcp = MockMCPClient()


def _candidate_items(veg_only: bool) -> List[dict]:
    """Pull all menu items across all restaurants matching diet filter."""
    restaurants = mcp.call_tool("list_restaurants", veg_only=veg_only if veg_only else None)["restaurants"]
    items = []
    for r in restaurants:
        menu = mcp.call_tool("get_menu", restaurant_id=r["id"])["items"]
        for item in menu:
            if veg_only and not item["veg"]:
                continue
            items.append({**item, "restaurant_id": r["id"], "restaurant_name": r["name"]})
    return items


def build_meal_plan(profile: UserProfile) -> dict:
    """
    Returns a dict:
      {
        "daily_totals": {...},
        "meals": {
          "breakfast": {"target": {...}, "chosen_item": {...}, "score": float},
          ...
        }
      }
    """
    targets = per_meal_targets(profile)
    daily_totals = targets.pop("_daily_totals")

    veg_only = profile.diet == "veg"
    pool = _candidate_items(veg_only)

    meals = {}
    remaining = pool.copy()
    for meal_name, target in targets.items():
        scored = sorted(remaining, key=lambda item: score_item(item, target))
        best = scored[0] if scored else None
        meals[meal_name] = {
            "target": target,
            "chosen_item": best,
            "score": round(score_item(best, target), 3) if best else None,
        }
        if best:
            remaining = [item for item in remaining if item["item_id"] != best["item_id"]]

    return {"daily_totals": daily_totals, "meals": meals}


def order_meal_plan(session_id: str, meal_plan: dict, address: str) -> dict:
    """
    Adds each chosen item in the meal plan to the cart, then places one
    consolidated order via the mock MCP tools.
    """
    for meal_name, meal in meal_plan["meals"].items():
        item = meal["chosen_item"]
        if not item:
            continue
        mcp.call_tool(
            "add_to_cart",
            session_id=session_id,
            restaurant_id=item["restaurant_id"],
            item_id=item["item_id"],
            qty=1,
        )

    cart_summary = mcp.call_tool("view_cart", session_id=session_id)
    order_result = mcp.call_tool("place_order", session_id=session_id, address=address)
    return {"cart_summary": cart_summary, "order_result": order_result}


def track(order_id: str) -> dict:
    return mcp.call_tool("track_order", order_id=order_id)
