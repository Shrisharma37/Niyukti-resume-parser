"""FastAPI application entry point for the unified NIYUKTI Web Service."""
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.api.routes.resumes import router as resumes_router
from app.portal.router import router as portal_router
from app.student_registration.router import router as student_registration_router

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent.parent
FRONTEND_DIR = WORKSPACE_ROOT / "frontend"
PORTAL_STATIC_DIR = WORKSPACE_ROOT / "static"

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Unified NIYUKTI Platform: Student Portal, Registration, and Resume Parsing System.",
)

if settings.CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

# Serve portal and parser static assets on separate non-colliding paths
app.mount("/portal-static", StaticFiles(directory=str(PORTAL_STATIC_DIR)), name="portal_static")
app.mount("/parser-static", StaticFiles(directory=str(FRONTEND_DIR)), name="parser_static")

# Register module routers
app.include_router(portal_router)
app.include_router(student_registration_router)
app.include_router(resumes_router, prefix=settings.API_V1_PREFIX)


@app.get("/resume-parser", include_in_schema=False)
def serve_resume_parser():
    """Serve the existing HTML5/CSS3/Vanilla JS resume parser interface."""
    return FileResponse(str(FRONTEND_DIR / "index.html"))


@app.get("/health")
def health_check():
    return {"status": "healthy"}
