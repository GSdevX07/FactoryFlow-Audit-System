"""FastAPI application entrypoint wiring unified routers, schema init, and seed."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import CORS_ORIGINS
from app.database import SessionLocal, init_db
from app.routers import auth_routes, masters, orders, payments, production, purchases, reports
from app.seed import seed_benchmark_data


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        seed_benchmark_data(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="NIT Trichy Unified Order-to-Audit System",
    version="3.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_routes.router)
app.include_router(masters.router)
app.include_router(purchases.router)
app.include_router(production.router)
app.include_router(orders.router)
app.include_router(payments.router)
app.include_router(reports.router)
