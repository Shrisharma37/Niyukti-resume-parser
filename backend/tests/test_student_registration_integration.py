"""End-to-end integration tests for NIYUKTI student registration and resume parser integration."""
from datetime import datetime, timedelta, timezone
import io
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional
from unittest.mock import patch

from bson import ObjectId
from docx import Document
import fitz
from fastapi.testclient import TestClient
import pytest
from pymongo.errors import DuplicateKeyError

BACKEND_DIR = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from app.api.routes.resumes import get_integration_service, resume_service  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.integrations.integration_service import IntegrationService  # noqa: E402
from app.integrations.student_resume_merger import merge_student_details  # noqa: E402
from app.main import app  # noqa: E402
from app.repositories.resume_repository import ResumeRepository, ResumeRepositoryError  # noqa: E402
from app.schemas.resume_schema import CombinedResumeSchema, TargetResumeSchema  # noqa: E402
from app.student_registration.repository import StudentRegistrationRepository  # noqa: E402
from app.student_registration.router import get_registration_service  # noqa: E402
from app.student_registration.schemas import StudentDetailsSchema  # noqa: E402
from app.student_registration.service import StudentRegistrationService  # noqa: E402
import portal_app  # noqa: E402


class _InsertOneResult:
    def __init__(self, inserted_id: ObjectId, acknowledged: bool = True):
        self.inserted_id = inserted_id
        self.acknowledged = acknowledged


class _UpdateResult:
    def __init__(self, upserted_id: Optional[ObjectId], acknowledged: bool = True):
        self.upserted_id = upserted_id
        self.acknowledged = acknowledged


class _DeleteResult:
    def __init__(self, deleted_count: int):
        self.deleted_count = deleted_count


class InMemoryCollection:
    """Lightweight PyMongo-compatible collection double for deterministic testing."""

    def __init__(self, unique_field: Optional[str] = None):
        self.docs: List[Dict[str, Any]] = []
        self.unique_field = unique_field
        self.indexes: List[Dict[str, Any]] = []

    def create_index(self, keys, **kwargs):
        self.indexes.append({"keys": keys, "kwargs": kwargs})

    def insert_one(self, doc: Dict[str, Any]) -> _InsertOneResult:
        if self.unique_field and any(
            d.get(self.unique_field) == doc.get(self.unique_field) for d in self.docs
        ):
            raise DuplicateKeyError(f"Duplicate {self.unique_field}")
        stored = dict(doc)
        stored.setdefault("_id", ObjectId())
        self.docs.append(stored)
        return _InsertOneResult(stored["_id"])

    def find_one(self, query: Dict[str, Any], projection: Optional[Dict[str, int]] = None):
        for d in self.docs:
            if all(d.get(k) == v for k, v in query.items()):
                if projection:
                    return {k: d[k] for k in projection if k in d} | {"_id": d["_id"]}
                return dict(d)
        return None

    def update_one(self, query: Dict[str, Any], update: Dict[str, Any], upsert: bool = False):
        existing = self.find_one(query)
        if existing is not None:
            return _UpdateResult(upserted_id=None, acknowledged=True)
        if upsert and "$setOnInsert" in update:
            new_doc = dict(update["$setOnInsert"])
            oid = ObjectId()
            new_doc["_id"] = oid
            self.docs.append(new_doc)
            return _UpdateResult(upserted_id=oid, acknowledged=True)
        return _UpdateResult(upserted_id=None, acknowledged=True)

    def delete_one(self, query: Dict[str, Any]) -> _DeleteResult:
        for idx, d in enumerate(self.docs):
            if all(d.get(k) == v for k, v in query.items()):
                self.docs.pop(idx)
                return _DeleteResult(1)
        return _DeleteResult(0)

    def count_documents(self, query: Dict[str, Any]) -> int:
        return sum(1 for d in self.docs if all(d.get(k) == v for k, v in query.items()))


