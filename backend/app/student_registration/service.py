"""Business logic for student registration, token generation, and expiry validation."""
from datetime import datetime, timedelta, timezone
import logging
import secrets
from typing import Any, Dict, Optional, Tuple

from pydantic import ValidationError

from app.core.config import settings
from app.student_registration.repository import (
    RegistrationRepositoryError,
    StudentRegistrationRepository,
)
from app.student_registration.schemas import StudentDetailsSchema

logger = logging.getLogger(__name__)


class RegistrationValidationError(Exception):
    """Raised when submitted registration fields fail validation."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


class RegistrationMissingError(Exception):
    """Raised when no registration context cookie is present."""


class RegistrationNotFoundError(Exception):
    """Raised when a registration ID does not exist in storage."""


class RegistrationExpiredError(Exception):
    """Raised when a registration session has expired."""


class RegistrationStorageError(Exception):
    """Raised when MongoDB cannot store or retrieve registration state."""


def _normalize_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_validation_errors(exc: ValidationError) -> list[str]:
    messages: list[str] = []
    for err in exc.errors():
        msg = err.get("msg", "Invalid value")
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, "):]
        loc = ".".join(str(p) for p in err.get("loc", ()))
        if loc and loc not in msg.lower():
            messages.append(f"{loc}: {msg}")
        else:
            messages.append(msg)
    return messages or ["Invalid registration details."]


class StudentRegistrationService:
    """Coordinates validation, token creation, and retrieval of student registrations."""

    def __init__(self, repository: Optional[StudentRegistrationRepository] = None):
        self.repository = repository or StudentRegistrationRepository()

    def register_student(
        self, raw_data: Dict[str, Any]
    ) -> Tuple[str, StudentDetailsSchema, datetime]:
        """Validate student details, create a secure registration ID, and persist temporarily."""
        try:
            validated = StudentDetailsSchema.model_validate(raw_data)
        except ValidationError as exc:
            raise RegistrationValidationError(_format_validation_errors(exc)) from exc

        registration_id = secrets.token_urlsafe(32)
        now_utc = datetime.now(timezone.utc)
        expires_at = now_utc + timedelta(minutes=settings.REGISTRATION_TTL_MINUTES)

        try:
            self.repository.create_registration(
                registration_id=registration_id,
                student_details=validated.model_dump(mode="json"),
                created_at=now_utc,
                expires_at=expires_at,
            )
        except RegistrationRepositoryError as exc:
            raise RegistrationStorageError(str(exc)) from exc

        logger.info(
            "[REGISTRATION_CREATED] enrollment=%s branch=%s graduation_year=%s",
            validated.enrollment,
            validated.branch,
            validated.graduation_year,
        )
        return registration_id, validated, expires_at

    def validate_registration_context(
        self, registration_id: Optional[str]
    ) -> StudentDetailsSchema:
        """Verify that a registration ID exists and has not expired, returning its details."""
        if not registration_id or not registration_id.strip():
            raise RegistrationMissingError(
                "Registration required. Please complete student registration before using the resume parser."
            )

        try:
            record = self.repository.get_by_registration_id(registration_id.strip())
        except RegistrationRepositoryError as exc:
            raise RegistrationStorageError(str(exc)) from exc

        if not record:
            raise RegistrationNotFoundError(
                "Invalid or unknown registration session. Please complete student registration again."
            )

        expires_at = record.get("expires_at")
        if not isinstance(expires_at, datetime):
            raise RegistrationExpiredError(
                "Registration session metadata is invalid or expired. Please register again."
            )

        if _normalize_utc(expires_at) <= datetime.now(timezone.utc):
            raise RegistrationExpiredError(
                "Your student registration session has expired. Please register again."
            )

        raw_details = record.get("student_details")
        if not isinstance(raw_details, dict):
            raise RegistrationStorageError("Stored student registration record is malformed.")

        try:
            return StudentDetailsSchema.model_validate(raw_details)
        except ValidationError as exc:
            raise RegistrationStorageError(
                f"Stored registration data failed validation: {exc}"
            ) from exc
