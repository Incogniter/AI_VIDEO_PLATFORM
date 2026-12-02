import { useState } from "react";
import { Maximize2, Pause, Play, Settings, Volume2 } from "lucide-react";

import "./VideoPlayer.css";

type Props = {
  title: string;
  thumbnailUrl?: string | null;
};

export default function VideoPlayer({ title, thumbnailUrl }: Props) {
  const [playing, setPlaying] = useState(false);

  return (
    <div
      className="watch-player"
      aria-label={`Video player preview for ${title}`}
    >
      {thumbnailUrl ? (
        <img className="watch-player-poster" src={thumbnailUrl} alt="" />
      ) : (
        <div className="watch-player-art">
          <span className="watch-player-mark">S</span>
          <span>VIDEO PREVIEW</span>
        </div>
      )}

      <div className="watch-player-shade" />

      <button
        type="button"
        className="watch-player-center"
        aria-label={playing ? "Pause preview" : "Play preview"}
        onClick={() => setPlaying((value) => !value)}
      >
        {playing ? (
          <Pause size={27} fill="currentColor" />
        ) : (
          <Play size={27} fill="currentColor" />
        )}
      </button>

      <div className="watch-player-controls">
        <button
          type="button"
          aria-label={playing ? "Pause" : "Play"}
          onClick={() => setPlaying((value) => !value)}
        >
          {playing ? <Pause size={18} /> : <Play size={18} />}
        </button>

        <span className="watch-player-time">00:00 / 00:00</span>

        <div className="watch-player-progress">
          <span />
        </div>

        <button type="button" aria-label="Volume">
          <Volume2 size={18} />
        </button>

        <button type="button" aria-label="Settings">
          <Settings size={18} />
        </button>

        <button type="button" aria-label="Fullscreen">
          <Maximize2 size={18} />
        </button>
      </div>

      <span className="watch-player-notice">
        Playback will be available soon
      </span>
    </div>
  );
}
