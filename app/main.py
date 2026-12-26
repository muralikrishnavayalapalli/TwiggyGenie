from fastapi import FastAPI

from app.api.auth import router as auth_router
from app.api.cart import router as cart_router
from app.api.eval import router as eval_router
from app.api.health import router as health_router
from app.api.orders import router as orders_router
from app.api.restaurants import router as restaurants_router
from app.mcp import router as mcp_router

app = FastAPI(title="Twiggy Genie")
app.include_router(health_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(eval_router, prefix="/api")
app.include_router(restaurants_router, prefix="/api")
app.include_router(cart_router, prefix="/api")
app.include_router(orders_router, prefix="/api")
app.include_router(mcp_router)
