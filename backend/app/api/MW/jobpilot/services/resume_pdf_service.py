import io
import logging
from html import escape
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)

logger = logging.getLogger(__name__)

PAGE_MARGIN = 16 * mm

INK = colors.HexColor("#172033")
MUTED = colors.HexColor("#526078")
ACCENT = colors.HexColor("#173B72")
RULE = colors.HexColor("#D9E0EA")


# =========================================================
# VALUE HELPERS
# =========================================================

def _value(value: Any) -> str:
    if value is None:
        return ""

    if isinstance(value, (dict, list, tuple)):
        return ", ".join(
            str(item)
            for item in value
            if item is not None
        )

    return str(value).strip()


def _safe(value: Any) -> str:
    """
    Escape content before inserting it into ReportLab
    Paragraph markup.
    """
    return escape(_value(value)).replace("\n", "<br/>")


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []

    return [
        item.strip()
        for item in value
        if isinstance(item, str) and item.strip()
    ]


def _normalize_key(value: Any) -> str:
    """
    Normalize employer, role and project names for matching.
    """
    return " ".join(
        _value(value).casefold().split()
    )


def _date_range(item: dict) -> str:
    start = _value(item.get("start_date"))
    end = _value(item.get("end_date"))

    if start and not end:
        end = "Present"

    return " – ".join(
        part
        for part in (start, end)
        if part
    )


# =========================================================
# TAILORED CONTENT MAPPING
# =========================================================

def _get_tailored_experience(
    tailored_content: dict,
) -> dict[tuple[str, str], list[str]]:
    """
    Map AI-generated experience bullets to the original
    employer and role.

    The first valid entry wins if Gemini returns duplicates.
    """
    result: dict[tuple[str, str], list[str]] = {}

    entries = tailored_content.get("experience", [])

    if not isinstance(entries, list):
        return result

    for entry in entries:

        if not isinstance(entry, dict):
            continue

        company = _normalize_key(
            entry.get("company")
        )

        role = _normalize_key(
            entry.get("role")
        )

        bullets = _string_list(
            entry.get("bullets")
        )

        if not company or not role or not bullets:
            continue

        key = (company, role)

        if key not in result:
            result[key] = bullets

    return result


def _get_tailored_projects(
    tailored_content: dict,
) -> dict[str, list[str]]:
    """
    Map AI-generated project bullets to the original
    project name.

    The first valid entry wins if Gemini returns duplicates.
    """
    result: dict[str, list[str]] = {}

    entries = tailored_content.get("projects", [])

    if not isinstance(entries, list):
        return result

    for entry in entries:

        if not isinstance(entry, dict):
            continue

        name = _normalize_key(
            entry.get("name")
        )

        bullets = _string_list(
            entry.get("bullets")
        )

        if not name or not bullets:
            continue

        if name not in result:
            result[name] = bullets

    return result


# =========================================================
# PDF STYLES
# =========================================================

def _styles() -> dict:
    base = getSampleStyleSheet()

    return {
        "name": ParagraphStyle(
            "ResumeName",
            parent=base["Title"],
            fontName="Helvetica-Bold",
            fontSize=21,
            leading=25,
            textColor=INK,
            spaceAfter=3,
        ),

        "headline": ParagraphStyle(
            "ResumeHeadline",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=10,
            leading=14,
            textColor=ACCENT,
            spaceAfter=5,
        ),

        "contact": ParagraphStyle(
            "ResumeContact",
            parent=base["Normal"],
            fontSize=8.2,
            leading=11,
            textColor=MUTED,
        ),

        "section": ParagraphStyle(
            "ResumeSection",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=13,
            textColor=ACCENT,
            spaceBefore=10,
            spaceAfter=4,
            keepWithNext=True,
        ),

        "body": ParagraphStyle(
            "ResumeBody",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=8.8,
            leading=12,
            textColor=INK,
            spaceAfter=3,
        ),

        "role": ParagraphStyle(
            "ResumeRole",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=9,
            leading=12,
            textColor=INK,
            spaceAfter=1,
        ),

        "meta": ParagraphStyle(
            "ResumeMeta",
            parent=base["Normal"],
            fontName="Helvetica-Oblique",
            fontSize=8,
            leading=10,
            textColor=MUTED,
            spaceAfter=3,
        ),

        "bullet": ParagraphStyle(
            "ResumeBullet",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=8.4,
            leading=11,
            leftIndent=10,
            firstLineIndent=-7,
            textColor=INK,
            spaceAfter=2,
        ),

        "small": ParagraphStyle(
            "ResumeSmall",
            parent=base["Normal"],
            fontSize=8,
            leading=10,
            textColor=MUTED,
        ),
    }


