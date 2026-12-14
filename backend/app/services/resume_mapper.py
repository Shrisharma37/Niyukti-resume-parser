"""Adapter mapping internal ResumeCanonicalSchema to the fixed TargetResumeSchema."""
import re
from typing import Iterable, List, Optional, Sequence, Set
from app.schemas.resume_schema import (
    EducationItemSchema,
    ResumeCanonicalSchema,
    TargetContactSchema,
    TargetDegreeSchema,
    TargetEducationSchema,
    TargetLinksSchema,
    TargetProfileSchema,
    TargetResumeSchema,
    TargetSchoolingSchema,
    TargetSkillsContainerSchema,
)
from app.services.deterministic_parser import DeterministicParser

# Precompute canonical display casing for known skills used in certification matching
_KNOWN_SKILL_DISPLAY = {
    "java": "Java",
    "javascript": "JavaScript",
    "typescript": "TypeScript",
    "python": "Python",
    "c++": "C++",
    "c#": "C#",
    "c": "C",
    "go": "Go",
    "golang": "Golang",
    "rust": "Rust",
    "kotlin": "Kotlin",
    "swift": "Swift",
    "php": "PHP",
    "ruby": "Ruby",
    "sql": "SQL",
    "html": "HTML",
    "html5": "HTML5",
    "css": "CSS",
    "css3": "CSS3",
    "react": "React",
    "react.js": "React.js",
    "reactjs": "ReactJS",
    "angular": "Angular",
    "vue": "Vue",
    "next.js": "Next.js",
    "node.js": "Node.js",
    "express": "Express",
    "django": "Django",
    "fastapi": "FastAPI",
    "flask": "Flask",
    "spring": "Spring",
    "spring boot": "Spring Boot",
    "mongodb": "MongoDB",
    "mysql": "MySQL",
    "postgresql": "PostgreSQL",
    "redis": "Redis",
    "docker": "Docker",
    "kubernetes": "Kubernetes",
    "aws": "AWS",
    "amazon web services": "Amazon Web Services",
    "azure": "Azure",
    "gcp": "GCP",
    "google cloud": "Google Cloud",
    "git": "Git",
    "github": "GitHub",
    "linux": "Linux",
    "maven": "Maven",
    "gradle": "Gradle",
    "kafka": "Kafka",
    "terraform": "Terraform",
    "postman": "Postman",
}

_ALL_KNOWN_SKILLS = sorted(
    DeterministicParser.LANGUAGES
    | DeterministicParser.FRAMEWORKS
    | DeterministicParser.DATABASES
    | DeterministicParser.TOOLS,
    key=len,
    reverse=True,
)


def _parse_int_year(val: Optional[str]) -> Optional[int]:
    """Convert a 4-digit year string to int when unambiguous."""
    if not val:
        return None
    cleaned = str(val).strip()
    if re.fullmatch(r"(?:19|20)\d{2}", cleaned):
        return int(cleaned)
    return None


def _parse_percentage_float(val: Optional[str]) -> Optional[float]:
    """Convert percentage strings like '88.2%' to float 88.2 when unambiguous."""
    if not val:
        return None
    cleaned = str(val).strip()
    # Do not convert CGPA-style values (e.g. '9.2/10') into percentage
    if "/" in cleaned or "cgpa" in cleaned.lower() or "gpa" in cleaned.lower():
        return None
    m = re.fullmatch(r"([0-9]{1,3}(?:\.[0-9]{1,2})?)\s*%?", cleaned)
    if not m:
        return None
    num = float(m.group(1))
    if 0.0 <= num <= 100.0:
        return round(num, 2)
    return None


def _is_school_entry(edu: EducationItemSchema) -> bool:
    deg_lower = (edu.degree or "").lower()
    return any(
        k in deg_lower
        for k in [
            "class x",
            "class 10",
            "10th",
            "secondary",
            "ssc",
            "matriculation",
            "high school",
            "class xii",
            "class 12",
            "12th",
            "higher secondary",
            "senior secondary",
            "hsc",
            "intermediate",
        ]
    )


