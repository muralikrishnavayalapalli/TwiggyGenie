"""Official MCP SDK tools for Twiggy Genie commerce services."""

import hashlib
import json
import logging
from contextvars import ContextVar
from typing import Literal

from fastapi import HTTPException
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field

from app.clock import current_time
from app.config import settings
from app.db.models import AuthToken, User
from app.db.session import SessionLocal
from app.schemas import Allergens, Diet
from app.services.commerce import (
    add_cart_item,
    cart_payload,
    get_cart,
    order_payload,
    owned_order,
    set_cart_quantity,
)
from app.services.commerce import cancel_order as cancel_order_service
from app.services.commerce import get_menu as get_menu_service
from app.services.commerce import place_order as place_order_service
from app.services.commerce import preview_order as preview_order_service
from app.services.commerce import search_restaurants as search_restaurants_service

logger = logging.getLogger(__name__)
bearer_token: ContextVar[str | None] = ContextVar("mcp_bearer_token", default=None)
mcp = FastMCP(
    "Twiggy Genie",
    # Each request authenticates on its own, so no session can carry another user's identity.
    stateless_http=True,
    transport_security=TransportSecuritySettings(
        allowed_hosts=settings.mcp_hosts,
        allowed_origins=settings.mcp_origins,
    ),
)


class MatchingDish(BaseModel):
    id: str
    name: str
    price: int
    spice_level: int
    veg_type: Literal["veg", "egg", "nonveg"]
    allergens: list[str]


class RestaurantResult(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int
    is_open: bool
    eta_minutes: int
    matching_dishes: list[MatchingDish]


class MenuDish(BaseModel):
    id: str
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float


class MenuResult(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    menu: list[MenuDish]


class CartItemResult(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    allergens: list[str]
    line_total: int


class CartResult(BaseModel):
    id: str
    restaurant_id: str | None
    items: list[CartItemResult]
    total: int


class PreviewResult(BaseModel):
    confirmation_id: str
    total: int
    budget: int
    budget_approval_required: bool
    high_value_approval_required: bool


class OrderItemResult(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int


class OrderResult(BaseModel):
    id: str
    restaurant_id: str
    total: int
    delivery_address: str
    placed_at: str
    status: str
    items: list[OrderItemResult]


def _authenticated_user(session):
    token = bearer_token.get()
    if not token:
        raise ToolError('{"code":"AUTH_REQUIRED","message":"Bearer token required"}')
    token_row = session.get(AuthToken, hashlib.sha256(token.encode()).hexdigest())
    if token_row is None or token_row.expires_at <= current_time():
        raise ToolError('{"code":"AUTH_INVALID","message":"Invalid or expired bearer token"}')
    user = session.get(User, token_row.user_id)
    if user is None:
        raise ToolError('{"code":"AUTH_INVALID","message":"Invalid or expired bearer token"}')
    return user


def _run_service(operation):
    try:
        with SessionLocal() as session:
            user = _authenticated_user(session)
            result = operation(session, user, current_time())
            session.commit()
            return result
    except ToolError:
        raise
    except HTTPException as exc:
        detail = exc.detail
        if isinstance(detail, dict):
            code = str(detail.get("code", "REQUEST_REJECTED"))
            message = str(detail.get("message", code))
        else:
            code = str(detail).split(":", 1)[0]
            message = code.replace("_", " ").lower()
        raise ToolError(json.dumps({"code": code, "message": message})) from None
    except Exception:
        logger.exception("MCP tool failed")
        raise ToolError('{"code":"INTERNAL_ERROR","message":"Request failed"}') from None


@mcp.tool()
def search_restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    diet: Diet | None = None,
    max_price: int | None = Field(default=None, ge=0),
    min_rating: float | None = Field(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Field(default=None, ge=1, le=300),
    query: str | None = None,
    min_spice_level: int | None = Field(default=None, ge=0, le=5),
    exclude_allergens: Allergens | None = None,
    max_spice_level: int | None = Field(default=None, ge=0, le=5),
) -> list[RestaurantResult]:
    """Search restaurants in the user's saved city, with up to 3 matching dishes each.

    City, diet and allergens come from the profile. diet and exclude_allergens can only add
    stricter limits. query is a dish, cuisine or restaurant name. Use min_spice_level for
    spicy food and max_spice_level for mild food.
    """
    return _run_service(
        lambda session, user, now: search_restaurants_service(
            session,
            user,
            city,
            cuisine,
            diet,
            max_price,
            min_rating,
            max_eta_minutes,
            query,
            min_spice_level,
            now,
            exclude_allergens,
            max_spice_level,
        )
    )


@mcp.tool()
def get_menu(restaurant_id: str) -> MenuResult:
    """Get a restaurant menu including spice level and preparation time."""
    return _run_service(lambda session, user, now: get_menu_service(session, restaurant_id, now))


@mcp.tool()
def add_to_cart(
    dish_id: str,
    quantity: int = Field(default=1, ge=1, le=99),
    diet: Diet | None = None,
    exclude_allergens: Allergens | None = None,
) -> CartResult:
    """Add a dish after safety, city, and restaurant availability checks.

    The saved diet and allergens always apply. diet and exclude_allergens add stricter limits
    that the user mentioned for this order.
    """
    return _run_service(
        lambda session, user, now: add_cart_item(
            session, user, dish_id, quantity, now, diet, exclude_allergens
        )
    )


@mcp.tool()
def update_cart_item(dish_id: str, quantity: int = Field(ge=0, le=99)) -> CartResult:
    """Set the quantity of a dish already in the cart. Use 0 to remove it."""
    return _run_service(
        lambda session, user, now: set_cart_quantity(session, user, dish_id, quantity, now)
    )


@mcp.tool()
def view_cart() -> CartResult:
    """View the authenticated user's cart."""
    return _run_service(lambda session, user, now: cart_payload(get_cart(session, user, now)))


@mcp.tool()
def preview_order(
    approve_budget: bool = False,
    approve_high_value: bool = False,
) -> PreviewResult:
    """Validate the cart and return a confirmation id that is valid for 5 minutes.

    Above Rs 2000 or the saved budget the first call is always refused with the total. Ask the
    user, and set the approval flag named in the error only if they agree.
    """
    return _run_service(
        lambda session, user, now: preview_order_service(
            session, user, now, approve_budget, approve_high_value
        )
    )


@mcp.tool()
def place_order(confirmation_id: str) -> OrderResult:
    """Place an order using a valid, unexpired, unused confirmation."""
    return _run_service(
        lambda session, user, now: place_order_service(session, user, now, confirmation_id)
    )


@mcp.tool()
def track_order(order_id: str) -> OrderResult:
    """Track an order owned by the authenticated user."""
    return _run_service(
        lambda session, user, now: order_payload(owned_order(session, user, order_id), now)
    )


@mcp.tool()
def cancel_order(order_id: str) -> OrderResult:
    """Cancel an owned order while it remains cancellable."""
    return _run_service(
        lambda session, user, now: cancel_order_service(session, user, order_id, now)
    )
