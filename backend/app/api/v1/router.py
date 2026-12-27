from fastapi import APIRouter

from app.api.v1 import accounting, auth, billing, excel, finance, flats, payments, reconciliation, societies, society_structure, summaries

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(societies.router)
api_router.include_router(society_structure.router)
api_router.include_router(accounting.router)
api_router.include_router(finance.router)
api_router.include_router(flats.router)
api_router.include_router(billing.router)
api_router.include_router(payments.router)
api_router.include_router(reconciliation.router)
api_router.include_router(summaries.router)
api_router.include_router(excel.router)
