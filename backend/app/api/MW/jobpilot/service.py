import logging
import re
from pathlib import PurePosixPath
from urllib.parse import quote

import httpx
from fastapi import HTTPException, UploadFile
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings

logger = logging.getLogger(__name__)

BUCKET = "jobpilot-resumes"
MAX_BYTES = 10 * 1024 * 1024
SIGNED_URL_SECONDS = 900


def _headers() -> dict:
    settings = get_settings()
    key = settings.SUPABASE_SERVICE_ROLE_KEY

    if not settings.SUPABASE_URL or not key:
        raise HTTPException(
            status_code=503,
            detail="JobPilot resume storage is not configured."
        )

    headers = {"apikey": key}

    if not key.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {key}"

    return headers


def _safe_filename(filename: str) -> str:
    name = PurePosixPath(filename).name

    name = re.sub(
        r"[^A-Za-z0-9._-]+",
        "_",
        name
    ).strip("._")

    return (name or "resume.pdf")[:180]


def _storage_object_url(path: str) -> str:
    settings = get_settings()

    encoded_path = quote(path, safe="/")

    return (
        f"{settings.SUPABASE_URL}"
        f"/storage/v1/object/{BUCKET}/{encoded_path}"
    )


def _upload_object(path: str, data: bytes) -> None:
    try:
        response = httpx.post(
            _storage_object_url(path),
            headers={
                **_headers(),
                "Content-Type": "application/pdf",
                "x-upsert": "true",
            },
            content=data,
            timeout=300,
        )

        if response.is_error:
            logger.error(
                "JobPilot Storage upload rejected: status=%s body=%s",
                response.status_code,
                response.text[:1000],
            )

        response.raise_for_status()

    except httpx.HTTPError as exc:
        logger.exception("JobPilot Storage upload failed")

        raise HTTPException(
            status_code=502,
            detail="Could not upload the PDF to secure storage.",
        ) from exc


def _delete_object(path: str) -> None:

    settings = get_settings()

    try:
        response = httpx.request(
            "DELETE",
            f"{settings.SUPABASE_URL}/storage/v1/object/{BUCKET}",
            headers={
                **_headers(),
                "Content-Type": "application/json",
            },
            json={"prefixes": [path]},
            timeout=30,
        )

        response.raise_for_status()

    except httpx.HTTPError as exc:

        logger.exception(
            "JobPilot Storage deletion failed for %s",
            path
        )

        raise HTTPException(
            status_code=502,
            detail="Storage cleanup failed."
        ) from exc


def _signed_url(path: str) -> str | None:

    settings = get_settings()

    try:
        response = httpx.post(
            (
                f"{settings.SUPABASE_URL}"
                f"/storage/v1/object/sign/{BUCKET}/"
                f"{quote(path, safe='/')}"
            ),
            headers={
                **_headers(),
                "Content-Type": "application/json",
            },
            json={"expiresIn": SIGNED_URL_SECONDS},
            timeout=20,
        )

        response.raise_for_status()

        signed = response.json().get("signedURL")

        if not signed:
            return None

        if signed.startswith("http"):
            return signed

        return f"{settings.SUPABASE_URL}/storage/v1{signed}"

    except (httpx.HTTPError, ValueError):

        logger.exception(
            "Could not sign JobPilot object URL"
        )

        return None


async def _read_pdf(file: UploadFile):

    filename = _safe_filename(
        file.filename or "resume.pdf"
    )

    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=415,
            detail="Only PDF resumes are supported."
        )

    data = await file.read(MAX_BYTES + 1)

    if not data:
        raise HTTPException(
            status_code=400,
            detail="The selected PDF is empty."
        )

    if len(data) > MAX_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Resume size must be 10 MB or smaller."
        )

    if not data.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=415,
            detail="The uploaded file is not a valid PDF."
        )

    return data, filename


# ---------------------------------------------------------
# ORIGINAL RESUME
# ---------------------------------------------------------

