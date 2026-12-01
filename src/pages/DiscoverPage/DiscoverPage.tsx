import { useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import { Skeleton, Chip } from "@mui/material";
import {
  ArrowRight,
  Bookmark,
  Clock3,
  FileVideo,
  Lock,
  Globe,
} from "lucide-react";

import { ApiError } from "../../api/client";
import { useVideos } from "../../hooks/useVideos";
import { formatRelativeAge } from "../../utils/formatRelativeAge";
import VideoGridSkeleton from "../../components/VideoGridSkeleton/VideoGridSkeleton";
import { useAuth } from "../../auth/AuthProvider";
import { getDisplayName } from "../../auth/profile";
import { formatToday, getGreeting } from "../../utils/greeting";

import "./DiscoverPage.css";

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

export default function DiscoverPage() {
  const [searchParams] = useSearchParams();
  const videosQuery = useVideos();
  const { user } = useAuth();

  const displayName = getDisplayName(user);
  const search = (searchParams.get("q") || "").toLowerCase().trim();

    const videos = videosQuery.data?.pages.flatMap((page) => page.items) ?? [];  const filteredVideos = useMemo(() => {
    if (!search) return videos;

    return videos.filter((video) =>
      [
        video.title,
        video.description,
        video.original_filename,
        video.visibility,
        video.status,
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase()
        .includes(search),
    );
  }, [videos, search]);

  const featuredVideo = filteredVideos[0];

  return (
    <div className="discover-page">
      <div className="welcome-row">
        <div>
          <p className="eyebrow">{formatToday()}</p>
          <h1>
            {getGreeting()}, {displayName}
          </h1>
        </div>
      </div>

      {videosQuery.isError && (
        <div className="api-notice" role="alert">
          {videosQuery.error instanceof ApiError
            ? videosQuery.error.message
            : "Your videos could not be loaded. Please try again."}
        </div>
      )}

      <section className="featured-section">
        <div className="section-heading">
          <div>
            <p className="eyebrow">YOUR LIBRARY</p>
            <h2>Your videos</h2>
          </div>

          <span className="quality-pill">
            {videosQuery.data?.pages.reduce((acc, page) => acc + page.items.length, 0) ?? 0} videos
          </span>
        </div>

        {videosQuery.isLoading ? (
          <div
            className="hero-card hero-loading"
            aria-label="Loading videos"
            aria-busy="true"
          >
            <Skeleton
              variant="rectangular"
              animation="wave"
              className="hero-loading-art"
            />

            <div className="hero-loading-copy">
              <Skeleton animation="wave" width="42%" />
              <Skeleton animation="wave" width="78%" height={32} />
              <Skeleton animation="wave" width="88%" height={18} />
            </div>
          </div>
        ) : featuredVideo ? (
          <article className="hero-card">
            <div className="hero-art">
              {featuredVideo.thumbnail_url ? (
                <img
                  src={featuredVideo.thumbnail_url}
                  alt={featuredVideo.title}
                  className="video-thumbnail"
                />
              ) : (
                <FileVideo size={64} />
              )}

              <div className="hero-art-glow" />

              <span className="duration">
                {formatDuration(featuredVideo.duration_seconds)}
              </span>
            </div>

            <div className="hero-copy">
              <div className="content-tags">
                <span>YOUR VIDEO</span>
                <span>{featuredVideo.visibility.toUpperCase()}</span>
              </div>

              <h3>{featuredVideo.title}</h3>

              <p>{featuredVideo.description || "No description provided."}</p>

              <div className="creator-line">
                <span className="avatar">
                  {displayName.slice(0, 1).toUpperCase()}
                </span>

                <span>
                  <strong>{displayName}</strong>
                  <small>
                    {formatFileSize(featuredVideo.size_bytes)}
                    {" · "}
                    {formatRelativeAge(featuredVideo.created_at)}
                  </small>
                </span>
              </div>
{/* 
              <div className="hero-actions">
                <Chip
                  size="small"
                  label={getStatusLabel(featuredVideo.status)}
                />

                <Chip
                  size="small"
                  icon={
                    featuredVideo.visibility === "private" ? (
                      <Lock size={14} />
                    ) : (
                      <Globe size={14} />
                    )
                  }
                  label={featuredVideo.visibility}
                />
              </div> */}
            </div>
          </article>
        ) : null}
      </section>

      <section className="ai-banner">
        <div className="ai-icon">
          <Clock3 size={18} />
        </div>

        <div className="ai-copy">
          <strong>Make every video more useful</strong>
          <span>
            Ask questions, explore key moments and discover ideas across your
            library.
          </span>
        </div>

        <button>
          Explore AI features <ArrowRight size={16} />
        </button>
      </section>

      <section className="trending-section">
        <div className="section-heading compact">
          <div>
            <p className="eyebrow">YOUR COLLECTION</p>
            <h2>
              {search
                ? `Results for "${searchParams.get("q")}"`
                : "Recently uploaded"}
            </h2>
          </div>
        </div>

        {videosQuery.isLoading ? (
          <VideoGridSkeleton count={3} />
        ) : filteredVideos.length > 0 ? (
          <div className="video-grid">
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
                    </div> */}
                  </div>

                  <button
                    className="card-save"
                    aria-label={`Video ${video.title}`}
                    type="button"
                  >
                    <Bookmark size={17} />
                  </button>
                </div>
              </article>
            ))}
          </div>
        ) : (
          <div className="empty-state">
            {search
              ? "No videos match your search. Try another title or keyword."
              : "You have not uploaded any videos yet. Your uploaded videos will appear here."}
          </div>
        )}
      </section>
    </div>
  );
}
