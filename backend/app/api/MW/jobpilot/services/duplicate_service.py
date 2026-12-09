from sqlalchemy import text
from sqlalchemy.orm import Session


def find_existing_job(
    db: Session,
    fingerprint: str,
    normalized_url: str | None = None,
    source: str | None = None,
    external_id: str | None = None,
):
    """
    Resolve duplicates in priority order:
    1. Exact source + external ID.
    2. Exact normalized source URL.
    3. Canonical content fingerprint.
    """

    row = db.execute(
        text("""
            SELECT id
            FROM jobpilot.jobs
            WHERE
                (
                    :source IS NOT NULL
                    AND :external_id IS NOT NULL
                    AND source = :source
                    AND external_id = :external_id
                )
                OR (
                    :normalized_url IS NOT NULL
                    AND normalized_url = :normalized_url
                )
                OR fingerprint = :fingerprint

            ORDER BY
                CASE
                    WHEN
                        :source IS NOT NULL
                        AND :external_id IS NOT NULL
                        AND source = :source
                        AND external_id = :external_id
                    THEN 1

                    WHEN
                        :normalized_url IS NOT NULL
                        AND normalized_url = :normalized_url
                    THEN 2

                    ELSE 3
                END,

                created_at DESC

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