BEGIN;

-- =========================================================
-- 1. VIDEO PROGRESS
-- =========================================================

CREATE TABLE IF NOT EXISTS public.video_progress (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    user_id UUID NOT NULL
        REFERENCES auth.users(id) ON DELETE CASCADE,

    video_id UUID NOT NULL
        REFERENCES public.videos(id) ON DELETE CASCADE,

    position_seconds NUMERIC(12, 3) NOT NULL DEFAULT 0
        CHECK (position_seconds >= 0),

    duration_seconds NUMERIC(12, 3)
        CHECK (duration_seconds IS NULL OR duration_seconds >= 0),

    completed BOOLEAN NOT NULL DEFAULT FALSE,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT video_progress_user_video_unique
        UNIQUE (user_id, video_id)
);

CREATE INDEX IF NOT EXISTS idx_video_progress_user_updated
ON public.video_progress(user_id, updated_at DESC);


-- =========================================================
-- 2. SUBSCRIPTIONS
-- =========================================================

CREATE TABLE IF NOT EXISTS public.subscriptions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    subscriber_id UUID NOT NULL
        REFERENCES auth.users(id) ON DELETE CASCADE,

    creator_id UUID NOT NULL
        REFERENCES auth.users(id) ON DELETE CASCADE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT subscriptions_unique
        UNIQUE (subscriber_id, creator_id),

    CONSTRAINT subscriptions_no_self
        CHECK (subscriber_id <> creator_id)
);

CREATE INDEX IF NOT EXISTS idx_subscriptions_creator
ON public.subscriptions(creator_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_subscriptions_subscriber
ON public.subscriptions(subscriber_id, created_at DESC);


-- =========================================================
-- 3. VIDEO REACTIONS
-- =========================================================

CREATE TABLE IF NOT EXISTS public.video_reactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    user_id UUID NOT NULL
        REFERENCES auth.users(id) ON DELETE CASCADE,

    video_id UUID NOT NULL
        REFERENCES public.videos(id) ON DELETE CASCADE,

    reaction TEXT NOT NULL
        CHECK (reaction IN ('like', 'dislike')),

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT video_reactions_unique
        UNIQUE (user_id, video_id)
);

CREATE INDEX IF NOT EXISTS idx_video_reactions_video
ON public.video_reactions(video_id, reaction);


-- =========================================================
-- 4. VIDEO COMMENTS AND REPLIES
-- =========================================================

CREATE TABLE IF NOT EXISTS public.video_comments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    video_id UUID NOT NULL
        REFERENCES public.videos(id) ON DELETE CASCADE,

    user_id UUID NOT NULL
        REFERENCES auth.users(id) ON DELETE CASCADE,

    parent_id UUID NULL,

    content TEXT NOT NULL
        CHECK (
            char_length(trim(content)) BETWEEN 1 AND 5000
        ),

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT video_comments_parent_fk
        FOREIGN KEY (parent_id)
        REFERENCES public.video_comments(id)
        ON DELETE CASCADE,

    CONSTRAINT video_comments_no_self_parent
        CHECK (parent_id IS NULL OR parent_id <> id),

    CONSTRAINT video_comments_id_video_unique
        UNIQUE (id, video_id)
);

CREATE INDEX IF NOT EXISTS idx_video_comments_video
ON public.video_comments(video_id, created_at DESC)
WHERE parent_id IS NULL;

CREATE INDEX IF NOT EXISTS idx_video_comments_parent
ON public.video_comments(parent_id, created_at ASC);

CREATE INDEX IF NOT EXISTS idx_video_comments_user
ON public.video_comments(user_id, created_at DESC);


-- Ensure a reply belongs to the same video as its parent.
CREATE OR REPLACE FUNCTION private.validate_comment_parent()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
    parent_video_id UUID;
BEGIN
    IF NEW.parent_id IS NULL THEN
        RETURN NEW;
    END IF;

    SELECT c.video_id
    INTO parent_video_id
    FROM public.video_comments AS c
    WHERE c.id = NEW.parent_id;

    IF parent_video_id IS NULL THEN
        RAISE EXCEPTION 'Parent comment not found';
    END IF;

    IF parent_video_id <> NEW.video_id THEN
        RAISE EXCEPTION 'Reply must belong to the same video';
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_validate_comment_parent
ON public.video_comments;

CREATE TRIGGER trg_validate_comment_parent
BEFORE INSERT OR UPDATE OF parent_id, video_id
ON public.video_comments
FOR EACH ROW
EXECUTE FUNCTION private.validate_comment_parent();


-- =========================================================
-- 5. COMMENT REACTIONS
-- =========================================================

CREATE TABLE IF NOT EXISTS public.comment_reactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    user_id UUID NOT NULL
        REFERENCES auth.users(id) ON DELETE CASCADE,

    comment_id UUID NOT NULL
        REFERENCES public.video_comments(id) ON DELETE CASCADE,

    reaction TEXT NOT NULL DEFAULT 'like'
        CHECK (reaction IN ('like', 'dislike')),

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT comment_reactions_unique
        UNIQUE (user_id, comment_id)
);

CREATE INDEX IF NOT EXISTS idx_comment_reactions_comment
ON public.comment_reactions(comment_id, reaction);


-- =========================================================
-- 6. NOTIFICATIONS
-- =========================================================

