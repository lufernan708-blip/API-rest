from fastapi import APIRouter

from app.api.v1.routes import auth, segurados

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(segurados.router)
api_router.include_router(segurados.recenseados_router)
