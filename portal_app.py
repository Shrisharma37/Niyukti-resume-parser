"""Student Portal Jinja2 frontend server supplying configured Resume Parser URL."""
import os
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

# Load environment configuration without overriding explicit process environment variables
load_dotenv(BASE_DIR / ".env", override=False)
load_dotenv(BASE_DIR / "backend" / ".env", override=False)

BRANCH_OPTIONS = [
    ("CSE", "CSE \u2013 Computer Science Engineering"),
    ("CSE-AIML", "CSE-AIML \u2013 CSE Artificial Intelligence and ML"),
    ("CSE-DS", "CSE-DS \u2013 CSE Data Science"),
    ("IT", "IT \u2013 Information Technology"),
    ("ECE", "ECE \u2013 Electronics and Communication"),
    ("EE", "EE \u2013 Electrical Engineering"),
    ("ME", "ME \u2013 Mechanical Engineering"),
    ("CE", "CE \u2013 Civil Engineering"),
]

GRADUATION_YEARS = [2027, 2028, 2029, 2030]


def get_resume_parser_url() -> str:
    """Return configured RESUME_PARSER_URL stripped of trailing slash, or empty string."""
    return (os.getenv("RESUME_PARSER_URL") or "").strip().rstrip("/")


app = FastAPI(title="NIYUKTI Student Portal")
app.mount("/portal-static", StaticFiles(directory=str(STATIC_DIR)), name="portal_static")
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """Render the NIYUKTI home portal page."""
    return templates.TemplateResponse(request, "index.html")


@app.get("/student", response_class=HTMLResponse)
async def student_registration_page(request: Request):
    """Render the student registration form pointing to the Resume Parser backend."""
    resume_parser_url = get_resume_parser_url()
    return templates.TemplateResponse(
        request,
        "student.html",
        {
            "branches": BRANCH_OPTIONS,
            "graduation_years": GRADUATION_YEARS,
            "resume_parser_url": resume_parser_url,
            "form": {},
            "error": request.query_params.get("error"),
        },
    )


@app.get("/tp", response_class=HTMLResponse)
async def tp_portal_page(request: Request):
    """Render the T&P dashboard template."""
    return templates.TemplateResponse(request, "tp_dashboard.html")
