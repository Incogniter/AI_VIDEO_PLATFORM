import logging
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


def _user_id(user: dict) -> str:
    try:
        return str(UUID(str(user["id"])))
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid user session is required.",
        ) from exc


def _handle_database_error(
    db: Session,
    message: str,
    exc: Exception,
):
    db.rollback()
    logger.exception(message)

    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=message,
    ) from exc


def _ensure_participant(
    db: Session,
    conversation_id: UUID,
    user_id: str,
) -> None:
    participant = db.execute(
        text("""
            SELECT 1
            FROM public.conversation_participants
            WHERE conversation_id = :conversation_id
              AND user_id = :user_id
        """),
        {
            "conversation_id": str(conversation_id),
            "user_id": user_id,
        },
    ).first()

    if not participant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )


# =====================================================
# CREATE OR GET DIRECT CONVERSATION
# =====================================================

def create_or_get_conversation(
    db: Session,
    user: dict,
    recipient_id: UUID,
) -> dict:

    current_user_id = _user_id(user)
    recipient = str(recipient_id)

    if current_user_id == recipient:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot start a conversation with yourself.",
        )

    try:
        profiles = db.execute(
            text("""
                SELECT id
                FROM public.profiles
                WHERE id IN (:current_user_id, :recipient_id)
            """),
            {
                "current_user_id": current_user_id,
                "recipient_id": recipient,
            },
        ).all()

        if len(profiles) != 2:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User profile not found.",
            )

        direct_key = ":".join(
            sorted([
                current_user_id,
                recipient,
            ])
        )

        conversation = db.execute(
            text("""
                INSERT INTO public.conversations (direct_key)
                VALUES (:direct_key)

                ON CONFLICT (direct_key)
                DO UPDATE SET direct_key = EXCLUDED.direct_key

                RETURNING id
            """),
            {
                "direct_key": direct_key,
            },
        ).mappings().one()

        conversation_id = conversation["id"]

        db.execute(
            text("""
                INSERT INTO public.conversation_participants (
                    conversation_id,
                    user_id
                )
                VALUES
                    (:conversation_id, :current_user_id),
                    (:conversation_id, :recipient_id)

                ON CONFLICT DO NOTHING
            """),
            {
                "conversation_id": str(conversation_id),
                "current_user_id": current_user_id,
                "recipient_id": recipient,
            },
        )

        db.commit()

        return {
            "conversation_id": str(conversation_id),
            "created": True,
        }

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        _handle_database_error(
            db,
            "Could not create the conversation.",
            exc,
        )


# =====================================================
# CONVERSATION LIST
# =====================================================

def get_conversations(
    db: Session,
    user: dict,
    limit: int = 30,
    offset: int = 0,
) -> dict:

    current_user_id = _user_id(user)

    try:
        rows = db.execute(
            text("""
                SELECT
                    c.id AS conversation_id,
                    c.created_at,
                    c.last_message_at,

                    other.user_id AS other_user_id,
                    p.display_name AS other_display_name,
                    p.avatar_url AS other_avatar_url,

                    latest.content AS last_message,
                    latest.sender_id AS last_message_sender_id,
                    latest.created_at AS last_message_created_at,

                    COALESCE(unread.unread_count, 0) AS unread_count

                FROM public.conversation_participants mine

                JOIN public.conversations c
                    ON c.id = mine.conversation_id

                JOIN public.conversation_participants other
                    ON other.conversation_id = c.id
                   AND other.user_id <> :user_id

                JOIN public.profiles p
                    ON p.id = other.user_id

                LEFT JOIN LATERAL (
                    SELECT
                        m.content,
                        m.sender_id,
                        m.created_at

                    FROM public.messages m

                    WHERE m.conversation_id = c.id

                    ORDER BY m.created_at DESC

                    LIMIT 1
                ) latest ON TRUE

                LEFT JOIN LATERAL (
                    SELECT COUNT(*) AS unread_count

                    FROM public.messages m

                    WHERE m.conversation_id = c.id
                      AND m.sender_id <> :user_id
                      AND (
                          mine.last_read_at IS NULL
                          OR m.created_at > mine.last_read_at
                      )
                ) unread ON TRUE

                WHERE mine.user_id = :user_id

                ORDER BY
                    c.last_message_at DESC NULLS LAST,
                    c.created_at DESC

                LIMIT :limit
                OFFSET :offset
            """),
            {
                "user_id": current_user_id,
                "limit": limit,
                "offset": offset,
            },
        ).mappings().all()

        total = db.execute(
            text("""
                SELECT COUNT(*)

                FROM public.conversation_participants

                WHERE user_id = :user_id
            """),
            {
                "user_id": current_user_id,
            },
        ).scalar_one()

        unread_total = db.execute(
            text("""
                SELECT COUNT(*)

                FROM public.messages m

                JOIN public.conversation_participants cp
                    ON cp.conversation_id = m.conversation_id

                WHERE cp.user_id = :user_id
                  AND m.sender_id <> :user_id
                  AND (
                      cp.last_read_at IS NULL
                      OR m.created_at > cp.last_read_at
                  )
            """),
            {
                "user_id": current_user_id,
            },
        ).scalar_one()

        return {
            "items": [
                {
                    "conversation_id": str(row["conversation_id"]),

                    "other_user": {
                        "user_id": str(row["other_user_id"]),
                        "display_name": (
                            row["other_display_name"] or "Creator"
                        ),
                        "avatar_url": row["other_avatar_url"],
                    },

                    "last_message": row["last_message"],

                    "last_message_sender_id": (
                        str(row["last_message_sender_id"])
                        if row["last_message_sender_id"]
                        else None
                    ),

                    "last_message_at": row["last_message_created_at"],

                    "unread_count": int(row["unread_count"]),

                    "created_at": row["created_at"],
                }
                for row in rows
            ],

            "total": total,
            "unread_total": int(unread_total),
            "limit": limit,
            "offset": offset,
        }

    except SQLAlchemyError as exc:
        _handle_database_error(
            db,
            "Could not retrieve conversations.",
            exc,
        )


