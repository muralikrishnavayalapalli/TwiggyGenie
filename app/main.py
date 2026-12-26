import hashlib
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from mcp.server.transport_security import TransportSecuritySettings

from app.api.auth import router as auth_router
from app.api.cart import router as cart_router
from app.api.eval import router as eval_router
from app.api.health import router as health_router
from app.api.orders import router as orders_router
from app.api.restaurants import router as restaurants_router
from app.clock import current_time
from app.config import settings
from app.db.models import AuthToken, User
from app.db.session import SessionLocal
from app.mcp import bearer_token, mcp

mcp_app = mcp.streamable_http_app(
    streamable_http_path="/mcp",
    transport_security=TransportSecuritySettings(
        allowed_hosts=settings.mcp_hosts,
        allowed_origins=settings.mcp_origins,
    ),
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)


@app.middleware("http")
async def authenticate_mcp(request: Request, call_next):
    if request.url.path != "/mcp":
        return await call_next(request)

    authorization = request.headers.get("Authorization", "")
    scheme, separator, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not separator or not token.strip():
        return JSONResponse(status_code=401, content={"detail": "Bearer token required"})

    token = token.strip()
    with SessionLocal() as session:
        token_row = session.get(AuthToken, hashlib.sha256(token.encode()).hexdigest())
        if (
            token_row is None
            or token_row.expires_at <= current_time()
            or session.get(User, token_row.user_id) is None
        ):
            return JSONResponse(
                status_code=401, content={"detail": "Invalid or expired bearer token"}
            )

    marker = bearer_token.set(token)
    try:
        return await call_next(request)
    finally:
        bearer_token.reset(marker)


app.include_router(health_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(eval_router, prefix="/api")
app.include_router(restaurants_router, prefix="/api")
app.include_router(cart_router, prefix="/api")
app.include_router(orders_router, prefix="/api")
app.mount("/", mcp_app)
