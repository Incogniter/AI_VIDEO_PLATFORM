import { useMemo } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Skeleton } from "@mui/material";
import { ArrowRight, Bookmark, Clock3, FileVideo } from "lucide-react";

import { ApiError } from "../../api/client";
import { useVideos } from "../../hooks/useVideos";
import { useMyRecentlyPublishedVideo } from "../../hooks/useMyVideos";
import { formatRelativeAge } from "../../utils/formatRelativeAge";
import VideoGridSkeleton from "../../components/VideoGridSkeleton/VideoGridSkeleton";
import { useAuth } from "../../auth/AuthProvider";
import { getDisplayName } from "../../auth/profile";
import { formatToday, getGreeting } from "../../utils/greeting";
import { useProfile } from "../../hooks/useProfile";
import LiveStreamsSection from "../../components/LiveStreams/LiveStreamsSection";
import "./DiscoverPage.css";

function formatFileSize(bytes: number | null): string {
  if (bytes == null) return "Size unavailable";

  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }

  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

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

export default function DiscoverPage() {
  const [searchParams] = useSearchParams();
  const search = (searchParams.get("q") || "").toLowerCase().trim();

  const { user } = useAuth();
  const { data: profile } = useProfile();

  const displayName = profile?.display_name?.trim() || getDisplayName(user);

  const featuredQuery = useMyRecentlyPublishedVideo(Boolean(user));
  const publicVideosQuery = useVideos(search);

  const featuredVideo = featuredQuery.data?.items[0];

  const publicVideos =
    publicVideosQuery.data?.pages
      .flatMap((page) => page.items)
      .filter(
        (video) => video.visibility === "public" && video.status === "ready",
      ) ?? [];

  const filteredVideos = useMemo(() => {
    if (!search) return publicVideos;

    return publicVideos.filter((video) =>
      [video.title, video.description, video.original_filename, video.mime_type]
        .filter(Boolean)
        .join(" ")
        .toLowerCase()
        .includes(search),
    );
  }, [publicVideos, search]);

  const loadingError = user
    ? featuredQuery.error || publicVideosQuery.error
    : publicVideosQuery.error;

  return (
    <div className="discover-page">
      <div className="welcome-row">
        <LiveStreamsSection variant="explore" />
        <div>
          <p className="eyebrow">{formatToday()}</p>
          <h1>
            {getGreeting()}, {displayName}
          </h1>
        </div>
      </div>

      {((user && featuredQuery.isError) || publicVideosQuery.isError) && (
        <div className="api-notice" role="alert">
          {loadingError instanceof ApiError
            ? loadingError.message
            : "Videos could not be loaded. Please try again."}
        </div>
      )}

      {user && (
        <section className="featured-section">
          <div className="section-heading">
            <div>
              <p className="eyebrow">YOUR LIBRARY</p>
              <h2>Your videos</h2>
            </div>
          </div>

          {featuredQuery.isLoading ? (
            <div
              className="hero-card hero-loading"
              aria-label="Loading your latest published video"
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
            <Link
              to={`/watch/${featuredVideo.video_id}`}
              className="hero-card discover-featured-link"
              aria-label={`Watch ${featuredVideo.title}`}
            >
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
                      {formatRelativeAge(
                        featuredVideo.updated_at ?? featuredVideo.created_at,
                      )}
                    </small>
                  </span>
                </div>
              </div>
            </Link>
          ) : (
            <div className="empty-state">
              You haven't published a video yet. Your latest published video
              will appear here.
            </div>
          )}
        </section>
      )}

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

        <button type="button">
          Explore AI features
          <ArrowRight size={16} />
        </button>
      </section>

      <section className="trending-section">
        <div className="section-heading compact">
          <div>
            <p className="eyebrow">PUBLIC LIBRARY</p>

            <h2>
              {search
                ? `Results for "${searchParams.get("q")}"`
                : "Recently uploaded"}
            </h2>
          </div>
        </div>

        {publicVideosQuery.isLoading ? (
          <VideoGridSkeleton count={3} />
        ) : filteredVideos.length > 0 ? (
          <div className="video-grid">
            {filteredVideos.map((video) => (
              <article className="video-card" key={video.video_id}>
                <Link
                  to={`/watch/${video.video_id}`}
                  className="video-cover discover-video-link"
                  aria-label={`Watch ${video.title}`}
                >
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
                </Link>

                <div className="video-card-info">
                  <div className="video-card-text">
                    <h3>
                      <Link
                        to={`/watch/${video.video_id}`}
                        className="discover-video-title"
                      >
                        {video.title}
                      </Link>
                    </h3>

                    <p>{video.description || "No description provided."}</p>

                    <small>{formatRelativeAge(video.created_at)}</small>
                  </div>

                  <button
                    className="card-save"
                    aria-label={`Save ${video.title}`}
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
              ? "No public videos match your search. Try another title or keyword."
              : "No public videos are available yet."}
          </div>
        )}
      </section>
    </div>
  );
}
