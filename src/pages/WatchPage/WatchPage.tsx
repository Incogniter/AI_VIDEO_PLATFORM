import { useMemo } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, FileVideo, MoreHorizontal } from "lucide-react";
import { useAuth } from "../../auth/AuthProvider";
import { useWatchRealtime } from "../../hooks/useWatchRealtime";
import WatchMetadataEditor from "../../components/WatchMetadataEditor/WatchMetadataEditor";
import VideoPlayer from "../../components/VideoPlayer/VideoPlayer";
import CreatorInfo from "../../components/CreatorInfo/CreatorInfo";
import VideoActions from "../../components/VideoActions/VideoActions";
import CommentsSection from "../../components/CommentsSection/CommentsSection";

import { useVideos, useVideo } from "../../hooks/useVideos";
import { formatRelativeAge } from "../../utils/formatRelativeAge";

import "./WatchPage.css";

export default function WatchPage() {
  const { videoId = "" } = useParams<{
    videoId: string;
  }>();

  const { user } = useAuth();

  // Current video
  const { data: video, isLoading, isError } = useVideo(videoId);
  useWatchRealtime({
    videoId: video?.video_id ?? "",
    creatorId: video?.creator_id,
    enabled: Boolean(video?.video_id),
  });
  // Related videos
  const videosQuery = useVideos("");

  const videos = useMemo(
    () => videosQuery.data?.pages.flatMap((page) => page.items) ?? [],
    [videosQuery.data],
  );

  const relatedVideos = useMemo(
    () =>
      videos
        .filter(
          (item) =>
            item.video_id !== videoId &&
            item.visibility === "public" &&
            item.status === "ready",
        )
        .slice(0, 5),
    [videos, videoId],
  );

  // Loading state
  if (isLoading) {
    return (
      <div className="watch-state">
        <span className="watch-state-spinner" />
        Loading video details...
      </div>
    );
  }

  // Error / unavailable state
  if (isError || !video) {
    return (
      <div className="watch-state watch-not-found">
        <FileVideo size={30} />

        <h1>Video unavailable</h1>

        <p>
          This video may have been removed, is still processing, or you may not
          have permission to watch it.
        </p>

        <Link to="/explore">
          <ArrowLeft size={15} />
          Back to Explore
        </Link>
      </div>
    );
  }

  // Only the video owner can edit metadata.
  const isVideoOwner = Boolean(user?.id) && user?.id === video.creator_id;

  return (
    <div className="watch-page">
      {/* Top navigation */}
      <div className="watch-topline">
        <Link to="/explore" className="watch-back-link">
          <ArrowLeft size={15} />
          Back to Explore
        </Link>

        <button
          type="button"
          className="watch-more-button"
          aria-label="More video options"
        >
          <MoreHorizontal size={20} />
        </button>
      </div>

      <div className="watch-layout">
        {/* Main video content */}
        <main className="watch-main">
          {/* Video player */}
          <VideoPlayer
            videoId={video.video_id}
            title={video.title}
            thumbnailUrl={video.thumbnail_url}
            videoUrl={video.video_url}
            visibility={video.visibility}
          />

          {/* Video information */}
          <div className="watch-video-heading">
            <div className="watch-video-tags">
              <span>COMMUNITY VIDEO</span>

              <span>{video.visibility.toUpperCase()}</span>
            </div>

            <h1>{video.title}</h1>

            <p className="watch-video-description">
              {video.description || "No description provided."}
            </p>

            <div className="watch-video-meta">
              <span>{formatRelativeAge(video.created_at)}</span>

              <span>·</span>

              <span>
                {video.duration_seconds
                  ? `${Math.floor(video.duration_seconds / 60)} min`
                  : "Duration unavailable"}
              </span>
            </div>

            {/* Owner-only metadata editing */}
            {isVideoOwner && (
              <div className="watch-metadata-edit">
                <WatchMetadataEditor
                  videoId={video.video_id}
                  title={video.title}
                  description={video.description ?? ""}
                />
              </div>
            )}
          </div>

          {/* Creator and video actions */}
          <div className="watch-creator-actions">
            <CreatorInfo
              creatorId={video.creator_id ?? ""}
              displayName={video.creator_display_name || "Creator"}
              avatarUrl={video.creator_avatar_url}
              bio={video.creator_bio}
            />

            <VideoActions videoId={video.video_id} title={video.title} />
          </div>

          {/* Comments and replies */}
          <CommentsSection videoId={video.video_id} />
        </main>

        {/* Related videos */}
        <aside className="watch-related">
          <div className="watch-related-heading">
            <h2>Up next</h2>
            <span>Related videos</span>
          </div>

          {relatedVideos.length > 0 ? (
            relatedVideos.map((item) => (
              <Link
                to={`/watch/${item.video_id}`}
                className="watch-related-card"
                key={item.video_id}
              >
                <div className="watch-related-thumb">
                  {item.thumbnail_url ? (
                    <img src={item.thumbnail_url} alt="" loading="lazy" />
                  ) : (
                    <FileVideo size={22} />
                  )}

                  <span>
                    {item.duration_seconds
                      ? `${Math.floor(item.duration_seconds / 60)}m`
                      : "Video"}
                  </span>
                </div>

                <div className="watch-related-copy">
                  <strong>{item.title}</strong>

                  <p>{item.description || "No description provided."}</p>

                  <small>{formatRelativeAge(item.created_at)}</small>
                </div>
              </Link>
            ))
          ) : (
            <div className="watch-related-empty">
              More community videos will appear here.
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
