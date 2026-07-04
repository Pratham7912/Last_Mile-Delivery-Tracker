import os
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pymongo.errors import PyMongoError

from config import settings
from database import init_db, users_collection
from seed import run_seed
from routes import auth, admin, orders

# Configure Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("main")

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifespan event handler. Runs on application startup and shutdown.
    """
    logger.info("Starting up Last-Mile Tracker API...")
    # Initialize DB indexes
    await init_db()
    
    # Auto-seed the database if no users exist
    try:
        user_count = await users_collection.count_documents({})
        if user_count == 0:
            logger.info("No registered users found. Running auto-seeder...")
            await run_seed()
            logger.info("Auto-seeding completed.")
    except Exception as e:
        logger.error(f"Failed to auto-seed database: {e}")
        
    yield
    logger.info("Shutting down Last-Mile Tracker API...")

app = FastAPI(
    title="Last-Mile Delivery Tracker API",
    description="Backend API for managing logistics, rate calculations, and routing agents.",
    version="1.0.0",
    lifespan=lifespan
)

@app.exception_handler(PyMongoError)
async def mongo_exception_handler(request: Request, exc: PyMongoError):
    logger.error(f"Database connection error: {exc}")
    return JSONResponse(
        status_code=503,
        content={"detail": "Logistics database is offline or connection timed out. Please ensure MongoDB is started."}
    )


# CORS configuration for local client-side interaction
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register Backend Routers
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(orders.router)

# Mount Frontend Static Files at the root.
# API routes take precedence, anything else will fall back to static files.
# Verify that the frontend folder exists, if not logs warning (useful for standalone API deployment checks)
frontend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend"))
if os.path.exists(frontend_dir):
    app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")
    logger.info(f"Frontend static files mounted from: {frontend_dir}")
else:
    logger.warning(f"Frontend static directory not found at: {frontend_dir}. Serving API endpoints only.")
