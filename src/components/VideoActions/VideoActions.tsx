import { useState } from "react";
import { Bookmark, Check, Heart, Share2 } from "lucide-react";

import "./VideoActions.css";

type Props = {
  title: string;
};

export default function VideoActions({ title }: Props) {
  const [liked, setLiked] = useState(false);
  const [saved, setSaved] = useState(false);
  const [copied, setCopied] = useState(false);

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

  return (
    <div className="watch-actions">
      <button
        type="button"
        className={liked ? "active" : ""}
        onClick={() => setLiked((value) => !value)}
        aria-pressed={liked}
      >
        <Heart size={16} fill={liked ? "currentColor" : "none"} />
        <span>{liked ? "Liked" : "Like"}</span>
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
    </div>
  );
}