def get_original_resume(
    db: Session,
    user_id: str
):

    try:

        row = db.execute(
            text("""
                SELECT
                    id,
                    original_filename,
                    mime_type,
                    size_bytes,
                    storage_path,
                    created_at,
                    updated_at
                FROM jobpilot.resumes
                WHERE user_id = :user_id
                LIMIT 1
            """),
            {"user_id": user_id}
        ).mappings().first()

    except SQLAlchemyError as exc:

        db.rollback()

        logger.exception(
            "Reading JobPilot resume metadata failed"
        )

        raise HTTPException(
            status_code=503,
            detail="Could not load resume metadata."
        ) from exc

    if not row:
        return None

    result = dict(row)

    result["signed_url"] = _signed_url(
        result["storage_path"]
    )

    return result


async def put_original_resume(
    db: Session,
    user_id: str,
    file: UploadFile
):

    data, filename = await _read_pdf(file)

    storage_path = (
        f"Resume/{user_id}/original.pdf"
    )

    previous = None

    try:

        previous = db.execute(
            text("""
                SELECT id
                FROM jobpilot.resumes
                WHERE user_id = :user_id
            """),
            {"user_id": user_id}
        ).first()

        # Upload to private Supabase Storage.
        _upload_object(storage_path, data)

        # Insert or replace metadata.
        row = db.execute(
            text("""
                INSERT INTO jobpilot.resumes (
                    user_id,
                    original_filename,
                    mime_type,
                    size_bytes,
                    storage_path,
                    updated_at
                )
                VALUES (
                    :user_id,
                    :filename,
                    'application/pdf',
                    :size,
                    :path,
                    now()
                )

                ON CONFLICT (user_id)
                DO UPDATE SET
                    original_filename = EXCLUDED.original_filename,
                    mime_type = EXCLUDED.mime_type,
                    size_bytes = EXCLUDED.size_bytes,
                    storage_path = EXCLUDED.storage_path,
                    updated_at = now()

                RETURNING
                    id,
                    original_filename,
                    mime_type,
                    size_bytes,
                    storage_path,
                    created_at,
                    updated_at
            """),
            {
                "user_id": user_id,
                "filename": filename,
                "size": len(data),
                "path": storage_path,
            }
        ).mappings().one()

        db.commit()

    except HTTPException:

        db.rollback()
        raise

    except SQLAlchemyError as exc:

        db.rollback()

        if not previous:
            try:
                _delete_object(storage_path)
            except HTTPException:
                logger.exception(
                    "Compensating storage cleanup failed"
                )

        logger.exception(
            "Saving JobPilot resume metadata failed"
        )

        raise HTTPException(
            status_code=503,
            detail="Could not save resume metadata."
        ) from exc

    result = dict(row)

    result["signed_url"] = _signed_url(
        storage_path
    )

    return result


def delete_original_resume(
    db: Session,
    user_id: str
):

    try:

        row = db.execute(
            text("""
                SELECT storage_path
                FROM jobpilot.resumes
                WHERE user_id = :user_id
                FOR UPDATE
            """),
            {"user_id": user_id}
        ).mappings().first()

        if not row:
            return {"deleted": False}

        db.execute(
            text("""
                DELETE FROM jobpilot.resumes
                WHERE user_id = :user_id
            """),
            {"user_id": user_id}
        )

        db.commit()

    except SQLAlchemyError as exc:

        db.rollback()

        logger.exception(
            "Deleting JobPilot resume metadata failed"
        )

        raise HTTPException(
            status_code=503,
            detail="Could not remove resume metadata."
        ) from exc

    _delete_object(row["storage_path"])

    return {"deleted": True}


# ---------------------------------------------------------
# TAILORED RESUMES
# ---------------------------------------------------------

def _company_slug(company_name: str) -> str:

    slug = re.sub(
        r"[^a-z0-9]+",
        "-",
        company_name.strip().lower()
    ).strip("-")

    if not slug:
        raise HTTPException(
            status_code=400,
            detail="A valid company name is required."
        )

    return slug[:80]


