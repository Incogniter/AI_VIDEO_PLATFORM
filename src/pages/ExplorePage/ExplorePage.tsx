import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Bookmark, FileVideo, Lock, Globe } from "lucide-react";
import { Chip } from "@mui/material";

import { ApiError } from "../../api/client";
import { useVideos } from "../../hooks/useVideos";
import { formatRelativeAge } from "../../utils/formatRelativeAge";
import VideoGridSkeleton from "../../components/VideoGridSkeleton/VideoGridSkeleton";
import "./ExplorePage.css";

function formatFileSize(bytes: number | null): string {
  if (bytes == null) return "Size unavailable";

  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }

  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDuration(seconds: number | null): string {
  if (seconds == null) return "Duration unavailable";

  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const remainingSeconds = seconds % 60;

  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, "0")}:${String(remainingSeconds).padStart(2, "0")}`;
  }

  return `${minutes}:${String(remainingSeconds).padStart(2, "0")}`;
}

// function getStatusLabel(status: string): string {
//   const labels: Record<string, string> = {
//     uploading: "Uploading",
//     uploaded: "Uploaded",
//     processing: "Processing",
//     ready: "Ready",
//     failed: "Failed",
//   };

//   return labels[status] ?? status;
// }

export default function ExplorePage() {
  const [saved, setSaved] = useState<string[]>([]);
  const [searchParams] = useSearchParams();

  const query = (searchParams.get("q") || "").trim();
  const normalizedQuery = query.toLowerCase();

  const videosQuery = useVideos();
const videos = videosQuery.data?.pages.flatMap((page) => page.items) ?? [];
  const filteredVideos = useMemo(() => {
    if (!normalizedQuery) return videos;

    return videos.filter((video) =>
      [
        video.title,
        video.description,
        video.original_filename,
        video.visibility,
        video.status,
        video.mime_type,
      ]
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
      <div className="explore-heading">
        <p className="eyebrow">YOUR LIBRARY</p>

        <h1>{query ? `Results for “${query}”` : "Explore your videos"}</h1>

        <p className="explore-subtitle">
          Browse and manage the videos you have uploaded.
        </p>
      </div>

      {videosQuery.isError && (
        <div className="api-notice" role="alert">
          {videosQuery.error instanceof ApiError
            ? videosQuery.error.message
            : "Your videos could not be loaded. Please try again."}
        </div>
      )}

      {videosQuery.isLoading ? (
        <VideoGridSkeleton count={6} className="explore-video-grid" />
      ) : filteredVideos.length > 0 ? (
        <div className="video-grid explore-video-grid">
          {filteredVideos.map((video) => (
            <article className="video-card" key={video.video_id}>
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

                {/* <span className="cover-label">
                  {video.visibility.toUpperCase()}
                </span> */}

                <span className="duration">
                  {formatDuration(video.duration_seconds)}
                </span>
              </div>

              <div className="video-card-info">
                <div className="video-card-avatar">
                  <FileVideo size={18} />
                </div>

                <div className="video-card-text">
                  <h3>{video.title}</h3>

                  <p>{video.original_filename || "Original video"}</p>

                  <small>
                    {formatFileSize(video.size_bytes)}
                    {" · "}
                    {formatRelativeAge(video.created_at)}
                  </small>

                  {/* <div className="video-card-status">
                    <Chip size="small" label={getStatusLabel(video.status)} />

                    <Chip
                      size="small"
                      icon={
                        video.visibility === "private" ? (
                          <Lock size={13} />
                        ) : (
                          <Globe size={13} />
                        )
                      }
                      label={video.visibility}
                    />
                  </div> */}
                </div>

                <button
                  type="button"
                  className={`card-save${saved.includes(video.video_id) ? " is-liked" : ""}`}
                  aria-label={`${saved.includes(video.video_id) ? "Remove saved" : "Save"} ${video.title}`}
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
            ? "No videos match your search. Try another title or keyword."
            : "You have not uploaded any videos yet. Your videos will appear here."}
        </div>
      )}
    </div>
  );
}
