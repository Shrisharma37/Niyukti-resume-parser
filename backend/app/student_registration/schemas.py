"""Pydantic schemas and strict validation for student registration."""
from decimal import Decimal, InvalidOperation
import re
from typing import Any, List, Optional, Tuple
from pydantic import BaseModel, Field, field_validator


BRANCH_OPTIONS: List[Tuple[str, str]] = [
    ("CSE", "CSE \u2013 Computer Science Engineering"),
    ("CSE-AIML", "CSE-AIML \u2013 CSE Artificial Intelligence and ML"),
    ("CSE-DS", "CSE-DS \u2013 CSE Data Science"),
    ("IT", "IT \u2013 Information Technology"),
    ("ECE", "ECE \u2013 Electronics and Communication"),
    ("EE", "EE \u2013 Electrical Engineering"),
    ("ME", "ME \u2013 Mechanical Engineering"),
    ("CE", "CE \u2013 Civil Engineering"),
]

ALLOWED_BRANCHES = {code for code, _ in BRANCH_OPTIONS}
ALLOWED_GRADUATION_YEARS = (2027, 2028, 2029, 2030)


def _clean_required_text(value: Any, field_label: str) -> str:
    if value is None or not isinstance(value, str):
        raise ValueError(f"{field_label} is required.")
    cleaned = " ".join(value.strip().split())
    if not cleaned:
        raise ValueError(f"{field_label} cannot be empty.")
    return cleaned


def _parse_strict_int(value: Any, field_label: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field_label} must be an integer.")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if value.is_integer():
            return int(value)
        raise ValueError(f"{field_label} must be a whole integer.")
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(f"{field_label} is required.")
        if not re.fullmatch(r"-?\d+", cleaned):
            raise ValueError(f"{field_label} must be a valid integer.")
        return int(cleaned)
    raise ValueError(f"{field_label} must be an integer.")


class StudentDetailsSchema(BaseModel):
    """Validated manual registration details stored under `student_details`."""

    name: str = Field(..., min_length=1, max_length=150)
    enrollment: str = Field(..., min_length=1, max_length=64)
    branch: str
    college: str = Field(..., min_length=1, max_length=200)
    course: str = Field(..., min_length=1, max_length=100)
    graduation_year: int
    cgpa: float
    backlogs: int

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, v: Any) -> str:
        return _clean_required_text(v, "Full Name")

    @field_validator("enrollment", mode="before")
    @classmethod
    def validate_enrollment(cls, v: Any) -> str:
        return _clean_required_text(v, "Enrollment Number")

    @field_validator("branch", mode="before")
    @classmethod
    def validate_branch(cls, v: Any) -> str:
        cleaned = _clean_required_text(v, "Branch")
        if cleaned not in ALLOWED_BRANCHES:
            raise ValueError(
                f"Invalid branch '{cleaned}'. Allowed values: {', '.join(code for code, _ in BRANCH_OPTIONS)}."
            )
        return cleaned

    @field_validator("college", mode="before")
    @classmethod
    def validate_college(cls, v: Any) -> str:
        return _clean_required_text(v, "College")

    @field_validator("course", mode="before")
    @classmethod
    def validate_course(cls, v: Any) -> str:
        return _clean_required_text(v, "Course")

    @field_validator("graduation_year", mode="before")
    @classmethod
    def validate_graduation_year(cls, v: Any) -> int:
        year = _parse_strict_int(v, "Graduation Year")
        if year not in ALLOWED_GRADUATION_YEARS:
            allowed_str = ", ".join(str(y) for y in ALLOWED_GRADUATION_YEARS)
            raise ValueError(f"Graduation Year must be one of: {allowed_str}.")
        return year

    @field_validator("cgpa", mode="before")
    @classmethod
    def validate_cgpa(cls, v: Any) -> float:
        if v is None or isinstance(v, bool):
            raise ValueError("CGPA is required.")
        raw = str(v).strip()
        if not raw:
            raise ValueError("CGPA is required.")
        try:
            dec = Decimal(raw)
        except InvalidOperation as exc:
            raise ValueError("CGPA must be a valid number.") from exc
        if not dec.is_finite():
            raise ValueError("CGPA must be a finite number.")
        if dec < Decimal("0") or dec > Decimal("10"):
            raise ValueError("CGPA must be between 0 and 10.")
        normalized = dec.normalize()
        exp = normalized.as_tuple().exponent
        if isinstance(exp, int) and exp < -2:
            raise ValueError("CGPA can have at most two decimal places.")
        return float(round(dec, 2))

    @field_validator("backlogs", mode="before")
    @classmethod
    def validate_backlogs(cls, v: Any) -> int:
        count = _parse_strict_int(v, "Number of Backlogs")
        if count < 0:
            raise ValueError("Number of Backlogs must be a non-negative integer.")
        return count


class RegistrationContextResponse(BaseModel):
    """Response returned when validating the student registration cookie."""

    valid: bool
    message: str
    student_details: Optional[StudentDetailsSchema] = None
    portal_url: Optional[str] = None