def _extract_skills_from_cert_name(cert_name: Optional[str]) -> List[str]:
    """Deterministically extract only known technical skills literally present in cert name."""
    if not cert_name:
        return []
    found: List[str] = []
    seen: Set[str] = set()
    # Mask matched spans so 'java' does not match inside 'javascript'
    masked = cert_name
    for skill in _ALL_KNOWN_SKILLS:
        # Word-boundary safe match (handles C++, C#, .NET)
        escaped = re.escape(skill)
        pattern = rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])"
        if re.search(pattern, masked, re.IGNORECASE):
            display = _KNOWN_SKILL_DISPLAY.get(skill.lower(), skill.title())
            if display.lower() not in seen:
                seen.add(display.lower())
                found.append(display)
            masked = re.sub(pattern, " ", masked, flags=re.IGNORECASE)
    return found


def aggregate_skills(skill_lists: Iterable[Optional[Sequence[Optional[str]]]]) -> List[str]:
    """Consolidate skills from multiple entries into one deduplicated list.

    Preserves first-occurrence order and original display spelling while
    deduplicating case-insensitively in O(S) average time and O(U) space.
    """
    result: List[str] = []
    seen: Set[str] = set()

    for skills in skill_lists:
        if not skills:
            continue
        for raw_skill in skills:
            if not isinstance(raw_skill, str):
                continue
            skill = raw_skill.strip()
            if not skill:
                continue
            normalized = skill.casefold()
            if normalized not in seen:
                seen.add(normalized)
                result.append(skill)

    return result


def map_canonical_to_target(canonical: ResumeCanonicalSchema) -> TargetResumeSchema:
    """Transform internal ResumeCanonicalSchema into the fixed TargetResumeSchema."""
    # 1. Profile
    profile = TargetProfileSchema(
        full_name=canonical.profile.full_name,
        contact=TargetContactSchema(
            email=canonical.profile.email,
            phone=canonical.profile.phone,
            location=canonical.profile.location,
        ),
        links=TargetLinksSchema(
            github=canonical.profile.github_url,
            linkedin=canonical.profile.linkedin_url,
            portfolio=canonical.profile.portfolio_url,
        ),
    )

    # 2. Education (primary higher-education degree + schooling percentages)
    higher_ed = [e for e in canonical.education if not _is_school_entry(e)]
    primary_edu = higher_ed[0] if higher_ed else None

    degree_obj = TargetDegreeSchema()
    if primary_edu:
        degree_obj = TargetDegreeSchema(
            institution=primary_edu.institution,
            Course=primary_edu.degree,
            specialization=primary_edu.specialization,
            start_year=_parse_int_year(primary_edu.start_year),
            end_year=_parse_int_year(primary_edu.end_year),
            cgpa=primary_edu.cgpa,
            backlogs=primary_edu.backlogs,
        )

    c10_str: Optional[str] = None
    c12_str: Optional[str] = None
    for edu in canonical.education:
        deg_lower = (edu.degree or "").lower()
        if not c10_str and edu.class_10_percentage:
            c10_str = edu.class_10_percentage
        if not c12_str and edu.class_12_percentage:
            c12_str = edu.class_12_percentage
        if not c10_str and any(k in deg_lower for k in ["class x /", "class x ", "class 10", "10th", "ssc", "matriculation"]):
            c10_str = edu.percentage
        if not c12_str and any(k in deg_lower for k in ["class xii", "class 12", "12th", "higher secondary", "senior secondary", "hsc", "intermediate"]):
            c12_str = edu.percentage

    schooling_obj = TargetSchoolingSchema(
        class_10_percentage=_parse_percentage_float(c10_str),
        class_12_percentage=_parse_percentage_float(c12_str),
    )

    education = TargetEducationSchema(degree=degree_obj, schooling=schooling_obj)

    # 3. Technical skills (kept separate from projects/experience/certifications)
    technical_skills = TargetSkillsContainerSchema(
        skills=list(canonical.technical_skills.technologies or [])
    )

    # 4. Projects (aggregated into one consolidated skills array)
    projects = TargetSkillsContainerSchema(
        skills=aggregate_skills(p.technologies for p in (canonical.projects or []))
    )

    # 5. Experience (aggregated into one consolidated skills array, kept separate from projects/certs)
    experience = TargetSkillsContainerSchema(
        skills=aggregate_skills(e.technologies for e in (canonical.experience or []))
    )

    # 6. Certifications (aggregated into one consolidated skills array)
    certifications = TargetSkillsContainerSchema(
        skills=aggregate_skills(
            _extract_skills_from_cert_name(c.name) for c in (canonical.certifications or [])
        )
    )

    return TargetResumeSchema(
        profile=profile,
        education=education,
        technical_skills=technical_skills,
        projects=projects,
        experience=experience,
        certifications=certifications,
    )
