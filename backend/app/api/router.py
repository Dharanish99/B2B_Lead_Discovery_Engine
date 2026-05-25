from fastapi import APIRouter
from app.api.endpoints.jobs import router as jobs_router
from app.api.endpoints.leads import router as leads_router

api_router = APIRouter()

# Include endpoint sub-routers with clean tags and prefixes
api_router.include_router(jobs_router, prefix="/jobs", tags=["Jobs"])
api_router.include_router(leads_router, prefix="/leads", tags=["Leads"])
