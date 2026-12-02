import { useState, type FormEvent } from "react";
import { Send } from "lucide-react";

import { useAuth } from "../../auth/AuthProvider";
import { useAuthDialog } from "../../auth/AuthDialogProvider";
import { useProfile } from "../../hooks/useProfile";
import { getDisplayName } from "../../auth/profile";

import { useComments, useCreateComment } from "../../hooks/useWatch";

import UserAvatar from "../UserAvatar/UserAvatar";
import CommentItem from "./CommentItem";

import "./CommentsSection.css";

type Props = {
  videoId: string;
};

type ReplyTarget = {
  id: string;
  author: string;
} | null;

export default function CommentsSection({ videoId }: Props) {
  const { user } = useAuth();
  const { requestAuth } = useAuthDialog();
  const { data: profile } = useProfile();

  const {
    data: commentsData,
    isLoading,
    isError,
    refetch,
  } = useComments(videoId);

  const createComment = useCreateComment(videoId);

  const [draft, setDraft] = useState("");
  const [replyTo, setReplyTo] = useState<ReplyTarget>(null);

  const comments = commentsData?.items ?? [];
  const total = commentsData?.total ?? 0;

  const author = profile?.display_name?.trim() || getDisplayName(user) || "You";

  async function submitComment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const content = draft.trim();

    if (!content) return;

    if (!user) {
      requestAuth();
      return;
    }

    try {
      await createComment.mutateAsync({
        content,
        parentId: replyTo?.id ?? null,
      });

      setDraft("");
      setReplyTo(null);
    } catch (error) {
      console.error("Could not create comment:", error);
    }
  }

  function handleReply(commentId: string, commentAuthor: string) {
    if (!user) {
      requestAuth();
      return;
    }

    setReplyTo({
      id: commentId,
      author: commentAuthor,
    });

    setDraft("");
  }

  return (
    <section className="watch-comments" aria-labelledby="watch-comments-title">
      <div className="watch-comments-heading">
        <h2 id="watch-comments-title">Comments</h2>
        <span>{total}</span>
      </div>

      {user ? (
        <form className="watch-comment-form" onSubmit={submitComment}>
          <UserAvatar
            user={user}
            name={author}
            avatarUrl={profile?.avatar_url}
          />

          <div className="watch-comment-compose">
            {replyTo && (
              <div className="watch-replying">
                <span>
                  Replying to <strong>{replyTo.author}</strong>
                </span>

                <button type="button" onClick={() => setReplyTo(null)}>
                  Cancel
                </button>
              </div>
            )}

            <textarea
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder={replyTo ? "Write your reply..." : "Add a comment..."}
              rows={2}
              maxLength={5000}
              aria-label="Write a comment"
            />

            <div className="watch-comment-submit-row">
              <span>{draft.length}/5000</span>

              <button
                type="submit"
                disabled={!draft.trim() || createComment.isPending}
              >
                <Send size={14} />

                {createComment.isPending
                  ? "Posting..."
                  : replyTo
                    ? "Reply"
                    : "Comment"}
              </button>
            </div>
          </div>
        </form>
      ) : (
        <div className="watch-comment-signin">
          <p>Join the conversation. Sign in to leave a comment.</p>

          <button type="button" onClick={() => requestAuth()}>
            Sign in to comment
          </button>
        </div>
      )}

      {createComment.isError && (
        <p className="watch-comment-error" role="alert">
          Could not post your comment. Please try again.
        </p>
      )}

      {isLoading ? (
        <div className="watch-comments-status">Loading comments...</div>
      ) : isError ? (
        <div className="watch-comments-status">
          <p>Could not load comments.</p>

          <button type="button" onClick={() => refetch()}>
            Try again
          </button>
        </div>
      ) : comments.length > 0 ? (
        <div className="watch-comment-list">
          {comments.map((comment) => (
            <CommentItem
              key={comment.id}
              comment={comment}
              videoId={videoId}
              user={user}
              onReply={handleReply}
            />
          ))}
        </div>
      ) : (
        <div className="watch-comments-empty">
          <span className="watch-comments-empty-icon">✦</span>

          <strong>No comments yet</strong>

          <p>Be the first to share what you think about this video.</p>
        </div>
      )}
    </section>
  );
}
