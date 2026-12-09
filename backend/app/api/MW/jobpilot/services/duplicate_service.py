from sqlalchemy import text
from sqlalchemy.orm import Session


def find_existing_job(
    db: Session,
    fingerprint: str,
    normalized_url: str | None = None,
    source: str | None = None,
    external_id: str | None = None,
):

    row = db.execute(
        text("""
            SELECT id
            FROM jobpilot.jobs
            WHERE
                fingerprint = :fingerprint

                OR (
                    :normalized_url IS NOT NULL
                    AND normalized_url = :normalized_url
                )

                OR (
                    :source IS NOT NULL
                    AND :external_id IS NOT NULL
                    AND source = :source
                    AND external_id = :external_id
                )

            LIMIT 1
        """),
        {
            "fingerprint": fingerprint,
            "normalized_url": normalized_url,
            "source": source,
            "external_id": external_id,
        },
    ).mappings().first()

    return str(row["id"]) if row else None