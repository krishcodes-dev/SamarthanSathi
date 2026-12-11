"""API v1 router."""

from fastapi import APIRouter

from app.api.routes.audit import router as audit_router
from app.api.routes.auth import router as auth_router
from app.api.routes.feedback import router as feedback_router
from app.api.routes.preview import router as preview_router
from app.api.routes.providers import router as providers_router
from app.api.routes.requests import router as requests_router
from app.api.routes.resources import router as resources_router
from app.api.routes.status import router as status_router
from app.api.routes.stream import router as stream_router
from app.api.routes.telegram import router as telegram_router
from app.api.routes.whatsapp import router as whatsapp_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(preview_router)
api_router.include_router(requests_router)
api_router.include_router(feedback_router)
api_router.include_router(providers_router)
api_router.include_router(resources_router)
api_router.include_router(stream_router)
api_router.include_router(audit_router)
api_router.include_router(status_router)
api_router.include_router(telegram_router)
api_router.include_router(whatsapp_router)
