import { useState } from "react";

import { MessageCircle, ThumbsDown, ThumbsUp, Trash2 } from "lucide-react";

import type { User } from "@supabase/supabase-js";

import { useAuthDialog } from "../../auth/AuthDialogProvider";

import {
  useCommentReplies,
  useCommentReactions,
  useDeleteComment,
  useRemoveCommentReaction,
  useSetCommentReaction,
} from "../../hooks/useWatch";

import type { WatchComment as ApiComment } from "../../api/watch";

import UserAvatar from "../UserAvatar/UserAvatar";

import "./CommentItem.css";

type Props = {
  comment: ApiComment;
  videoId: string;
  user: User | null;
  onReply: (commentId: string, author: string) => void;
  isReply?: boolean;
};

function formatCommentDate(value: string) {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "";
  }

  return date.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export default function CommentItem({
  comment,
  videoId,
  user,
  onReply,
  isReply = false,
}: Props) {
  const { requestAuth } = useAuthDialog();

  const [showReplies, setShowReplies] = useState(false);

  const {
    data: repliesData,
    refetch: loadReplies,
    isFetching: repliesLoading,
    isError: repliesError,
  } = useCommentReplies(comment.id);

  const { data: reactions, isLoading: reactionsLoading } = useCommentReactions(
    comment.id,
  );

  const setReaction = useSetCommentReaction(comment.id);
  const removeReaction = useRemoveCommentReaction(comment.id);

  const deleteComment = useDeleteComment(videoId);

  const author = comment.display_name || "Creator";

  const myReaction = reactions?.my_reaction ?? null;

  const isOwnComment = user?.id === comment.user_id;

  const likes = reactions?.likes ?? 0;
  const dislikes = reactions?.dislikes ?? 0;

  const replies = repliesData?.items ?? [];

  async function toggleReaction(reaction: "like" | "dislike") {
    if (!user) {
      requestAuth();
      return;
    }

    if (setReaction.isPending || removeReaction.isPending) {
      return;
    }

    try {
      if (myReaction === reaction) {
        await removeReaction.mutateAsync();
      } else {
        await setReaction.mutateAsync(reaction);
      }
    } catch (error) {
      console.error("Could not update comment reaction:", error);
    }
  }

  async function toggleReplies() {
    if (showReplies) {
      setShowReplies(false);
      return;
    }

    setShowReplies(true);

    if (!repliesData) {
      await loadReplies();
    }
  }

  async function handleDelete() {
    if (!window.confirm("Delete this comment?")) {
      return;
    }

    try {
      await deleteComment.mutateAsync(comment.id);
    } catch (error) {
      console.error("Could not delete comment:", error);
    }
  }

  return (
    <article
      className={`watch-comment ${isReply ? "watch-comment-reply" : ""}`}
    >
      <UserAvatar user={null} name={author} avatarUrl={comment.avatar_url} />

      <div className="watch-comment-main">
        <div className="watch-comment-heading">
          <strong>{author}</strong>

          <time dateTime={comment.created_at}>
            {formatCommentDate(comment.created_at)}
          </time>
        </div>

        <p>{comment.content}</p>

        <div className="watch-comment-actions">
          <button
            type="button"
            className={myReaction === "like" ? "liked" : ""}
            onClick={() => toggleReaction("like")}
            disabled={
              reactionsLoading ||
              setReaction.isPending ||
              removeReaction.isPending
            }
            aria-pressed={myReaction === "like"}
            aria-label={`Like comment. ${likes} likes`}
          >
            <ThumbsUp
              size={13}
              fill={myReaction === "like" ? "currentColor" : "none"}
            />
            {likes}
          </button>

          <button
            type="button"
            className={myReaction === "dislike" ? "liked" : ""}
            onClick={() => toggleReaction("dislike")}
            disabled={
              reactionsLoading ||
              setReaction.isPending ||
              removeReaction.isPending
            }
            aria-pressed={myReaction === "dislike"}
            aria-label={`Dislike comment. ${dislikes} dislikes`}
          >
            <ThumbsDown
              size={13}
              fill={myReaction === "dislike" ? "currentColor" : "none"}
            />
            {dislikes}
          </button>

          {!isReply && (
            <>
              <button type="button" onClick={() => onReply(comment.id, author)}>
                <MessageCircle size={13} />
                Reply
              </button>

              {comment.reply_count ? (
                <button type="button" onClick={toggleReplies}>
                  {showReplies ? "Hide" : "View"} {comment.reply_count}{" "}
                  {comment.reply_count === 1 ? "reply" : "replies"}
                </button>
              ) : null}
            </>
          )}

          {isOwnComment && (
            <button
              type="button"
              className="watch-comment-delete"
              onClick={handleDelete}
              disabled={deleteComment.isPending}
              aria-label="Delete comment"
            >
              <Trash2 size={13} />
            </button>
          )}
        </div>

        {setReaction.isError || removeReaction.isError ? (
          <span className="watch-comment-error" role="alert">
            Could not update reaction.
          </span>
        ) : null}

        {deleteComment.isError ? (
          <span className="watch-comment-error" role="alert">
            Could not delete comment.
          </span>
        ) : null}

        {!isReply && showReplies && (
          <div className="watch-comment-replies">
            {repliesLoading ? (
              <span>Loading replies...</span>
            ) : repliesError ? (
              <div>
                <span>Could not load replies.</span>

                <button type="button" onClick={() => loadReplies()}>
                  Try again
                </button>
              </div>
            ) : replies.length > 0 ? (
              replies.map((reply) => (
                <CommentItem
                  key={reply.id}
                  comment={reply}
                  videoId={videoId}
                  user={user}
                  onReply={onReply}
                  isReply
                />
              ))
            ) : (
              <span>No replies yet.</span>
            )}
          </div>
        )}
      </div>
    </article>
  );
}
