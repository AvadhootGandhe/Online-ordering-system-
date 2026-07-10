"""
mock_mcp/server.py

Simulates an MCP (Model Context Protocol) tool server for Swiggy-like food
ordering. Real Swiggy has no public ordering API, so this module stands in
for it with the SAME shape an MCP tool-call interface would have:

    tool_name(**kwargs) -> dict(result)

Each function below is registered in TOOLS with a JSON-schema-like
description, mirroring how a real MCP server advertises tool capabilities
to a client/agent. Swapping this file for a real Swiggy MCP client later
should require no changes in planner/agent.py, only in how tools are
invoked (see MCPClient below).
"""

import json
import uuid
import os
from typing import Optional

_DATA_PATH = os.path.join(os.path.dirname(__file__), "data.json")

with open(_DATA_PATH, "r") as f:
    _DB = json.load(f)

# In-memory "session" state per fake user session (cart + orders)
_CARTS = {}
_ORDERS = {}


def _get_cart(session_id: str):
    return _CARTS.setdefault(session_id, [])


# ---------------------------------------------------------------------------
# MCP Tool Implementations
# ---------------------------------------------------------------------------

def list_restaurants(cuisine: Optional[str] = None, veg_only: Optional[bool] = None):
    """List restaurants, optionally filtered by cuisine / veg_only."""
    results = _DB["restaurants"]
    if cuisine:
        results = [r for r in results if r["cuisine"] == cuisine]
    if veg_only:
        results = [r for r in results if r["veg_only"]]
    return {"restaurants": results}


def get_menu(restaurant_id: str):
    """Fetch menu items (with nutrition info) for a restaurant."""
    menu = _DB["menus"].get(restaurant_id)
    if menu is None:
        return {"error": f"No such restaurant_id: {restaurant_id}"}
    return {"restaurant_id": restaurant_id, "items": menu}


def add_to_cart(session_id: str, restaurant_id: str, item_id: str, qty: int = 1):
    """Add an item to the session's cart."""
    menu = _DB["menus"].get(restaurant_id, [])
    item = next((i for i in menu if i["item_id"] == item_id), None)
    if not item:
        return {"error": f"item_id {item_id} not found in restaurant {restaurant_id}"}

    cart = _get_cart(session_id)
    cart.append({**item, "restaurant_id": restaurant_id, "qty": qty})
    return {"cart": cart}


def view_cart(session_id: str):
    """View current cart contents and computed totals."""
    cart = _get_cart(session_id)
    total_price = sum(i["price"] * i["qty"] for i in cart)
    total_cal = sum(i["calories"] * i["qty"] for i in cart)
    return {"cart": cart, "total_price": total_price, "total_calories": total_cal}


def place_order(session_id: str, address: str):
    """Place an order using the current cart. Clears cart on success."""
    cart = _get_cart(session_id)
    if not cart:
        return {"error": "Cart is empty"}

    order_id = str(uuid.uuid4())[:8]
    total_price = sum(i["price"] * i["qty"] for i in cart)
    order = {
        "order_id": order_id,
        "items": cart,
        "address": address,
        "total_price": total_price,
        "status": "CONFIRMED",
    }
    _ORDERS[order_id] = order
    _CARTS[session_id] = []  # clear cart
    return {"order": order}


def track_order(order_id: str):
    """Simulate order tracking (always returns a plausible in-progress status)."""
    order = _ORDERS.get(order_id)
    if not order:
        return {"error": f"No such order_id: {order_id}"}
    # Simple deterministic simulation of progress
    order["status"] = "OUT_FOR_DELIVERY"
    return {"order_id": order_id, "status": order["status"], "eta_mins": 18}


# ---------------------------------------------------------------------------
# Tool registry (MCP-style manifest) — mirrors how a real MCP server would
# advertise its tools' names, descriptions and input schemas to a client.
# ---------------------------------------------------------------------------

TOOLS = {
    "list_restaurants": {
        "fn": list_restaurants,
        "description": "List restaurants, optionally filtered by cuisine and veg_only.",
        "input_schema": {"cuisine": "string?", "veg_only": "boolean?"},
    },
    "get_menu": {
        "fn": get_menu,
        "description": "Get the menu (with nutrition data) for a restaurant_id.",
        "input_schema": {"restaurant_id": "string"},
    },
    "add_to_cart": {
        "fn": add_to_cart,
        "description": "Add an item_id from a restaurant to the session cart.",
        "input_schema": {
            "session_id": "string",
            "restaurant_id": "string",
            "item_id": "string",
            "qty": "integer?",
        },
    },
    "view_cart": {
        "fn": view_cart,
        "description": "View the current cart and its nutrition/price totals.",
        "input_schema": {"session_id": "string"},
    },
    "place_order": {
        "fn": place_order,
        "description": "Place an order using the current cart contents.",
        "input_schema": {"session_id": "string", "address": "string"},
    },
    "track_order": {
        "fn": track_order,
        "description": "Track the delivery status of a placed order.",
        "input_schema": {"order_id": "string"},
    },
}


class MockMCPClient:
    """
    A minimal stand-in for an MCP client. In a real MCP integration, this
    class would perform a JSON-RPC call over stdio/HTTP to a remote MCP
    server. Here, it just dispatches directly to local Python functions,
    but the call_tool(name, **kwargs) interface is what agent.py depends
    on — so a real client can be substituted without touching the agent.
    """

    def list_tools(self):
        return [
            {"name": name, "description": meta["description"], "input_schema": meta["input_schema"]}
            for name, meta in TOOLS.items()
        ]

    def call_tool(self, name: str, **kwargs):
        if name not in TOOLS:
            return {"error": f"Unknown tool: {name}"}
        return TOOLS[name]["fn"](**kwargs)
