"""Orchestration service integrating student registration details with resume persistence."""
import logging
from typing import Optional

from app.integrations.student_resume_merger import merge_student_details
from app.repositories.resume_repository import ResumeRepository, ResumeRepositoryError
from app.schemas.resume_schema import (
    CombinedResumeSchema,
    SaveResumeResponse,
    TargetResumeSchema,
)
from app.student_registration.repository import StudentRegistrationRepository
from app.student_registration.service import StudentRegistrationService

logger = logging.getLogger(__name__)


class IntegrationService:
    """Coordinates registration lookup, JSON merging, validation, and final MongoDB save."""

    def __init__(
        self,
        registration_service: Optional[StudentRegistrationService] = None,
        resume_repository: Optional[ResumeRepository] = None,
    ):
        self.registration_service = registration_service or StudentRegistrationService(
            repository=StudentRegistrationRepository()
        )
        self.resume_repository = resume_repository or ResumeRepository()

    def save_combined_resume(
        self,
        parse_id: str,
        resume_data: TargetResumeSchema,
        registration_id: str,
        filename: Optional[str] = None,
    ) -> SaveResumeResponse:
        """Retrieve student details, merge with parsed resume, validate, and save to MongoDB."""
        # 1. Validate registration context and retrieve authoritative student details
        student_details = self.registration_service.validate_registration_context(
            registration_id
        )

        # 2. Merge extracted resume JSON with manual student details
        combined_resume = merge_student_details(
            resume_data=resume_data,
            student_details=student_details,
        )

        # 3. Validate final combined JSON schema and preserve key ordering
        validated_combined = CombinedResumeSchema.model_validate(
            combined_resume.model_dump(mode="python")
        )
        combined_dict = validated_combined.model_dump(mode="json")

        # 4. Persist combined document via existing idempotent ResumeRepository
        try:
            save_res = self.resume_repository.save_parsed_resume(
                parse_id=parse_id,
                data=combined_dict,
                filename=filename,
            )
        except ResumeRepositoryError:
            raise
        except Exception as exc:
            logger.error("[INTEGRATION_SAVE_ERROR] Failed to persist combined resume: %s", str(exc))
            raise ResumeRepositoryError(f"Database persistence failed: {exc}") from exc

        response_data = validated_combined
        if save_res.get("already_saved"):
            existing_doc = self.resume_repository.get_resume_by_parse_id(save_res["parse_id"])
            if existing_doc and isinstance(existing_doc.get("data"), dict):
                try:
                    response_data = CombinedResumeSchema.model_validate(existing_doc["data"])
                except Exception:
                    response_data = validated_combined

        return SaveResumeResponse(
            success=True,
            saved=True,
            parse_id=save_res["parse_id"],
            document_id=save_res["document_id"],
            already_saved=save_res["already_saved"],
            message=(
                "Combined student and resume JSON already saved to MongoDB."
                if save_res["already_saved"]
                else "Combined student and resume JSON saved to MongoDB."
            ),
            data=response_data,
        )