# =====================================================
# MESSAGE HISTORY
# =====================================================

def get_messages(
    db: Session,
    user: dict,
    conversation_id: UUID,
    limit: int = 40,
    before: UUID | None = None,
) -> dict:

    current_user_id = _user_id(user)

    try:
        _ensure_participant(
            db,
            conversation_id,
            current_user_id,
        )

        if before:
            cursor = db.execute(
                text("""
                    SELECT created_at

                    FROM public.messages

                    WHERE id = :message_id
                      AND conversation_id = :conversation_id
                """),
                {
                    "message_id": str(before),
                    "conversation_id": str(conversation_id),
                },
            ).scalar_one_or_none()

            if cursor is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Message cursor not found.",
                )

            rows = db.execute(
                text("""
                    SELECT
                        m.id,
                        m.sender_id,
                        p.display_name AS sender_display_name,
                        p.avatar_url AS sender_avatar_url,
                        m.content,
                        m.created_at,
                        m.edited_at,

                        CASE
                            WHEN m.sender_id = :user_id
                            THEN COALESCE(
                                other.last_read_at >= m.created_at,
                                FALSE
                            )
                            ELSE FALSE
                        END AS is_read

                    FROM public.messages m

                    JOIN public.profiles p
                        ON p.id = m.sender_id

                    LEFT JOIN public.conversation_participants other
                        ON other.conversation_id = m.conversation_id
                       AND other.user_id <> :user_id

                    WHERE m.conversation_id = :conversation_id
                      AND m.created_at < :cursor

                    ORDER BY m.created_at DESC

                    LIMIT :limit
                """),
                {
                    "conversation_id": str(conversation_id),
                    "cursor": cursor,
                    "limit": limit,
                    "user_id": current_user_id,
                },
            ).mappings().all()

        else:
            rows = db.execute(
                text("""
                    SELECT
                        m.id,
                        m.sender_id,
                        p.display_name AS sender_display_name,
                        p.avatar_url AS sender_avatar_url,
                        m.content,
                        m.created_at,
                        m.edited_at,

                        CASE
                            WHEN m.sender_id = :user_id
                            THEN COALESCE(
                                other.last_read_at >= m.created_at,
                                FALSE
                            )
                            ELSE FALSE
                        END AS is_read

                    FROM public.messages m

                    JOIN public.profiles p
                        ON p.id = m.sender_id

                    LEFT JOIN public.conversation_participants other
                        ON other.conversation_id = m.conversation_id
                       AND other.user_id <> :user_id

                    WHERE m.conversation_id = :conversation_id

                    ORDER BY m.created_at DESC

                    LIMIT :limit
                """),
                {
                    "conversation_id": str(conversation_id),
                    "limit": limit,
                    "user_id": current_user_id,
                },
            ).mappings().all()

        items = [
            {
                "message_id": str(row["id"]),
                "sender_id": str(row["sender_id"]),
                "sender_display_name": (
                    row["sender_display_name"] or "Creator"
                ),
                "sender_avatar_url": row["sender_avatar_url"],
                "content": row["content"],
                "created_at": row["created_at"],
                "edited_at": row["edited_at"],
                "is_read": bool(row["is_read"]),
            }
            for row in reversed(rows)
        ]

        return {
            "items": items,
            "has_more": len(rows) == limit,
            "conversation_id": str(conversation_id),
        }

    except HTTPException:
        raise

    except SQLAlchemyError as exc:
        _handle_database_error(
            db,
            "Could not retrieve messages.",
            exc,
        )