def _build_sample_pdf_bytes() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    resume_text = (
        "Aarav Sharma\n"
        "aarav.sharma@example.com | +91-9876543210 | Bhopal, India\n"
        "https://github.com/aaravsharma | https://linkedin.com/in/aaravsharma\n\n"
        "EDUCATION\n"
        "LNCT Bhopal\n"
        "B.Tech in Computer Science and Engineering (2024 - 2028)\n"
        "CGPA: 7.95 / 10\n"
        "Class 12: 88.5%\n"
        "Class 10: 91.2%\n\n"
        "TECHNICAL SKILLS\n"
        "Python, FastAPI, MongoDB, Docker, Git\n\n"
        "CERTIFICATIONS\n"
        "Python Programming Bootcamp\n"
    )
    page.insert_text((50, 72), resume_text, fontsize=11)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _build_sample_docx_bytes() -> bytes:
    doc = Document()
    doc.add_paragraph("Priya Verma")
    doc.add_paragraph("priya.verma@example.com | +91-9123456789 | Indore, India")
    doc.add_paragraph("EDUCATION")
    doc.add_paragraph("RGPV University — B.Tech Information Technology (2024 - 2028), CGPA: 8.6")
    doc.add_paragraph("TECHNICAL SKILLS")
    doc.add_paragraph("Java, SQL, React, MongoDB")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


@pytest.fixture()
def isolated_env():
    reg_collection = InMemoryCollection(unique_field="registration_id")
    resumes_collection = InMemoryCollection(unique_field="parse_id")

    reg_repo = StudentRegistrationRepository()
    reg_repo.get_collection = lambda: reg_collection  # type: ignore[method-assign]
    reg_service = StudentRegistrationService(repository=reg_repo)

    res_repo = ResumeRepository()
    res_repo.get_collection = lambda: resumes_collection  # type: ignore[method-assign]

    integ_service = IntegrationService(
        registration_service=reg_service,
        resume_repository=res_repo,
    )

    orig_resume_repo = resume_service.repository
    resume_service.repository = res_repo

    app.dependency_overrides[get_registration_service] = lambda: reg_service
    app.dependency_overrides[get_integration_service] = lambda: integ_service

    client = TestClient(app)
    try:
        yield {
            "client": client,
            "reg_collection": reg_collection,
            "resumes_collection": resumes_collection,
            "reg_service": reg_service,
            "res_repo": res_repo,
            "integ_service": integ_service,
        }
    finally:
        app.dependency_overrides.clear()
        resume_service.repository = orig_resume_repo


def _valid_registration_form() -> Dict[str, str]:
    return {
        "name": "  Harshit Verma  ",
        "enrollment": " 10176CS241190 ",
        "branch": "CSE",
        "college": " LNCT Bhopal ",
        "course": " B.Tech ",
        "graduation_year": "2028",
        "cgpa": "8.25",
        "backlogs": "2",
    }


def test_1_registration_stores_all_eight_fields_and_sets_httponly_cookie(isolated_env):
    client = isolated_env["client"]
    reg_collection = isolated_env["reg_collection"]

    resp = client.post(
        "/student/register",
        data=_valid_registration_form(),
        follow_redirects=False,
    )

    assert resp.status_code == 303
    assert resp.headers["location"] == "/resume-parser"
    assert "name=" not in resp.headers["location"]
    assert "enrollment=" not in resp.headers["location"]

    set_cookie = resp.headers.get("set-cookie", "")
    assert settings.REGISTRATION_COOKIE_NAME in set_cookie
    assert "HttpOnly" in set_cookie
    assert "samesite=lax" in set_cookie.lower()

    assert len(reg_collection.docs) == 1
    stored = reg_collection.docs[0]
    details = stored["student_details"]
    assert details == {
        "name": "Harshit Verma",
        "enrollment": "10176CS241190",
        "branch": "CSE",
        "college": "LNCT Bhopal",
        "course": "B.Tech",
        "graduation_year": 2028,
        "cgpa": 8.25,
        "backlogs": 2,
    }
    assert isinstance(details["graduation_year"], int)
    assert isinstance(details["cgpa"], float)
    assert isinstance(details["backlogs"], int)
    assert stored["expires_at"] > stored["created_at"]


