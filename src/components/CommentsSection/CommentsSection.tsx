import { useState, type FormEvent } from "react";
import { Send } from "lucide-react";

import { useAuth } from "../../auth/AuthProvider";
import { useAuthDialog } from "../../auth/AuthDialogProvider";
import { useProfile } from "../../hooks/useProfile";
import { getDisplayName } from "../../auth/profile";

import UserAvatar from "../UserAvatar/UserAvatar";
import CommentItem, { type WatchComment } from "./CommentItem";

import "./CommentsSection.css";

type Props = {
  videoId: string;
};

export default function CommentsSection({ videoId }: Props) {
  const { user } = useAuth();
  const { requestAuth } = useAuthDialog();
  const { data: profile } = useProfile();

  const [comments, setComments] = useState<WatchComment[]>([]);
  const [draft, setDraft] = useState("");
  const [replyTo, setReplyTo] = useState("");

  const author = profile?.display_name?.trim() || getDisplayName(user) || "You";

  function submitComment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const body = draft.trim();

    if (!body || !user) return;

    setComments((current) => [
      {
        id: `${videoId}-${Date.now()}`,
        author,
        body,
        createdAt: "Just now",
        avatarUrl: profile?.avatar_url,
        isOwn: true,
      },
      ...current,
    ]);

    setDraft("");
    setReplyTo("");
  }

  return (
    <section className="watch-comments" aria-labelledby="watch-comments-title">
      <div className="watch-comments-heading">
        <h2 id="watch-comments-title">Comments</h2>
        <span>{comments.length}</span>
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
                Replying to {replyTo}
                <button type="button" onClick={() => setReplyTo("")}>
                  Cancel
                </button>
              </div>
            )}

            <textarea
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder="Add a comment..."
              rows={2}
              maxLength={2000}
              aria-label="Write a comment"
            />

            <div className="watch-comment-submit-row">
              <span>{draft.length}/2000</span>

              <button type="submit" disabled={!draft.trim()}>
                <Send size={14} />
                Comment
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

      {comments.length > 0 ? (
        <div className="watch-comment-list">
          {comments.map((comment) => (
            <CommentItem
              key={comment.id}
              comment={comment}
              user={user}
              onReply={setReplyTo}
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

      <p className="watch-comments-preview-note">
        Comments are currently a local preview and will be saved once comments
        are connected.
      </p>
    </section>
  );
}
