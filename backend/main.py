from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
from pathlib import Path
import uvicorn

from routers import upload, query
from config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: ensure temp directory exists
    settings.TEMP_DIR.mkdir(parents=True, exist_ok=True)
    yield
    # Shutdown: cleanup temp files (optional graceful cleanup)


app = FastAPI(
    title="CSV Data Analyst API",
    description="Upload CSV files, auto-generate metadata, ask questions answered by LLM-generated pandas code",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # Restrict in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(upload.router, prefix="/api", tags=["upload"])
app.include_router(query.router, prefix="/api", tags=["query"])

# Serve the frontend static files — must be mounted AFTER API routes
FRONTEND_DIR = Path(__file__).parent.parent / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")


@app.get("/health", tags=["health"])
async def root():
    return {"status": "ok", "message": "CSV Data Analyst API is running"}


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
