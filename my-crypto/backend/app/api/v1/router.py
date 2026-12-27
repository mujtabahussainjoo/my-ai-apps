from fastapi import APIRouter

from app.api.v1 import app_views, auth, demo, health, live, markets

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(markets.router)
api_router.include_router(demo.router)
api_router.include_router(live.router)
api_router.include_router(app_views.router)