async def put_tailored_resume(
    db: Session,
    user_id: str,
    file: UploadFile,
    company_name: str,
    job_id: str,
):

    company = company_name.strip()
    job = job_id.strip()

    if (
        not company
        or not job
        or len(company) > 120
        or len(job) > 120
    ):
        raise HTTPException(
            status_code=400,
            detail="Company name and job ID are required."
        )

    if not re.fullmatch(r"[A-Za-z0-9_-]+", job):
        raise HTTPException(
            status_code=400,
            detail="Invalid job ID."
        )

    data, filename = await _read_pdf(file)

    original = db.execute(
        text("""
            SELECT id
            FROM jobpilot.resumes
            WHERE user_id = :user_id
        """),
        {"user_id": user_id}
    ).mappings().first()

    if not original:
        raise HTTPException(
            status_code=409,
            detail="Upload your original resume first."
        )

    storage_path = (
        f"Resume/{user_id}/Companies/"
        f"{_company_slug(company)}/{job}/resume.pdf"
    )

    _upload_object(storage_path, data)

    try:

        row = db.execute(
            text("""
                INSERT INTO jobpilot.tailored_resumes (
                    user_id,
                    original_resume_id,
                    company_name,
                    job_id,
                    storage_path,
                    original_filename,
                    size_bytes
                )
                VALUES (
                    :user_id,
                    :original_id,
                    :company,
                    :job_id,
                    :path,
                    :filename,
                    :size
                )

                ON CONFLICT (storage_path)
                DO UPDATE SET
                    original_resume_id = EXCLUDED.original_resume_id,
                    company_name = EXCLUDED.company_name,
                    original_filename = EXCLUDED.original_filename,
                    size_bytes = EXCLUDED.size_bytes

                RETURNING
                    id,
                    company_name,
                    job_id,
                    storage_path,
                    original_filename,
                    size_bytes,
                    created_at
            """),
            {
                "user_id": user_id,
                "original_id": original["id"],
                "company": company,
                "job_id": job,
                "path": storage_path,
                "filename": filename,
                "size": len(data),
            }
        ).mappings().one()

        db.commit()

    except SQLAlchemyError as exc:

        db.rollback()

        logger.exception(
            "Saving tailored resume metadata failed"
        )

        raise HTTPException(
            status_code=503,
            detail="Could not save tailored resume metadata."
        ) from exc

    result = dict(row)

    result["signed_url"] = _signed_url(
        storage_path
    )

    return result


def list_tailored_resumes(
    db: Session,
    user_id: str
):

    try:

        rows = db.execute(
            text("""
                SELECT
                    id,
                    company_name,
                    job_id,
                    storage_path,
                    original_filename,
                    size_bytes,
                    created_at
                FROM jobpilot.tailored_resumes
                WHERE user_id = :user_id
                ORDER BY created_at DESC
            """),
            {"user_id": user_id}
        ).mappings().all()

    except SQLAlchemyError as exc:

        db.rollback()

        raise HTTPException(
            status_code=503,
            detail="Could not load tailored resumes."
        ) from exc

    results = [dict(row) for row in rows]

    for item in results:
        item["signed_url"] = _signed_url(
            item["storage_path"]
        )

    return results
def delete_tailored_resume(
    db: Session,
    user_id: str,
    resume_id: str,
):
    try:
        row = db.execute(
            text("""
                SELECT storage_path
                FROM jobpilot.tailored_resumes
                WHERE id = :resume_id
                  AND user_id = :user_id
                FOR UPDATE
            """),
            {
                "resume_id": resume_id,
                "user_id": user_id,
            },
        ).mappings().first()

        if not row:
            raise HTTPException(
                status_code=404,
                detail="Tailored resume not found.",
            )

        # Remove the private Storage object first.
        _delete_object(row["storage_path"])

        db.execute(
            text("""
                DELETE FROM jobpilot.tailored_resumes
                WHERE id = :resume_id
                  AND user_id = :user_id
            """),
            {
                "resume_id": resume_id,
                "user_id": user_id,
            },
        )

        db.commit()

        return {"deleted": True}

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception(
            "Deleting tailored resume metadata failed"
        )

        raise HTTPException(
            status_code=503,
            detail="Could not delete tailored resume.",
        ) from exc