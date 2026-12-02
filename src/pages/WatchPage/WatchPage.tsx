import { useMemo } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, FileVideo, MoreHorizontal } from "lucide-react";

import { useVideos, useVideo } from "../../hooks/useVideos";

import { formatRelativeAge } from "../../utils/formatRelativeAge";

import VideoPlayer from "../../components/VideoPlayer/VideoPlayer";
import CreatorInfo from "../../components/CreatorInfo/CreatorInfo";
import VideoActions from "../../components/VideoActions/VideoActions";
import CommentsSection from "../../components/CommentsSection/CommentsSection";

import "./WatchPage.css";

export default function WatchPage() {
  const { videoId = "" } = useParams<{ videoId: string }>();

  const { data: video, isLoading, isError } = useVideo(videoId);

  const videosQuery = useVideos("");

  const videos = useMemo(
    () => videosQuery.data?.pages.flatMap((page) => page.items) ?? [],
    [videosQuery.data],
  );

  const relatedVideos = videos
    .filter(
      (item) =>
        item.video_id !== videoId &&
        item.visibility === "public" &&
        item.status === "ready",
    )
    .slice(0, 5);

  if (isLoading) {
    return (
      <div className="watch-state">
        <span className="watch-state-spinner" />
        Loading video details...
      </div>
    );
  }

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

  return (
    <div className="watch-page">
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
        <main className="watch-main">
          <VideoPlayer
            videoId={video.video_id}
            title={video.title}
            thumbnailUrl={video.thumbnail_url}
            videoUrl={video.video_url}
            visibility={video.visibility}
          />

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
              {formatRelativeAge(video.created_at)}

              <span>·</span>

              {video.duration_seconds
                ? `${Math.floor(video.duration_seconds / 60)} min`
                : "Duration unavailable"}
            </div>
          </div>

          <div className="watch-creator-actions">
            <CreatorInfo
              creatorId={video.creator_id ?? ""}
              displayName={video.creator_display_name || "Community creator"}
              avatarUrl={video.creator_avatar_url}
            />
            <VideoActions videoId={video.video_id} title={video.title} />{" "}
          </div>

          <CommentsSection videoId={video.video_id} />
        </main>

        <aside className="watch-related">
          <div className="watch-related-heading">
            <h2>Up next</h2>
            <span>Related videos</span>
          </div>

          {relatedVideos.length ? (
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
