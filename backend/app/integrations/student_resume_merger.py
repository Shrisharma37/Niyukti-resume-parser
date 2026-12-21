"""Dedicated JSON merger combining extracted resume JSON with manual student details."""
from typing import Any, Dict, Union

from app.schemas.resume_schema import CombinedResumeSchema, TargetResumeSchema
from app.student_registration.schemas import StudentDetailsSchema


def merge_student_details(
    resume_data: Union[TargetResumeSchema, Dict[str, Any]],
    student_details: Union[StudentDetailsSchema, Dict[str, Any]],
) -> CombinedResumeSchema:
    """Append manual `student_details` at the end of extracted resume JSON without overwriting.

    All extracted resume fields (`profile`, `education`, `technical_skills`, `projects`,
    `experience`, `certifications`) are preserved intact, and `student_details` is
    validated and placed as the final root field.
    """
    validated_resume = (
        resume_data
        if isinstance(resume_data, TargetResumeSchema)
        else TargetResumeSchema.model_validate(resume_data)
    )
    validated_student = (
        student_details
        if isinstance(student_details, StudentDetailsSchema)
        else StudentDetailsSchema.model_validate(student_details)
    )

    resume_payload = validated_resume.model_dump(mode="python")
    student_payload = validated_student.model_dump(mode="python")

    return CombinedResumeSchema(
        **resume_payload,
        student_details=StudentDetailsSchema(**student_payload),
    )