# =========================================================
# PDF ELEMENT HELPERS
# =========================================================

def _section(title: str, styles: dict) -> list:
    return [
        Paragraph(
            escape(title.upper()),
            styles["section"],
        ),
        HRFlowable(
            width="100%",
            thickness=0.6,
            color=RULE,
            spaceAfter=5,
        ),
    ]


def _bullet(
    value: str,
    styles: dict,
) -> Paragraph:
    return Paragraph(
        f"&#8226;&nbsp; {_safe(value)}",
        styles["bullet"],
    )


def _footer(canvas, document) -> None:
    canvas.saveState()

    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.5)

    canvas.line(
        PAGE_MARGIN,
        12 * mm,
        A4[0] - PAGE_MARGIN,
        12 * mm,
    )

    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(MUTED)

    canvas.drawString(
        PAGE_MARGIN,
        8 * mm,
        "Prepared with JobPilot | Review before applying",
    )

    canvas.drawRightString(
        A4[0] - PAGE_MARGIN,
        8 * mm,
        f"Page {document.page}",
    )

    canvas.restoreState()


# =========================================================
# RESUME PDF GENERATION
# =========================================================

def generate_resume_pdf(
    career_profile: dict,
    tailored_content: dict,
    job: dict | None = None,
) -> bytes:
    """
    Generate an ATS-friendly A4 resume PDF.

    Career Profile remains the source of truth for:

    - Candidate identity
    - Employment history
    - Employer names
    - Job titles
    - Employment dates
    - Employment locations
    - Project names
    - Education
    - Certifications
    - Technologies
    - Skills

    AI-generated content is used for:

    - Professional summary
    - Reordering existing skills
    - Rewriting existing experience bullets
    - Rewriting existing project bullets

    AI-generated content is matched against original
    employers, roles and projects before rendering.

    Original career details are never replaced by AI output.
    """

    # --------------------------------------------------
    # Validate input
    # --------------------------------------------------

    if (
        not isinstance(career_profile, dict)
        or not career_profile
    ):
        raise ValueError(
            "A non-empty Career Profile is required."
        )

    if hasattr(tailored_content, "model_dump"):
        tailored_content = tailored_content.model_dump()

    if not isinstance(tailored_content, dict):
        raise ValueError(
            "Tailored resume content must be an object."
        )

    styles = _styles()
    story = []

    # --------------------------------------------------
    # Candidate information
    # --------------------------------------------------

    full_name = (
        _value(career_profile.get("full_name"))
        or "Candidate"
    )

    headline = (
        _value(career_profile.get("professional_title"))
        or _value(career_profile.get("current_role"))
    )

    contact_parts = [
        _value(career_profile.get("location"))
    ]

    links = career_profile.get("links")

    if isinstance(links, dict):
        contact_parts.extend(
            f"{key}: {_value(value)}"
            for key, value in links.items()
            if _value(value)
        )

    contact_line = " | ".join(
        part
        for part in contact_parts
        if part
    )

    story.append(
        Paragraph(
            _safe(full_name),
            styles["name"],
        )
    )

    if headline:
        story.append(
            Paragraph(
                _safe(headline),
                styles["headline"],
            )
        )

    if contact_line:
        story.append(
            Paragraph(
                _safe(contact_line),
                styles["contact"],
            )
        )

    story.extend([
        Spacer(1, 5),
        HRFlowable(
            width="100%",
            thickness=1.1,
            color=ACCENT,
            spaceAfter=3,
        ),
    ])

    # --------------------------------------------------
    # Professional summary
    # --------------------------------------------------

    summary = (
        _value(
            tailored_content.get("professional_summary")
        )
        or _value(
            career_profile.get("professional_summary")
        )
    )

    if summary:

        story.extend(
            _section(
                "Professional Summary",
                styles,
            )
        )

        story.append(
            Paragraph(
                _safe(summary),
                styles["body"],
            )
        )

    # --------------------------------------------------
    # Technical skills
    # --------------------------------------------------

    profile_skills = (
        _string_list(
            career_profile.get("skills")
        )
        +
        _string_list(
            career_profile.get("tools_and_technologies")
        )
    )

    allowed_skills = {
        item.casefold(): item
        for item in profile_skills
    }

    ai_skills = _string_list(
        tailored_content.get("technical_skills")
    )

    selected_skills = []
    seen_skills = set()

    # AI ordering is preferred, but only existing skills
    # from the Career Profile are accepted.

    for item in ai_skills + profile_skills:

        canonical = allowed_skills.get(
            item.casefold()
        )

        if not canonical:
            continue

        normalized = canonical.casefold()

        if normalized in seen_skills:
            continue

        selected_skills.append(canonical)
        seen_skills.add(normalized)

    if selected_skills:

        story.extend(
            _section(
                "Technical Skills",
                styles,
            )
        )

        story.append(
            Paragraph(
                _safe(" | ".join(selected_skills)),
                styles["body"],
            )
        )

    # --------------------------------------------------
    # Professional experience
    # --------------------------------------------------

    experiences = career_profile.get("experience")

    if isinstance(experiences, list) and experiences:

        story.extend(
            _section(
                "Professional Experience",
                styles,
            )
        )

        tailored_experience = _get_tailored_experience(
            tailored_content
        )

        for item in experiences:

            if not isinstance(item, dict):
                continue

            # Original Career Profile values are authoritative.

            company = _value(
                item.get("company")
            )

            role = _value(
                item.get("role")
            )

            heading = " — ".join(
                part
                for part in (role, company)
                if part
            )

            if not heading:
                continue

            meta = " | ".join(
                part
                for part in (
                    _date_range(item),
                    _value(item.get("location")),
                    _value(item.get("employment_type")),
                )
                if part
            )

            block = [
                Paragraph(
                    _safe(heading),
                    styles["role"],
                )
            ]

            if meta:
                block.append(
                    Paragraph(
                        _safe(meta),
                        styles["meta"],
                    )
                )

            # Original responsibilities are the fallback.

            original_bullets = _string_list(
                item.get("responsibilities")
            )

            if (
                not original_bullets
                and _value(item.get("description"))
            ):
                original_bullets = [
                    _value(item.get("description"))
                ]

            # Match AI content using exact normalized
            # company and role names.

            experience_key = (
                _normalize_key(company),
                _normalize_key(role),
            )

            bullets = tailored_experience.get(
                experience_key,
                original_bullets,
            )

            for bullet in bullets:
                block.append(
                    _bullet(
                        bullet,
                        styles,
                    )
                )

            # Technologies always come from Career Profile.

            technologies = _string_list(
                item.get("technologies")
            )

            if technologies:
                block.append(
                    Paragraph(
                        (
                            "<b>Technologies:</b> "
                            + _safe(", ".join(technologies))
                        ),
                        styles["small"],
                    )
                )

            block.append(
                Spacer(1, 4)
            )

            story.append(
                KeepTogether(block)
            )

    # --------------------------------------------------
    # Projects
    # --------------------------------------------------

    projects = career_profile.get("projects")

    if isinstance(projects, list) and projects:

        story.extend(
            _section(
                "Projects",
                styles,
            )
        )

        tailored_projects = _get_tailored_projects(
            tailored_content
        )

        for item in projects:

            if not isinstance(item, dict):
                continue

            # Original project name is authoritative.

            name = _value(
                item.get("name")
            )

            if not name:
                continue

            block = [
                Paragraph(
                    _safe(name),
                    styles["role"],
                )
            ]

            # Original project content is the fallback.

            original_bullets = []

            description = _value(
                item.get("description")
            )

            if description:
                original_bullets.append(
                    description
                )

            original_bullets.extend(
                _string_list(
                    item.get("achievements")
                )
            )

            # Match using the exact normalized project name.

            project_key = _normalize_key(name)

            project_bullets = tailored_projects.get(
                project_key,
                original_bullets,
            )

            for bullet in project_bullets:
                block.append(
                    _bullet(
                        bullet,
                        styles,
                    )
                )

            # Technologies always come from Career Profile.

            technologies = _string_list(
                item.get("technologies")
            )

            if technologies:
                block.append(
                    Paragraph(
                        (
                            "<b>Technologies:</b> "
                            + _safe(", ".join(technologies))
                        ),
                        styles["small"],
                    )
                )

            project_url = _value(
                item.get("project_url")
            )

            if project_url:
                block.append(
                    Paragraph(
                        _safe(project_url),
                        styles["small"],
                    )
                )

            block.append(
                Spacer(1, 3)
            )

            story.append(
                KeepTogether(block)
            )

    # --------------------------------------------------
    # Education
    # --------------------------------------------------

    education = career_profile.get("education")

    if isinstance(education, list) and education:

        story.extend(
            _section(
                "Education",
                styles,
            )
        )

        for item in education:

            if not isinstance(item, dict):
                continue

            degree = " ".join(
                part
                for part in (
                    _value(item.get("degree")),
                    _value(item.get("specialization")),
                )
                if part
            )

            institution = _value(
                item.get("institution")
            )

            heading = " — ".join(
                part
                for part in (degree, institution)
                if part
            )

            if heading:
                story.append(
                    Paragraph(
                        _safe(heading),
                        styles["role"],
                    )
                )

            years = " – ".join(
                value
                for value in (
                    _value(item.get("start_year")),
                    _value(item.get("end_year")),
                )
                if value
            )

            grade = _value(
                item.get("grade")
            )

            details = " | ".join(
                part
                for part in (years, grade)
                if part
            )

            if details:
                story.append(
                    Paragraph(
                        _safe(details),
                        styles["meta"],
                    )
                )

    # --------------------------------------------------
    # Certifications
    # --------------------------------------------------

    # Certifications are never taken from Gemini.

    certifications = _string_list(
        career_profile.get("certifications")
    )

    if certifications:

        story.extend(
            _section(
                "Certifications",
                styles,
            )
        )

        for certification in certifications:
            story.append(
                _bullet(
                    certification,
                    styles,
                )
            )

    # --------------------------------------------------
    # Validate content
    # --------------------------------------------------

    if len(story) <= 5:
        raise ValueError(
            "Career Profile does not contain enough "
            "resume content."
        )

    # --------------------------------------------------
    # Generate PDF
    # --------------------------------------------------

    buffer = io.BytesIO()

    job_data = (
        job
        if isinstance(job, dict)
        else {}
    )

    job_title = _value(
        job_data.get("job_title")
    )

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=PAGE_MARGIN,
        leftMargin=PAGE_MARGIN,
        topMargin=14 * mm,
        bottomMargin=18 * mm,
        title=f"{full_name} - Tailored Resume",
        author=full_name,
        subject=(
            f"Resume tailored for {job_title}"
            if job_title
            else "Tailored resume"
        ),
    )

    document.build(
        story,
        onFirstPage=_footer,
        onLaterPages=_footer,
    )

    pdf_bytes = buffer.getvalue()
    buffer.close()

    if not pdf_bytes.startswith(b"%PDF-"):
        logger.error(
            "ReportLab returned invalid PDF bytes."
        )

        raise RuntimeError(
            "PDF generation failed."
        )

    return pdf_bytes