"""Central API v1 router for LAVA Backend."""

from fastapi import APIRouter

from routes.v1 import admin, auth, webhook, whatsapp

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router, prefix="/auth", tags=["Admin Auth"])
api_router.include_router(webhook.router, prefix="/webhook", tags=["WhatsApp Direct Webhook"])
api_router.include_router(whatsapp.router, prefix="/whatsapp", tags=["WhatsApp Test & Analyze"])
api_router.include_router(admin.router, prefix="/admin", tags=["Admin Dashboard"])
