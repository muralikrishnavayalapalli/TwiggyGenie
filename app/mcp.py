"""Minimal MCP JSON-RPC endpoint exposing the commerce API as typed tools."""

import hashlib
import json
from datetime import UTC, datetime

from fastapi import APIRouter, Request

from app.db.models import AuthToken, Order, Restaurant, User
from app.db.session import SessionLocal
from app.services.commerce import (
    add_cart_item,
    cart_payload,
    get_cart,
    order_payload,
    owned_order,
    place_order,
    preview_order,
    search_restaurants,
)

router = APIRouter()

TOOLS = [
    {
        "name": "search_restaurants",
        "description": (
            "Search nearby city restaurants with the user's diet/allergen profile applied."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "token": {"type": "string"},
                "city": {"type": "string"},
                "cuisine": {"type": "string"},
                "diet": {"type": "string", "enum": ["veg", "jain", "eggetarian", "nonveg"]},
                "max_price": {"type": "integer", "minimum": 0},
                "min_rating": {"type": "number", "minimum": 0, "maximum": 5},
                "max_eta_minutes": {"type": "integer", "minimum": 1, "maximum": 300},
                "query": {"type": "string"},
            },
            "required": ["token"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_menu",
        "description": "Fetch restaurant menu and allergen/diet information.",
        "inputSchema": {
            "type": "object",
            "properties": {"token": {"type": "string"}, "restaurant_id": {"type": "string"}},
            "required": ["token", "restaurant_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "add_to_cart",
        "description": "Add a dish after enforcing diet, allergen, city and opening checks.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "token": {"type": "string"},
                "dish_id": {"type": "string"},
                "quantity": {"type": "integer", "minimum": 1, "maximum": 99},
            },
            "required": ["token", "dish_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "view_cart",
        "description": "Return the authenticated user's cart.",
        "inputSchema": {
            "type": "object",
            "properties": {"token": {"type": "string"}},
            "required": ["token"],
            "additionalProperties": False,
        },
    },
    {
        "name": "preview_order",
        "description": (
            "Validate cart and return a confirmation id; "
            "approval flags are explicit user approvals."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "token": {"type": "string"},
                "approve_budget": {"type": "boolean"},
                "approve_high_value": {"type": "boolean"},
            },
            "required": ["token"],
            "additionalProperties": False,
        },
    },
    {
        "name": "place_order",
        "description": "Place only against a valid, unused confirmation id.",
        "inputSchema": {
            "type": "object",
            "properties": {"token": {"type": "string"}, "confirmation_id": {"type": "string"}},
            "required": ["token", "confirmation_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_orders",
        "description": "List authenticated user's orders.",
        "inputSchema": {
            "type": "object",
            "properties": {"token": {"type": "string"}},
            "required": ["token"],
            "additionalProperties": False,
        },
    },
    {
        "name": "track_order",
        "description": "Fetch status of an order owned by the authenticated user.",
        "inputSchema": {
            "type": "object",
            "properties": {"token": {"type": "string"}, "order_id": {"type": "string"}},
            "required": ["token", "order_id"],
            "additionalProperties": False,
        },
    },
]


def _user(session, token):
    row = session.get(AuthToken, hashlib.sha256(token.encode()).hexdigest())
    if row is None or row.expires_at <= datetime.now(UTC):
        raise ValueError("AUTH_INVALID")
    user = session.get(User, row.user_id)
    if user is None:
        raise ValueError("AUTH_INVALID")
    return user


def _call(name, args):
    now = datetime.now(UTC)
    with SessionLocal() as session:
        user = _user(session, args.get("token", ""))
        if name == "search_restaurants":
            result = search_restaurants(
                session,
                user,
                args.get("city"),
                args.get("cuisine"),
                args.get("diet"),
                args.get("max_price"),
                args.get("min_rating"),
                args.get("max_eta_minutes"),
                args.get("query"),
                now,
            )
        elif name == "get_menu":
            restaurant = session.get(Restaurant, args["restaurant_id"])
            if restaurant is None:
                raise ValueError("RESTAURANT_NOT_FOUND")
            result = {
                "id": restaurant.id,
                "name": restaurant.name,
                "city": restaurant.city,
                "menu": [
                    {
                        "id": d.id,
                        "name": d.name,
                        "veg_type": d.veg_type,
                        "jain_friendly": d.jain_friendly,
                        "allergens": d.allergens,
                        "price": d.price,
                    }
                    for d in restaurant.dishes
                ],
            }
        elif name == "add_to_cart":
            result = add_cart_item(session, user, args["dish_id"], args.get("quantity", 1), now)
            session.commit()
        elif name == "view_cart":
            result = cart_payload(get_cart(session, user, now))
        elif name == "preview_order":
            result = preview_order(
                session,
                user,
                now,
                args.get("approve_budget", False),
                args.get("approve_high_value", False),
            )
            session.commit()
        elif name == "place_order":
            result = place_order(session, user, now, args["confirmation_id"])
            session.commit()
        elif name == "list_orders":
            result = [
                order_payload(o, now) for o in session.query(Order).filter_by(user_id=user.id).all()
            ]
        elif name == "track_order":
            result = order_payload(owned_order(session, user, args["order_id"]), now)
        else:
            raise ValueError("TOOL_NOT_FOUND")
        return result


@router.post("/mcp")
async def mcp(request: Request):
    payload = await request.json()
    method = payload.get("method")
    rid = payload.get("id")
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": rid,
            "result": {
                "protocolVersion": "2025-03-26",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "Twiggy Genie", "version": "1.0.0"},
            },
        }
    if method == "notifications/initialized":
        return {}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = payload.get("params", {})
        name = params.get("name")
        args = params.get("arguments", {})
        try:
            result = _call(name, args)
            return {
                "jsonrpc": "2.0",
                "id": rid,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(result)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            code = str(exc.detail if hasattr(exc, "detail") else exc)
            return {
                "jsonrpc": "2.0",
                "id": rid,
                "result": {
                    "content": [{"type": "text", "text": code}],
                    "isError": True,
                    "errorCode": code,
                },
            }
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "METHOD_NOT_FOUND"}}
