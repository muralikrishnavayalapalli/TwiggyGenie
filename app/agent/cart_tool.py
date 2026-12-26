"""MCP cart edit tool for multi-turn agent requests."""

from pydantic import Field

from app.agent.cart_agent_service import update_cart_item
from app.mcp import mcp, _run_service


@mcp.tool()
def update_cart_item_tool(
    dish_id: str,
    quantity: int = Field(ge=0, le=99),
):
    """Set a cart item's quantity; use quantity 0 to remove it."""
    return _run_service(
        lambda session, user, now: update_cart_item(session, user, dish_id, quantity, now)
    )
