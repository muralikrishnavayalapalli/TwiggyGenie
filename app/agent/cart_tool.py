"""MCP cart edit tool for multi-turn agent requests."""

from pydantic import Field

from app.mcp import _run_service, mcp
from app.services.cart_agent import update_cart_item as update_cart_item_service


@mcp.tool()
def update_cart_item(
    dish_id: str,
    quantity: int = Field(ge=0, le=99),
):
    """Set a cart item's quantity; use quantity 0 to remove it."""
    return _run_service(
        lambda session, user, now: update_cart_item_service(session, user, dish_id, quantity, now)
    )
