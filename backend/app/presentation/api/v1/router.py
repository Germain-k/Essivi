from fastapi import APIRouter

from app.presentation.api.v1 import audit, auth, catalog, clients, dashboard, deliveries, orders, stock, users

api_router = APIRouter()
for module in (auth, users, catalog, clients, orders, deliveries, stock, dashboard, audit):
    api_router.include_router(module.router)
