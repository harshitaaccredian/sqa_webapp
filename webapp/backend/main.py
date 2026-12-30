"""
Standalone FastAPI entrypoint for the React Sales Call QA Webapp.

Does NOT modify any existing Streamlit or backend files.
Run from the project root:
    uvicorn webapp.backend.main:app --reload --port 8000
"""

from contextlib import asynccontextmanager
from pathlib import Path
import sys

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(_PROJECT_ROOT / ".env", override=False)
    load_dotenv(_PROJECT_ROOT.parent / ".env", override=False)
except Exception:
    pass

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from src.api.db import init_db
from src.api.routes import analyze, clean, pipeline, report, stt
from webapp.backend.routes import router as webapp_router

APP_VERSION = "2.0.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    try:
        from src.api.routes.pipeline import resume_stuck_pipelines
        resume_stuck_pipelines()
    except Exception:
        pass
    yield


app = FastAPI(
    title="Accredian Sales Call QA API",
    description="FastAPI backend powering the React Sales Call QA webapp.",
    version=APP_VERSION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount webapp routes + existing core API routes
app.include_router(webapp_router)
app.include_router(stt.router)
app.include_router(pipeline.router)
app.include_router(clean.router)
app.include_router(analyze.router)
app.include_router(report.router)


@app.get("/health", tags=["Health"])
def health_check():
    return {"status": "ok", "version": APP_VERSION}


# Optional built React SPA static serving (when `webapp/frontend/dist` exists)
_FRONTEND_DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if _FRONTEND_DIST.exists():
    _assets_dir = _FRONTEND_DIST / "assets"
    if _assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(_assets_dir)), name="assets")

    @app.get("/", include_in_schema=False)
    def serve_index():
        return FileResponse(str(_FRONTEND_DIST / "index.html"))

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path.startswith(("api/", "docs", "redoc", "openapi.json", "health")):
            return {"detail": "Not Found"}
        candidate = _FRONTEND_DIST / full_path
        if candidate.exists() and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(_FRONTEND_DIST / "index.html"))
else:
    @app.get("/", include_in_schema=False)
    def root():
        return {
            "message": "Accredian Sales Call QA Webapp API",
            "version": APP_VERSION,
            "docs": "/docs",
        }
