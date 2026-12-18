"""FastAPI routes and context dependency for student registration."""
from dataclasses import dataclass
import html
import logging
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.core.config import settings
from app.student_registration.schemas import (
    RegistrationContextResponse,
    StudentDetailsSchema,
)
from app.student_registration.service import (
    RegistrationExpiredError,
    RegistrationMissingError,
    RegistrationNotFoundError,
    RegistrationStorageError,
    RegistrationValidationError,
    StudentRegistrationService,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Student Registration"])
_registration_service = StudentRegistrationService()


@dataclass(frozen=True)
class RegistrationContext:
    """Authenticated registration context resolved from the HttpOnly cookie."""

    registration_id: str
    student_details: StudentDetailsSchema


def get_registration_service() -> StudentRegistrationService:
    """Dependency provider for `StudentRegistrationService` (overridable in tests)."""
    return _registration_service


def _wants_json(request: Request) -> bool:
    accept = (request.headers.get("accept") or "").lower()
    return "application/json" in accept and "text/html" not in accept


def _build_portal_student_url() -> str:
    base = (settings.STUDENT_PORTAL_URL or "").strip().rstrip("/")
    return f"{base}/student" if base else "/student"


def _render_error_page(title: str, errors: list[str], status_code: int) -> HTMLResponse:
    back_url = _build_portal_student_url()
    back_link = (
        f'<a class="btn" href="{html.escape(back_url)}">Back to Student Registration</a>'
        if back_url
        else '<a class="btn" href="javascript:history.back()">Go Back to Registration</a>'
    )
    items_html = "".join(f"<li>{html.escape(err)}</li>" for err in errors)
    body = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(title)} | Niyukti</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f5f7fb; color: #182230; margin: 0; padding: 2rem 1rem; }}
    .card {{ max-width: 560px; margin: 2rem auto; background: #fff; border: 1px solid #fecaca; border-radius: 10px; padding: 1.75rem; box-shadow: 0 4px 16px rgba(15, 23, 42, 0.05); }}
    h1 {{ margin-top: 0; font-size: 1.35rem; color: #991b1b; }}
    ul {{ padding-left: 1.25rem; color: #7f1d1d; }}
    .btn {{ display: inline-block; margin-top: 1rem; background: #2563eb; color: #fff; text-decoration: none; padding: 0.65rem 1.15rem; border-radius: 6px; font-weight: 600; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>{html.escape(title)}</h1>
    <ul>{items_html}</ul>
    {back_link}
  </div>
</body>
</html>"""
    return HTMLResponse(content=body, status_code=status_code)


def require_valid_registration(
    request: Request,
    service: StudentRegistrationService = Depends(get_registration_service),
) -> RegistrationContext:
    """FastAPI dependency that blocks requests without a valid registration cookie."""
    registration_id = request.cookies.get(settings.REGISTRATION_COOKIE_NAME)
    try:
        student_details = service.validate_registration_context(registration_id)
    except RegistrationMissingError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
    except RegistrationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
    except RegistrationExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail=str(exc),
        ) from exc
    except RegistrationStorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to validate student registration due to database error.",
        ) from exc

    return RegistrationContext(
        registration_id=registration_id.strip(),
        student_details=student_details,
    )


@router.post("/student/register", status_code=status.HTTP_303_SEE_OTHER)
async def register_student(
    request: Request,
    name: Optional[str] = Form(None),
    enrollment: Optional[str] = Form(None),
    branch: Optional[str] = Form(None),
    college: Optional[str] = Form(None),
    course: Optional[str] = Form(None),
    graduation_year: Optional[str] = Form(None),
    cgpa: Optional[str] = Form(None),
    backlogs: Optional[str] = Form(None),
    service: StudentRegistrationService = Depends(get_registration_service),
):
    """Validate and temporarily persist student registration, set HttpOnly cookie, and redirect."""
    raw_payload = {
        "name": name,
        "enrollment": enrollment,
        "branch": branch,
        "college": college,
        "course": course,
        "graduation_year": graduation_year,
        "cgpa": cgpa,
        "backlogs": backlogs,
    }

    try:
        registration_id, _, _ = service.register_student(raw_payload)
    except RegistrationValidationError as exc:
        logger.warning("[STUDENT_REGISTER] Validation failed: %s", exc.errors)
        if _wants_json(request):
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                content={"detail": exc.errors[0], "errors": exc.errors},
            )
        return _render_error_page(
            "Invalid Student Registration Details",
            exc.errors,
            status.HTTP_400_BAD_REQUEST,
        )
    except RegistrationStorageError as exc:
        logger.error("[STUDENT_REGISTER] Storage failure: %s", str(exc))
        err_msg = "Could not store registration details due to a database connection error. Please try again."
        if _wants_json(request):
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"detail": err_msg},
            )
        return _render_error_page(
            "Registration Temporarily Unavailable",
            [err_msg],
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    redirect_response = RedirectResponse(url="/resume-parser", status_code=status.HTTP_303_SEE_OTHER)
    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )
    redirect_response.set_cookie(
        key=settings.REGISTRATION_COOKIE_NAME,
        value=registration_id,
        max_age=settings.REGISTRATION_TTL_MINUTES * 60,
        httponly=True,
        samesite="lax",
        secure=is_https,
        path="/",
    )
    return redirect_response


@router.get(
    "/student/context",
    response_model=RegistrationContextResponse,
    status_code=status.HTTP_200_OK,
)
async def get_registration_context(
    request: Request,
    service: StudentRegistrationService = Depends(get_registration_service),
):
    """Verify the active HttpOnly registration session for the resume parser frontend."""
    portal_url = (settings.STUDENT_PORTAL_URL or "").strip().rstrip("/") or None
    registration_id = request.cookies.get(settings.REGISTRATION_COOKIE_NAME)

    try:
        details = service.validate_registration_context(registration_id)
    except (RegistrationMissingError, RegistrationNotFoundError) as exc:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={
                "valid": False,
                "detail": str(exc),
                "portal_url": portal_url,
            },
        )
    except RegistrationExpiredError as exc:
        return JSONResponse(
            status_code=status.HTTP_410_GONE,
            content={
                "valid": False,
                "detail": str(exc),
                "portal_url": portal_url,
            },
        )
    except RegistrationStorageError as exc:
        logger.error("[STUDENT_CONTEXT] Storage failure: %s", str(exc))
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "valid": False,
                "detail": "Unable to verify registration session due to database error.",
                "portal_url": portal_url,
            },
        )

    return RegistrationContextResponse(
        valid=True,
        message="Student registration context is valid.",
        student_details=details,
        portal_url=portal_url,
    )
