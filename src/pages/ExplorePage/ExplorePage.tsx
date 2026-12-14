import { useMemo, useState } from "react";
import { useSearchParams, Link } from "react-router-dom";
import { Bookmark, FileVideo } from "lucide-react";

import { ApiError } from "../../api/client";
import { useVideos } from "../../hooks/useVideos";
import { formatRelativeAge } from "../../utils/formatRelativeAge";
import VideoGridSkeleton from "../../components/VideoGridSkeleton/VideoGridSkeleton";
import LiveStreamsSection from "../../components/LiveStreams/LiveStreamsSection";
import "./ExplorePage.css";

export function formatDuration(seconds?: number | null): string {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) {
    return "00:00:00";
  }

  const totalSeconds = Math.floor(seconds);

  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const remainingSeconds = totalSeconds % 60;

  return [hours, minutes, remainingSeconds]
    .map((value) => String(value).padStart(2, "0"))
    .join(":");
}

export default function ExplorePage() {
  const [saved, setSaved] = useState<string[]>([]);

  const [searchParams] = useSearchParams();

  const query = (searchParams.get("q") || "").trim();

  const normalizedQuery = query.toLowerCase();

  // Fetch public videos from all users.
  const videosQuery = useVideos(query);
  const videos =
    videosQuery.data?.pages
      .flatMap((page) => page.items)
      .filter(
        (video) => video.visibility === "public" && video.status === "ready",
      ) ?? [];

  const filteredVideos = useMemo(() => {
    if (!normalizedQuery) return videos;

    return videos.filter((video) =>
      [video.title, video.description, video.original_filename, video.mime_type]
        .filter(Boolean)
        .join(" ")
        .toLowerCase()
        .includes(normalizedQuery),
    );
  }, [videos, normalizedQuery]);

  function toggleSaved(id: string) {
    setSaved((current) =>
      current.includes(id)
        ? current.filter((savedId) => savedId !== id)
        : [...current, id],
    );
  }

  return (
    <div className="explore-page">
      {/* Page heading */}
      <div className="explore-heading">
        <LiveStreamsSection variant="explore" />
        <p className="eyebrow">DISCOVER</p>

        <h1>{query ? `Results for "${query}"` : "Explore videos"}</h1>

        <p className="explore-subtitle">
          Discover and explore videos published by the community.
        </p>
      </div>

      {/* API errors */}
      {videosQuery.isError && (
        <div className="api-notice" role="alert">
          {videosQuery.error instanceof ApiError
            ? videosQuery.error.message
            : "Public videos could not be loaded. Please try again."}
        </div>
      )}

      {/* Public video grid */}
      {videosQuery.isLoading ? (
        <VideoGridSkeleton count={6} className="explore-video-grid" />
      ) : filteredVideos.length > 0 ? (
        <div className="video-grid explore-video-grid">
          {filteredVideos.map((video) => (
            <article className="video-card" key={video.video_id}>
              <Link
                to={`/watch/${video.video_id}`}
                className="video-cover-link"
                aria-label={`Watch ${video.title}`}
              >
                <div className="video-cover">
                  {video.thumbnail_url ? (
                    <img
                      src={video.thumbnail_url}
                      alt={video.title}
                      className="video-thumbnail"
                      loading="lazy"
                    />
                  ) : (
                    <FileVideo size={42} />
                  )}

                  <span className="duration">
                    {formatDuration(video.duration_seconds)}
                  </span>
                </div>
              </Link>

              <div className="video-card-info">
                <div className="video-card-avatar">
                  <FileVideo size={18} />
                </div>

                <div className="video-card-text">
                  <h3>{video.title}</h3>

                  <p>{video.description || "No description provided."}</p>

                  <small>{formatRelativeAge(video.created_at)}</small>
                </div>

                <button
                  type="button"
                  className={`card-save${
                    saved.includes(video.video_id) ? " is-liked" : ""
                  }`}
                  aria-label={`${
                    saved.includes(video.video_id) ? "Remove saved" : "Save"
                  } ${video.title}`}
                  onClick={() => toggleSaved(video.video_id)}
                >
                  <Bookmark
                    size={17}
                    fill={
                      saved.includes(video.video_id) ? "currentColor" : "none"
                    }
                  />
                </button>
              </div>
            </article>
          ))}
        </div>
      ) : (
        <div className="empty-state">
          {query
            ? "No public videos match your search. Try another title or keyword."
            : "No public videos are available yet."}
        </div>
      )}
    </div>
  );
}
