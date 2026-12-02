import { useState } from "react";
import { Heart, MessageCircle } from "lucide-react";
import type { User } from "@supabase/supabase-js";

import UserAvatar from "../UserAvatar/UserAvatar";

import "./CommentItem.css";

export type WatchComment = {
  id: string;
  author: string;
  body: string;
  createdAt: string;
  avatarUrl?: string | null;
  isOwn?: boolean;
  replies?: WatchComment[];
};

type Props = {
  comment: WatchComment;
  user: User | null;
  onReply: (comment: WatchComment) => void;
};

export default function CommentItem({
  comment,
  user,
  onReply,
}: Props) {
  const [liked, setLiked] = useState(false);

  return (
    <article className="watch-comment">
      <UserAvatar
        user={comment.isOwn ? user : null}
        name={comment.author}
        avatarUrl={comment.avatarUrl}
      />

      <div className="watch-comment-main">
        <div className="watch-comment-heading">
          <strong>{comment.author}</strong>
          <time>{comment.createdAt}</time>
        </div>

        <p>{comment.body}</p>

        <div className="watch-comment-actions">
          <button
            type="button"
            className={liked ? "liked" : ""}
            onClick={() => setLiked((value) => !value)}
            aria-pressed={liked}
          >
            <Heart
              size={13}
              fill={liked ? "currentColor" : "none"}
            />
            Like
          </button>

          <button
            type="button"
            onClick={() => onReply(comment)}
          >
            <MessageCircle size={13} />
            Reply
          </button>
        </div>

        {comment.replies && comment.replies.length > 0 && (
          <div className="watch-comment-replies">
            {comment.replies.map((reply) => (
              <CommentItem
                key={reply.id}
                comment={reply}
                user={user}
                onReply={onReply}
              />
            ))}
          </div>
        )}
      </div>
    </article>
  );
}