@pytest.mark.parametrize(
    "bad_field,bad_value",
    [
        ("name", "   "),
        ("enrollment", ""),
        ("branch", "INVALID-BRANCH"),
        ("graduation_year", "2026"),
        ("graduation_year", "2031"),
        ("graduation_year", "2028.5"),
        ("cgpa", "-0.1"),
        ("cgpa", "10.01"),
        ("cgpa", "8.123"),
        ("backlogs", "-1"),
        ("backlogs", "1.5"),
    ],
)
def test_2_registration_validation_rejects_invalid_inputs(isolated_env, bad_field, bad_value):
    client = isolated_env["client"]
    payload = _valid_registration_form()
    payload[bad_field] = bad_value

    resp = client.post(
        "/student/register",
        data=payload,
        headers={"Accept": "application/json"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert len(isolated_env["reg_collection"].docs) == 0


def test_3_unregistered_and_expired_requests_blocked_on_parse_and_save(isolated_env):
    client = isolated_env["client"]
    pdf_bytes = _build_sample_pdf_bytes()

    # Unregistered context check
    ctx_resp = client.get("/student/context")
    assert ctx_resp.status_code == 401

    # Unregistered parse blocked
    parse_resp = client.post(
        "/api/resumes/parse",
        files={"file": ("resume.pdf", pdf_bytes, "application/pdf")},
    )
    assert parse_resp.status_code == 401

    # Unregistered save blocked
    save_resp = client.post(
        "/api/resumes/save",
        json={
            "parse_id": "test-parse-id",
            "filename": "resume.pdf",
            "data": TargetResumeSchema().model_dump(),
        },
    )
    assert save_resp.status_code == 401

    # Invalid cookie blocked
    client.cookies.set(settings.REGISTRATION_COOKIE_NAME, "non-existent-token")
    assert client.post(
        "/api/resumes/parse",
        files={"file": ("resume.pdf", pdf_bytes, "application/pdf")},
    ).status_code == 401

    # Expired registration blocked with 410
    reg_collection = isolated_env["reg_collection"]
    reg_collection.insert_one(
        {
            "registration_id": "expired-token-123",
            "student_details": _valid_registration_form()
            | {"graduation_year": 2028, "cgpa": 8.25, "backlogs": 0},
            "created_at": datetime.now(timezone.utc) - timedelta(hours=2),
            "expires_at": datetime.now(timezone.utc) - timedelta(minutes=1),
        }
    )
    client.cookies.set(settings.REGISTRATION_COOKIE_NAME, "expired-token-123")
    assert client.get("/student/context").status_code == 410
    assert (
        client.post(
            "/api/resumes/parse",
            files={"file": ("resume.pdf", pdf_bytes, "application/pdf")},
        ).status_code
        == 410
    )
    assert (
        client.post(
            "/api/resumes/save",
            json={
                "parse_id": "test-parse-id",
                "filename": "resume.pdf",
                "data": TargetResumeSchema().model_dump(),
            },
        ).status_code
        == 410
    )


def test_4_to_8_full_pdf_and_docx_flow_merges_and_persists_one_document(isolated_env):
    client = isolated_env["client"]
    resumes_collection = isolated_env["resumes_collection"]

    # Register student
    reg_resp = client.post(
        "/student/register",
        data=_valid_registration_form(),
        follow_redirects=False,
    )
    assert reg_resp.status_code == 303

    ctx_resp = client.get("/student/context")
    assert ctx_resp.status_code == 200
    assert ctx_resp.json()["valid"] is True

    # Test PDF parse + automatic save
    pdf_bytes = _build_sample_pdf_bytes()
    parse_pdf_resp = client.post(
        "/api/resumes/parse",
        files={"file": ("aarav_resume.pdf", pdf_bytes, "application/pdf")},
    )
    assert parse_pdf_resp.status_code == 200
    parsed_pdf = parse_pdf_resp.json()
    assert "student_details" not in parsed_pdf["data"]
    assert parsed_pdf["data"]["profile"]["full_name"] == "Aarav Sharma"
    assert parsed_pdf["data"]["education"]["degree"]["cgpa"] == 7.95

    save_pdf_resp = client.post(
        "/api/resumes/save",
        json={
            "parse_id": parsed_pdf["parse_id"],
            "filename": parsed_pdf["filename"],
            "data": parsed_pdf["data"],
        },
    )
    assert save_pdf_resp.status_code == 200
    save_payload = save_pdf_resp.json()
    assert save_payload["saved"] is True
    assert save_payload["already_saved"] is False
    assert list(save_payload["data"].keys())[-1] == "student_details"

    # Verify extracted fields preserved alongside different manual CGPA/backlogs
    saved_data = save_payload["data"]
    assert saved_data["profile"]["full_name"] == "Aarav Sharma"
    assert saved_data["education"]["degree"]["cgpa"] == 7.95
    assert saved_data["student_details"]["name"] == "Harshit Verma"
    assert saved_data["student_details"]["cgpa"] == 8.25
    assert type(saved_data["student_details"]["cgpa"]) is float
    assert saved_data["student_details"]["backlogs"] == 2
    assert type(saved_data["student_details"]["backlogs"]) is int

    # Verify stored MongoDB document structure
    assert len(resumes_collection.docs) == 1
    mongo_doc = resumes_collection.docs[0]
    assert set(mongo_doc.keys()) == {"_id", "parse_id", "filename", "created_at", "data"}
    assert list(mongo_doc["data"].keys())[-1] == "student_details"

    # Test DOCX parse + save
    docx_bytes = _build_sample_docx_bytes()
    parse_docx_resp = client.post(
        "/api/resumes/parse",
        files={
            "file": (
                "priya_resume.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert parse_docx_resp.status_code == 200
    parsed_docx = parse_docx_resp.json()
    assert parsed_docx["data"]["profile"]["full_name"] == "Priya Verma"

    save_docx_resp = client.post(
        "/api/resumes/save",
        json={
            "parse_id": parsed_docx["parse_id"],
            "filename": parsed_docx["filename"],
            "data": parsed_docx["data"],
        },
    )
    assert save_docx_resp.status_code == 200
    assert len(resumes_collection.docs) == 2


def test_9_repeated_save_is_idempotent_without_duplicates(isolated_env):
    client = isolated_env["client"]
    resumes_collection = isolated_env["resumes_collection"]

    client.post("/student/register", data=_valid_registration_form(), follow_redirects=False)
    parse_resp = client.post(
        "/api/resumes/parse",
        files={"file": ("resume.pdf", _build_sample_pdf_bytes(), "application/pdf")},
    )
    parsed = parse_resp.json()

    first = client.post(
        "/api/resumes/save",
        json={"parse_id": parsed["parse_id"], "filename": parsed["filename"], "data": parsed["data"]},
    ).json()
    second = client.post(
        "/api/resumes/save",
        json={"parse_id": parsed["parse_id"], "filename": parsed["filename"], "data": parsed["data"]},
    ).json()

    assert first["document_id"] == second["document_id"]
    assert first["already_saved"] is False
    assert second["already_saved"] is True
    assert resumes_collection.count_documents({"parse_id": parsed["parse_id"]}) == 1


def test_10_failed_save_can_be_retried_without_reparsing(isolated_env):
    client = isolated_env["client"]
    res_repo = isolated_env["res_repo"]
    resumes_collection = isolated_env["resumes_collection"]

    client.post("/student/register", data=_valid_registration_form(), follow_redirects=False)

    with patch.object(resume_service, "parse_resume", wraps=resume_service.parse_resume) as spy_parse:
        parse_resp = client.post(
            "/api/resumes/parse",
            files={"file": ("resume.pdf", _build_sample_pdf_bytes(), "application/pdf")},
        )
        assert parse_resp.status_code == 200
        assert spy_parse.call_count == 1
        parsed = parse_resp.json()

        # First save attempt fails due to transient DB outage
        with patch.object(
            res_repo,
            "save_parsed_resume",
            side_effect=ResumeRepositoryError("Simulated DB connection failure"),
        ):
            failed_resp = client.post(
                "/api/resumes/save",
                json={
                    "parse_id": parsed["parse_id"],
                    "filename": parsed["filename"],
                    "data": parsed["data"],
                },
            )
            assert failed_resp.status_code == 500
            assert len(resumes_collection.docs) == 0

        # Retry save with same parse_id without calling parse again
        retry_resp = client.post(
            "/api/resumes/save",
            json={
                "parse_id": parsed["parse_id"],
                "filename": parsed["filename"],
                "data": parsed["data"],
            },
        )
        assert retry_resp.status_code == 200
        assert retry_resp.json()["saved"] is True
        assert len(resumes_collection.docs) == 1
        assert spy_parse.call_count == 1


def test_merger_preserves_order_and_extracted_fields():
    extracted = TargetResumeSchema.model_validate(
        {
            "profile": {
                "full_name": "Resume Name",
                "contact": {"email": "r@example.com", "phone": "9999999999", "location": "Bhopal"},
                "links": {"github": "https://github.com/r", "linkedin": None, "portfolio": None},
            },
            "education": {
                "degree": {
                    "institution": "Resume College",
                    "Course": "B.Tech",
                    "specialization": "CS",
                    "start_year": 2024,
                    "end_year": 2028,
                    "cgpa": 7.5,
                    "backlogs": 0,
                },
                "schooling": {"class_10_percentage": 90.0, "class_12_percentage": 88.0},
            },
            "technical_skills": {"skills": ["Python", "FastAPI"]},
            "projects": {"skills": ["Docker"]},
            "experience": {"skills": ["SQL"]},
            "certifications": {"skills": ["AWS"]},
        }
    )
    student = StudentDetailsSchema.model_validate(
        {
            "name": "Manual Name",
            "enrollment": "EN123",
            "branch": "CSE-AIML",
            "college": "Manual College",
            "course": "B.Tech",
            "graduation_year": 2028,
            "cgpa": 8.4,
            "backlogs": 1,
        }
    )

    combined = merge_student_details(extracted, student)
    assert isinstance(combined, CombinedResumeSchema)
    dumped = combined.model_dump(mode="json")
    assert list(dumped.keys()) == [
        "profile",
        "education",
        "technical_skills",
        "projects",
        "experience",
        "certifications",
        "student_details",
    ]
    assert dumped["profile"]["full_name"] == "Resume Name"
    assert dumped["education"]["degree"]["cgpa"] == 7.5
    assert dumped["student_details"]["name"] == "Manual Name"
    assert dumped["student_details"]["cgpa"] == 8.4


def test_unified_single_service_routes_and_static_assets(isolated_env, monkeypatch):
    client = isolated_env["client"]

    # Landing page at /
    home_resp = client.get("/")
    assert home_resp.status_code == 200
    assert "Welcome to NIYUKTI" in home_resp.text
    assert "/portal-static/style.css" in home_resp.text
    assert 'href="/student"' in home_resp.text

    # Student registration at /student
    monkeypatch.setattr(settings, "RESUME_PARSER_URL", "https://niyukti.onrender.com/")
    student_resp = client.get("/student")
    assert student_resp.status_code == 200
    assert 'action="https://niyukti.onrender.com/student/register"' in student_resp.text
    assert 'method="post"' in student_resp.text
    for branch in ["CSE", "CSE-AIML", "CSE-DS", "IT", "ECE", "EE", "ME", "CE"]:
        assert f'value="{branch}"' in student_resp.text
    for yr in ["2027", "2028", "2029", "2030"]:
        assert f'value="{yr}"' in student_resp.text
    assert 'name="backlogs"' in student_resp.text

    # Missing RESUME_PARSER_URL shows error & disables submit button
    monkeypatch.setattr(settings, "RESUME_PARSER_URL", "")
    missing_resp = client.get("/student")
    assert missing_resp.status_code == 200
    assert "RESUME_PARSER_URL" in missing_resp.text
    assert "disabled" in missing_resp.text

    # Resume parser frontend at /resume-parser
    parser_resp = client.get("/resume-parser")
    assert parser_resp.status_code == 200
    assert "/parser-static/css/style.css" in parser_resp.text
    assert "/parser-static/js/app.js" in parser_resp.text

    # Non-colliding static asset mounts & health check
    assert client.get("/portal-static/style.css").status_code == 200
    assert client.get("/parser-static/css/style.css").status_code == 200
    assert client.get("/parser-static/js/app.js").status_code == 200
    assert client.get("/health").json() == {"status": "healthy"}


def test_portal_app_renders_configured_and_unconfigured_states(monkeypatch):
    client = TestClient(portal_app.app)

    monkeypatch.setenv("RESUME_PARSER_URL", "http://localhost:8000/")
    resp_ok = client.get("/student")
    assert resp_ok.status_code == 200
    assert 'action="http://localhost:8000/student/register"' in resp_ok.text
    assert 'method="post"' in resp_ok.text
    for branch in ["CSE", "CSE-AIML", "CSE-DS", "IT", "ECE", "EE", "ME", "CE"]:
        assert f'value="{branch}"' in resp_ok.text
    for yr in ["2027", "2028", "2029", "2030"]:
        assert f'value="{yr}"' in resp_ok.text
    assert 'name="backlogs"' in resp_ok.text

    monkeypatch.setenv("RESUME_PARSER_URL", "")
    resp_missing = client.get("/student")
    assert resp_missing.status_code == 200
    assert "RESUME_PARSER_URL" in resp_missing.text
    assert "disabled" in resp_missing.text