# =====================================================
# SEND MESSAGE
# =====================================================

def send_message(
    db: Session,
    user: dict,
    conversation_id: UUID,
    content: str,
) -> dict:

    current_user_id = _user_id(user)

    content = content.strip()

    if not content:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Message cannot be empty.",
        )

    if len(content) > 5000:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Message cannot exceed 5000 characters.",
        )

    try:
        _ensure_participant(
            db,
            conversation_id,
            current_user_id,
        )

        recipient_id = db.execute(
            text("""
                SELECT user_id

                FROM public.conversation_participants

                WHERE conversation_id = :conversation_id
                  AND user_id <> :user_id

                LIMIT 1
            """),
            {
                "conversation_id": str(conversation_id),
                "user_id": current_user_id,
            },
        ).scalar_one_or_none()

        if not recipient_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation recipient not found.",
            )

        sender_profile = db.execute(
            text("""
                SELECT
                    display_name,
                    avatar_url

                FROM public.profiles

                WHERE id = :user_id
            """),
            {
                "user_id": current_user_id,
            },
        ).mappings().one_or_none()

        row = db.execute(
            text("""
                INSERT INTO public.messages (
                    conversation_id,
                    sender_id,
                    content
                )

                VALUES (
                    :conversation_id,
                    :sender_id,
                    :content
                )

                RETURNING id, created_at
            """),
            {
                "conversation_id": str(conversation_id),
                "sender_id": current_user_id,
                "content": content,
            },
        ).mappings().one()

        db.execute(
            text("""
                UPDATE public.conversations

                SET
                    last_message_at = :created_at,
                    updated_at = NOW()

                WHERE id = :conversation_id
            """),
            {
                "created_at": row["created_at"],
                "conversation_id": str(conversation_id),
            },
        )

        db.commit()

        return {
            "message_id": str(row["id"]),
            "conversation_id": str(conversation_id),
            "sender_id": current_user_id,
            "recipient_id": str(recipient_id),

            "sender_display_name": (
                sender_profile["display_name"] or "Creator"
                if sender_profile
                else "Creator"
            ),

            "sender_avatar_url": (
                sender_profile["avatar_url"]
                if sender_profile
                else None
            ),

            "content": content,
            "created_at": row["created_at"],
            "edited_at": None,
            "is_read": False,
        }

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        _handle_database_error(
            db,
            "Could not send message.",
            exc,
        )


# =====================================================
# MARK CONVERSATION AS READ
# =====================================================

def mark_conversation_read(
    db: Session,
    user: dict,
    conversation_id: UUID,
) -> dict:

    current_user_id = _user_id(user)

    try:
        _ensure_participant(
            db,
            conversation_id,
            current_user_id,
        )

        recipient_id = db.execute(
            text("""
                SELECT user_id

                FROM public.conversation_participants

                WHERE conversation_id = :conversation_id
                  AND user_id <> :user_id

                LIMIT 1
            """),
            {
                "conversation_id": str(conversation_id),
                "user_id": current_user_id,
            },
        ).scalar_one_or_none()

        db.execute(
            text("""
                UPDATE public.conversation_participants

                SET last_read_at = NOW()

                WHERE conversation_id = :conversation_id
                  AND user_id = :user_id
            """),
            {
                "conversation_id": str(conversation_id),
                "user_id": current_user_id,
            },
        )

        db.commit()

        return {
            "conversation_id": str(conversation_id),
            "reader_id": current_user_id,
            "recipient_id": (
                str(recipient_id) if recipient_id else None
            ),
            "status": "read",
        }

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        _handle_database_error(
            db,
            "Could not mark conversation as read.",
            exc,
        )