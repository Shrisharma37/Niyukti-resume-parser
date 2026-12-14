"""Resume parsing orchestrator service merging deterministic Python extraction and AI extraction."""
import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from app.schemas.resume_schema import (
    ResumeCanonicalSchema,
    ResumeMetadataSchema,
    TargetResumeSchema,
    ParseOnlyResponse,
    SaveResumeResponse,
)
from app.services.text_extractor import TextExtractor
from app.services.section_detector import SectionDetector
from app.services.deterministic_parser import DeterministicParser
from app.services.ai_extractor import AIExtractor
from app.services.resume_mapper import map_canonical_to_target
from app.repositories.resume_repository import ResumeRepository, ResumeRepositoryError
from app.core.config import settings

logger = logging.getLogger(__name__)


class ResumeService:
    def __init__(self, repository: Optional[ResumeRepository] = None):
        self.repository = repository or ResumeRepository()

    def parse_resume_canonical(self, filename: str, file_bytes: bytes) -> ResumeCanonicalSchema:
        """Execute the protected extraction pipeline and return the internal canonical schema.

        1. Text Extraction & File Integrity Checks
        2. Section Detection & Partitioning
        3. Deterministic Parsing (Profile, Education, Skills, Certs, Achievements)
        4. AI Extraction (Projects & Experience only)
        5. Schema Validation (Pydantic v2)
        """
        # 1. Text Extraction & File Integrity Checks
        extraction_res = TextExtractor.extract_text(
            filename, file_bytes, max_size_mb=settings.MAX_UPLOAD_SIZE_MB
        )
        full_text = extraction_res["text"]
        is_scanned = extraction_res["is_scanned"]
        file_hash = extraction_res["file_hash"]
        file_size = extraction_res["file_size"]
        page_count = extraction_res.get("page_count", 1)

        logger.info(
            f"[EXTRACTION] File='{filename}', Size={file_size} bytes, "
            f"Pages={page_count}, Scanned={is_scanned}, TextLength={len(full_text)} chars"
        )

        # 2. Section Detection & Partitioning
        sections = SectionDetector.partition_resume(full_text)
        detected_sections = [sec for sec, content in sections.items() if content.strip()]
        logger.info(
            f"[SECTION_DETECTION] Identified {len(detected_sections)} non-empty sections: {detected_sections}"
        )

        header_text = sections.get("header_profile", "")
        summary_text = sections.get("summary", "")
        education_text = sections.get("education", "")
        skills_text = sections.get("technical_skills", "")
        projects_text = sections.get("projects", "")
        experience_text = sections.get("experience", "")
        certifications_text = sections.get("certifications", "")
        achievements_text = sections.get("achievements", "")

        # 3. DETERMINISTIC EXTRACTION ONLY (AI MUST NOT BE USED HERE)
        profile_data = DeterministicParser.parse_profile(header_text, summary_text, full_text)
        education_data = DeterministicParser.parse_education(education_text, full_text=full_text)
        skills_data = DeterministicParser.parse_technical_skills(skills_text)
        certifications_data = DeterministicParser.parse_certifications(
            certifications_text, fallback_text=achievements_text
        )
        achievements_data = DeterministicParser.parse_achievements(
            achievements_text, fallback_text=certifications_text
        )

        populated_profile_fields = sum(1 for _, v in profile_data.model_dump().items() if v is not None)
        logger.info(
            f"[DETERMINISTIC_PARSED] Profile: {populated_profile_fields}/8 fields populated | "
            f"Education: {len(education_data)} entries | "
            f"Skills: {len(skills_data.technologies)} items | "
            f"Certifications: {len(certifications_data)} entries | "
            f"Achievements: {len(achievements_data)} entries"
        )

        # 4. AI EXTRACTION (PROJECTS AND EXPERIENCE ONLY)
        projects_data = []
        experience_data = []
        ai_called = False

        has_ai_content = bool(projects_text.strip() or experience_text.strip())
        logger.info(
            f"[AI_BOUNDARY] ProjectsTextLength={len(projects_text)} chars, "
            f"ExperienceTextLength={len(experience_text)} chars. SendToAI={has_ai_content}"
        )

        if has_ai_content:
            projects_data, experience_data, ai_called = AIExtractor.extract_projects_and_experience(
                projects_text=projects_text,
                experience_text=experience_text,
            )
            logger.info(
                f"[AI_EXTRACTION_COMPLETE] Status=Success, ai_called={ai_called}, "
                f"ParsedProjects={len(projects_data)}, ParsedExperience={len(experience_data)}"
            )

        # 5. Metadata Creation & Canonical Validation
        now_iso = datetime.now(timezone.utc).isoformat()
        metadata = ResumeMetadataSchema(
            parser_version="1.0",
            status="completed",
            created_at=now_iso,
            parsed_at=now_iso,
            file_name=filename,
            file_hash=file_hash,
            file_size_bytes=file_size,
            ai_called_for_projects_or_experience=ai_called,
            is_scanned_pdf=is_scanned,
        )

        canonical_resume = ResumeCanonicalSchema(
            profile=profile_data,
            education=education_data,
            technical_skills=skills_data,
            projects=projects_data,
            experience=experience_data,
            certifications=certifications_data,
            achievements=achievements_data,
            metadata=metadata,
        )
        logger.info("[SCHEMA_VALIDATION] Pydantic canonical schema validated successfully.")
        return canonical_resume

    def parse_resume(self, filename: str, file_bytes: bytes) -> ParseOnlyResponse:
        """Parse an uploaded resume and map to the fixed TargetResumeSchema without DB persistence."""
        canonical_resume = self.parse_resume_canonical(filename=filename, file_bytes=file_bytes)
        target_data = map_canonical_to_target(canonical_resume)
        parse_id = str(uuid.uuid4())
        return ParseOnlyResponse(
            success=True,
            parse_id=parse_id,
            status="completed",
            filename=filename,
            data=target_data,
        )

    def save_parsed_resume(
        self,
        parse_id: str,
        data: TargetResumeSchema,
        filename: Optional[str] = None,
    ) -> SaveResumeResponse:
        """Validate and persist already-parsed resume JSON to MongoDB without re-running the parser."""
        validated_data = TargetResumeSchema.model_validate(data)
        try:
            save_res = self.repository.save_parsed_resume(
                parse_id=parse_id,
                data=validated_data.model_dump(mode="json"),
                filename=filename,
            )
        except ResumeRepositoryError:
            raise
        except Exception as e:
            logger.error(f"[MONGODB_PERSISTENCE_ERROR] Failed to save resume: {str(e)}")
            raise ResumeRepositoryError(f"Database persistence failed: {str(e)}")

        return SaveResumeResponse(
            success=True,
            saved=True,
            parse_id=save_res["parse_id"],
            document_id=save_res["document_id"],
            already_saved=save_res["already_saved"],
            message=(
                "Parsed resume JSON already saved to MongoDB."
                if save_res["already_saved"]
                else "Parsed resume JSON saved to MongoDB."
            ),
        )
