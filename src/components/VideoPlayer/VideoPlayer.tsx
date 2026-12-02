import { useState } from "react";
import { FileVideo } from "lucide-react";

import "./VideoPlayer.css";

type Props = {
  title: string;
  thumbnailUrl?: string | null;
  videoUrl?: string | null;
  mimeType?: string | null;
};

export default function VideoPlayer({
  title,
  thumbnailUrl,
  videoUrl,
  mimeType,
}: Props) {
  const [hasError, setHasError] = useState(false);

  if (!videoUrl || hasError) {
    return (
      <div className="watch-player watch-player-unavailable">
        <FileVideo size={38} />

        <strong>
          {hasError
            ? "Unable to play this video"
            : "Video playback unavailable"}
        </strong>

        <span>
          {hasError
            ? "The video could not be loaded. Please try again."
            : "The playback URL is not available yet."}
        </span>
      </div>
    );
  }

  return (
    <div className="watch-player">
      <video
        className="watch-player-video"
        controls
        playsInline
        preload="metadata"
        poster={thumbnailUrl || undefined}
        aria-label={title}
        onError={() => setHasError(true)}
        onLoadedData={() => setHasError(false)}
      >
        <source src={videoUrl} type={mimeType || "video/mp4"} />
        Your browser does not support HTML5 video playback.
      </video>
    </div>
  );
}
