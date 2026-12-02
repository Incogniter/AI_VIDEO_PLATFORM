import { useState } from "react";
import {
  Bookmark,
  Check,
  Share2,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";

import { useAuth } from "../../auth/AuthProvider";
import { useAuthDialog } from "../../auth/AuthDialogProvider";

import {
  useRemoveVideoReaction,
  useSetVideoReaction,
  useVideoReactions,
} from "../../hooks/useWatch";

import "./VideoActions.css";

type Props = {
  videoId: string;
  title: string;
};

export default function VideoActions({ videoId, title }: Props) {
  const { user, isAuthLoading } = useAuth();
  const { requestAuth } = useAuthDialog();

  const [saved, setSaved] = useState(false);
  const [copied, setCopied] = useState(false);

  const {
    data: reactions,
    isLoading: reactionsLoading,
    isError: reactionsError,
  } = useVideoReactions(videoId);

  const setReaction = useSetVideoReaction(videoId);
  const removeReaction = useRemoveVideoReaction(videoId);

  const myReaction = reactions?.my_reaction ?? null;

  const isMutationPending =
    setReaction.isPending || removeReaction.isPending;

  const likes = reactions?.likes ?? 0;
  const dislikes = reactions?.dislikes ?? 0;

  async function shareVideo() {
    const url = window.location.href;

    if (navigator.share) {
      try {
        await navigator.share({ title, url });
      } catch {
        // The user cancelled the share action.
      }

      return;
    }

    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);

      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  function handleReaction(reaction: "like" | "dislike") {
    if (isAuthLoading || isMutationPending) return;

    if (!user) {
      requestAuth();
      return;
    }

    if (myReaction === reaction) {
      removeReaction.mutate();
      return;
    }

    setReaction.mutate(reaction);
  }

  return (
    <div className="watch-actions">
      <button
        type="button"
        className={myReaction === "like" ? "active" : ""}
        onClick={() => handleReaction("like")}
        disabled={reactionsLoading || isMutationPending || isAuthLoading}
        aria-pressed={myReaction === "like"}
        aria-label={`Like video. ${likes} likes`}
        title="Like"
      >
        <ThumbsUp
          size={16}
          fill={myReaction === "like" ? "currentColor" : "none"}
        />

        <span>Like</span>
        <span className="watch-action-count">{likes}</span>
      </button>

      <button
        type="button"
        className={myReaction === "dislike" ? "active" : ""}
        onClick={() => handleReaction("dislike")}
        disabled={reactionsLoading || isMutationPending || isAuthLoading}
        aria-pressed={myReaction === "dislike"}
        aria-label={`Dislike video. ${dislikes} dislikes`}
        title="Dislike"
      >
        <ThumbsDown
          size={16}
          fill={myReaction === "dislike" ? "currentColor" : "none"}
        />

        <span>Dislike</span>
        <span className="watch-action-count">{dislikes}</span>
      </button>

      <button type="button" onClick={shareVideo}>
        {copied ? <Check size={16} /> : <Share2 size={16} />}
        <span>{copied ? "Copied" : "Share"}</span>
      </button>

      <button
        type="button"
        className={saved ? "active" : ""}
        onClick={() => setSaved((value) => !value)}
        aria-pressed={saved}
      >
        <Bookmark size={16} fill={saved ? "currentColor" : "none"} />
        <span>{saved ? "Saved" : "Save"}</span>
      </button>

      {reactionsError && (
        <span className="watch-reaction-error" role="status">
          Reaction counts unavailable
        </span>
      )}

      {(setReaction.isError || removeReaction.isError) && (
        <span className="watch-reaction-error" role="alert">
          Could not update reaction. Please try again.
        </span>
      )}
    </div>
  );
}
