import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Radio, Video, Wifi } from "lucide-react";

import { getPublicLiveStreams } from "../../api/liveStreaming";
import "./LiveStreamsSection.css";

interface LiveStreamsSectionProps {
  variant?: "home" | "explore";
}

export default function LiveStreamsSection({
  variant = "home",
}: LiveStreamsSectionProps) {
  const liveStreamsQuery = useQuery({
    queryKey: ["live-streams", "public"],
    queryFn: getPublicLiveStreams,
    staleTime: 10_000,
    refetchInterval: 15_000,
    refetchIntervalInBackground: false,
    retry: 1,
  });

  const streams = liveStreamsQuery.data?.items ?? [];

  // Don't display an empty section.
  if (!liveStreamsQuery.isLoading && streams.length === 0) {
    return null;
  }

  return (
    <section
      className={`live-streams-section live-streams-${variant}`}
      aria-label="Public live streams"
    >
      <div className="live-streams-heading">
        <div>
          <p className="eyebrow">STREAMLINE LIVE</p>
          <h2>
            <span className="live-heading-indicator" />
            {variant === "home" ? "Live Now" : "Live streams"}
          </h2>
          <p className="live-streams-subtitle">
            Watch creators broadcasting right now.
          </p>
        </div>

        <span className="live-count">
          <Radio size={14} />
          {liveStreamsQuery.isLoading ? "Loading" : `${streams.length} LIVE`}
        </span>
      </div>

      {liveStreamsQuery.isError ? (
        <div className="live-streams-error">
          Live streams are temporarily unavailable.
        </div>
      ) : liveStreamsQuery.isLoading ? (
        <div className="live-streams-grid">
          {[1, 2].map((item) => (
            <div className="live-stream-card live-stream-skeleton" key={item}>
              <div className="live-stream-thumbnail" />
              <div className="live-stream-card-info">
                <div className="live-skeleton-line" />
                <div className="live-skeleton-line short" />
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="live-streams-grid">
          {streams.map((stream) => (
            <Link
              to={`/live/${stream.id}`}
              className="live-stream-card"
              key={stream.id}
              aria-label={`Watch live stream: ${stream.title}`}
            >
              <div className="live-stream-thumbnail">
                {stream.thumbnail_url ? (
                  <img
                    src={stream.thumbnail_url}
                    alt={stream.title}
                    loading="lazy"
                  />
                ) : (
                  <div className="live-stream-placeholder">
                    <Video size={42} />
                    <span>STREAMLINE LIVE</span>
                  </div>
                )}

                <span className="live-stream-badge">
                  <span />
                  LIVE
                </span>

                <span className="live-stream-watch-label">
                  <Wifi size={14} />
                  Watch live
                </span>
              </div>

              <div className="live-stream-card-info">
                <div className="live-stream-avatar">
                  <Video size={17} />
                </div>

                <div className="live-stream-card-copy">
                  <h3>{stream.title}</h3>

                  <p>{stream.description || "Live broadcast on Streamline"}</p>

                  <small>Live creator</small>
                </div>
              </div>
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}