CREATE TABLE IF NOT EXISTS public.notifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    recipient_id UUID NOT NULL
        REFERENCES auth.users(id) ON DELETE CASCADE,

    actor_id UUID NULL
        REFERENCES auth.users(id) ON DELETE SET NULL,

    video_id UUID NULL
        REFERENCES public.videos(id) ON DELETE CASCADE,

    comment_id UUID NULL
        REFERENCES public.video_comments(id) ON DELETE CASCADE,

    notification_type TEXT NOT NULL
        CHECK (
            notification_type IN (
                'new_subscriber',
                'new_comment',
                'new_reply',
                'new_like'
            )
        ),

    message TEXT NOT NULL,

    is_read BOOLEAN NOT NULL DEFAULT FALSE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    read_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_notifications_recipient
ON public.notifications(recipient_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_notifications_unread
ON public.notifications(recipient_id, created_at DESC)
WHERE is_read = FALSE;


-- =========================================================
-- 7. ROW LEVEL SECURITY
-- =========================================================

ALTER TABLE public.video_progress ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.subscriptions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.video_reactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.video_comments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.comment_reactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.notifications ENABLE ROW LEVEL SECURITY;


-- VIDEO PROGRESS

CREATE POLICY "Users manage own video progress"
ON public.video_progress
FOR ALL
TO authenticated
USING ((SELECT auth.uid()) = user_id)
WITH CHECK ((SELECT auth.uid()) = user_id);


-- SUBSCRIPTIONS

CREATE POLICY "Subscriptions are publicly readable"
ON public.subscriptions
FOR SELECT
TO anon, authenticated
USING (TRUE);

CREATE POLICY "Users subscribe as themselves"
ON public.subscriptions
FOR INSERT
TO authenticated
WITH CHECK (
    (SELECT auth.uid()) = subscriber_id
    AND subscriber_id <> creator_id
);

CREATE POLICY "Users unsubscribe as themselves"
ON public.subscriptions
FOR DELETE
TO authenticated
USING ((SELECT auth.uid()) = subscriber_id);


-- VIDEO REACTIONS

CREATE POLICY "Video reactions are publicly readable"
ON public.video_reactions
FOR SELECT
TO anon, authenticated
USING (TRUE);

CREATE POLICY "Users create their own reactions"
ON public.video_reactions
FOR INSERT
TO authenticated
WITH CHECK ((SELECT auth.uid()) = user_id);

CREATE POLICY "Users update their own reactions"
ON public.video_reactions
FOR UPDATE
TO authenticated
USING ((SELECT auth.uid()) = user_id)
WITH CHECK ((SELECT auth.uid()) = user_id);

CREATE POLICY "Users delete their own reactions"
ON public.video_reactions
FOR DELETE
TO authenticated
USING ((SELECT auth.uid()) = user_id);


-- VIDEO COMMENTS

CREATE POLICY "Comments are readable for public videos"
ON public.video_comments
FOR SELECT
TO anon, authenticated
USING (
    EXISTS (
        SELECT 1
        FROM public.videos v
        WHERE v.id = video_comments.video_id
          AND v.status = 'ready'
          AND v.visibility = 'public'
    )
);

CREATE POLICY "Users create their own comments"
ON public.video_comments
FOR INSERT
TO authenticated
WITH CHECK ((SELECT auth.uid()) = user_id);

CREATE POLICY "Users update their own comments"
ON public.video_comments
FOR UPDATE
TO authenticated
USING ((SELECT auth.uid()) = user_id)
WITH CHECK ((SELECT auth.uid()) = user_id);

CREATE POLICY "Users delete their own comments"
ON public.video_comments
FOR DELETE
TO authenticated
USING ((SELECT auth.uid()) = user_id);


-- COMMENT REACTIONS

CREATE POLICY "Comment reactions are publicly readable"
ON public.comment_reactions
FOR SELECT
TO anon, authenticated
USING (TRUE);

CREATE POLICY "Users create their own comment reactions"
ON public.comment_reactions
FOR INSERT
TO authenticated
WITH CHECK ((SELECT auth.uid()) = user_id);

CREATE POLICY "Users update their own comment reactions"
ON public.comment_reactions
FOR UPDATE
TO authenticated
USING ((SELECT auth.uid()) = user_id)
WITH CHECK ((SELECT auth.uid()) = user_id);

CREATE POLICY "Users delete their own comment reactions"
ON public.comment_reactions
FOR DELETE
TO authenticated
USING ((SELECT auth.uid()) = user_id);


-- NOTIFICATIONS

CREATE POLICY "Users read their own notifications"
ON public.notifications
FOR SELECT
TO authenticated
USING ((SELECT auth.uid()) = recipient_id);

CREATE POLICY "Users update their own notifications"
ON public.notifications
FOR UPDATE
TO authenticated
USING ((SELECT auth.uid()) = recipient_id)
WITH CHECK ((SELECT auth.uid()) = recipient_id);


-- =========================================================
-- 8. DATA API GRANTS
-- =========================================================

GRANT SELECT ON public.subscriptions TO anon, authenticated;
GRANT SELECT ON public.video_reactions TO anon, authenticated;
GRANT SELECT ON public.video_comments TO anon, authenticated;
GRANT SELECT ON public.comment_reactions TO anon, authenticated;

GRANT SELECT, INSERT, UPDATE, DELETE
ON public.video_progress,
   public.subscriptions,
   public.video_reactions,
   public.video_comments,
   public.comment_reactions,
   public.notifications
TO authenticated;

COMMIT;