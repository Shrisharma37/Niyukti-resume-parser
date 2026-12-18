"""Student and NIYUKTI portal Jinja2 router."""
from pathlib import Path
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.student_registration.schemas import ALLOWED_GRADUATION_YEARS, BRANCH_OPTIONS

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent.parent.parent
TEMPLATES_DIR = WORKSPACE_ROOT / "templates"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

router = APIRouter(tags=["Portal"])


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
async def portal_home(request: Request):
    """Render the NIYUKTI landing page."""
    return templates.TemplateResponse(request, "index.html")


@router.get("/student", response_class=HTMLResponse, include_in_schema=False)
async def student_registration_page(request: Request):
    """Render the student registration form pointing to /student/register."""
    resume_parser_url = (settings.RESUME_PARSER_URL or "").strip().rstrip("/")
    return templates.TemplateResponse(
        request,
        "student.html",
        {
            "branches": BRANCH_OPTIONS,
            "graduation_years": list(ALLOWED_GRADUATION_YEARS),
            "resume_parser_url": resume_parser_url,
            "form": {},
            "error": request.query_params.get("error"),
        },
    )


@router.get("/tp", response_class=HTMLResponse, include_in_schema=False)
async def tp_portal_page(request: Request):
    """Render the T&P dashboard landing page."""
    return templates.TemplateResponse(request, "tp_dashboard.html")
