import { useEffect, useRef, useState, type FormEvent } from "react";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  Button,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
} from "@mui/material";

import {
  FileVideo2,
  CalendarDays,
  LockKeyhole,
  Globe2,
  Trash2,
  RefreshCw,
} from "lucide-react";

import { getCurrentBackendUser } from "../../api/auth";

import {
  deleteVideo,
  updateVideoVisibility,
  retryVideoProcessing,
  type VideoSummary,
} from "../../api/videos";

import { useAuth } from "../../auth/AuthProvider";
import { useAuthDialog } from "../../auth/AuthDialogProvider";
import { getDisplayName } from "../../auth/profile";

import { APP_ROUTES, USER_FACING_ERRORS } from "../../constants/app";

import UserAvatar from "../../components/UserAvatar/UserAvatar";
import PageSkeleton from "../../components/PageSkeleton/PageSkeleton";

import { useMyVideos } from "../../hooks/useMyVideos";

import "./ProfilePage.css";

export default function ProfilePage() {
  const {
    user,
    isAuthLoading,
    isSupabaseConfigured,
    updateDisplayName,
    signOut,
  } = useAuth();

  const { requestAuth } = useAuthDialog();

  const queryClient = useQueryClient();

  const [name, setName] = useState("");
  const [initialName, setInitialName] = useState("");

  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const [selectedVideo, setSelectedVideo] = useState<VideoSummary | null>(null);

  const [actionError, setActionError] = useState("");

  const videosQuery = useMyVideos();

  const fetchNextPage = videosQuery.fetchNextPage;

  const videos = videosQuery.data?.pages.flatMap((page) => page.items) ?? [];

  const loadMoreRef = useRef<HTMLDivElement | null>(null);

  const backendUser = useQuery({
    queryKey: ["auth", "me", user?.id],
    queryFn: getCurrentBackendUser,
    enabled: Boolean(user),
    retry: false,
  });

  // Check whether display name has changed
  const hasNameChanged = name.trim() !== initialName.trim();

  // Delete video
  const deleteMutation = useMutation({
    mutationFn: deleteVideo,

    onMutate: () => {
      setActionError("");
    },

    onSuccess: async () => {
      setSelectedVideo(null);

      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: ["my-videos"],
        }),
        queryClient.invalidateQueries({
          queryKey: ["videos"],
        }),
      ]);
    },

    onError: () => {
      setActionError("Could not delete this video.");
    },
  });

  // Change Draft / Published status
  const visibilityMutation = useMutation({
    mutationFn: ({
      videoId,
      visibility,
    }: {
      videoId: string;
      visibility: "public" | "private";
    }) => updateVideoVisibility(videoId, visibility),

    onMutate: () => {
      setActionError("");
    },

    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: ["my-videos"],
        }),
        queryClient.invalidateQueries({
          queryKey: ["videos"],
        }),
        queryClient.invalidateQueries({
          queryKey: ["my-recently-published-video"],
        }),
      ]);
    },

    onError: () => {
      setActionError("Could not update publishing status.");
    },
  });

  // Retry failed video processing
  const retryMutation = useMutation({
    mutationFn: retryVideoProcessing,

    onMutate: () => {
      setActionError("");
    },

    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: ["my-videos"],
      });
    },

    onError: () => {
      setActionError("Could not restart video processing.");
    },
  });

  // Initialize profile name
  useEffect(() => {
    const currentName = getDisplayName(user);

    setName(currentName);
    setInitialName(currentName);

    setNotice("");
    setError("");
  }, [user]);

  // Infinite scrolling using IntersectionObserver
  useEffect(() => {
    const sentinel = loadMoreRef.current;

    if (
      !sentinel ||
      !videosQuery.hasNextPage ||
      videosQuery.isFetchingNextPage
    ) {
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[0];

        if (
          entry.isIntersecting &&
          videosQuery.hasNextPage &&
          !videosQuery.isFetchingNextPage
        ) {
          void videosQuery.fetchNextPage();
        }
      },
      {
        root: null,
        rootMargin: "200px",
        threshold: 0,
      },
    );

    observer.observe(sentinel);

    return () => {
      observer.disconnect();
    };
  }, [
    videosQuery.hasNextPage,
    videosQuery.isFetchingNextPage,
    videosQuery.fetchNextPage,
  ]);

  // Save profile
  async function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const trimmedName = name.trim();

    // Prevent saving when nothing has changed
    if (!trimmedName || !hasNameChanged || busy) {
      return;
    }

    setBusy(true);
    setNotice("");
    setError("");

    try {
      await updateDisplayName(trimmedName);

      // Update original name after successful save
      setName(trimmedName);
      setInitialName(trimmedName);

      setNotice("Your profile name has been updated.");
    } catch {
      setError(USER_FACING_ERRORS.profileUpdate);
    } finally {
      setBusy(false);
    }
  }

  // Sign out
  async function handleSignOut() {
    setBusy(true);
    setError("");

    try {
      await signOut();
    } catch {
      setError(USER_FACING_ERRORS.signOut);
    } finally {
      setBusy(false);
    }
  }

  // Format file size
  function formatFileSize(bytes: number | null) {
    if (bytes == null) {
      return "Size unavailable";
    }

    if (bytes < 1024 * 1024) {
      return `${(bytes / 1024).toFixed(0)} KB`;
    }

    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  // Format upload date
  function formatUploadDate(value: string) {
    const date = new Date(value);

    if (Number.isNaN(date.getTime())) {
      return "Date unavailable";
    }

    return new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
    }).format(date);
  }

  if (isAuthLoading) {
    return <PageSkeleton />;
  }

  // Guest profile
  if (!user) {
    return (
      <section className="profile-page">
        <p className="eyebrow">YOUR SPACE</p>

        <h1>Guest profile</h1>

        <p className="profile-subtitle">
          Sign in to personalize your profile and sync it across devices.
        </p>

        <Button
          variant="contained"
          disabled={!isSupabaseConfigured}
          onClick={() => requestAuth(APP_ROUTES.profile)}
        >
          Sign in or register
        </Button>

        {!isSupabaseConfigured && (
          <p className="profile-error">Configure Supabase to enable sign-in.</p>
        )}
      </section>
    );
  }

  return (
    <section className="profile-page">
      <p className="eyebrow">ACCOUNT SETTINGS</p>

      <h1>Your profile</h1>

      <p className="profile-subtitle">
        Your Google profile photo is used automatically. You can change the name
        shown in Streamline.
      </p>

      <div className="profile-card">
        {/* User information */}
        <UserAvatar user={user} name={getDisplayName(user)} size="large" />

        <div className="profile-identity">
          <strong>{getDisplayName(user)}</strong>
          <span>{user.email || user.phone}</span>
        </div>

        {/* Backend authentication status */}
        <p
          className={`backend-auth-status ${
            backendUser.isSuccess
              ? "verified"
              : backendUser.isError
                ? "failed"
                : ""
          }`}
          role="status"
        >
          {backendUser.isLoading
            ? "Verifying your session with the backend…"
            : backendUser.isSuccess
              ? "Session verified by the backend"
              : backendUser.isError
                ? "Backend session verification is unavailable"
                : ""}
        </p>

        {/* Creator video library */}
        <section className="my-videos-section">
          <div className="my-videos-heading">
            <div>
              <p className="eyebrow">YOUR LIBRARY</p>
              <h2>Your videos</h2>
            </div>

            <span>{videos.length} videos</span>
          </div>

          {/* Initial loading */}
          {videosQuery.isLoading && (
            <div className="my-videos-state">Loading your videos...</div>
          )}

          {/* Loading error */}
          {videosQuery.isError && (
            <div className="my-videos-state error">
              Could not load your videos. Please try again.
            </div>
          )}

          {/* Empty library */}
          {videosQuery.isSuccess && videos.length === 0 && (
            <div className="my-videos-empty">
              <FileVideo2 size={26} />

              <strong>Your library is empty</strong>

              <span>Videos you upload will appear here.</span>
            </div>
          )}

          {/* Video list */}
          {videosQuery.isSuccess && videos.length > 0 && (
            <>
              <div className="my-videos-list">
                {videos.map((video) => (
                  <article className="my-video-row" key={video.video_id}>
                    {/* Thumbnail */}
                    <div className="my-video-icon">
                      {video.thumbnail_url ? (
                        <img src={video.thumbnail_url} alt={video.title} />
                      ) : (
                        <FileVideo2 size={21} />
                      )}
                    </div>

                    {/* Video information */}
                    <div className="my-video-details">
                      <strong>{video.title}</strong>

                      <span>
                        <strong>
                          {video.description || "No description provided"}
                        </strong>{" "}
                        {" · "}
                        {formatFileSize(video.size_bytes)}
                      </span>

                      <small>
                        <CalendarDays size={12} />
                        {formatUploadDate(video.created_at)}
                      </small>
                    </div>

                    {/* Video status and actions */}
                    <div className="my-video-meta">
                      <span className={`video-status status-${video.status}`}>
                        {video.status === "uploaded" ||
                        video.status === "processing"
                          ? "Processing"
                          : video.status === "failed"
                            ? "Processing failed"
                            : video.status === "ready"
                              ? "Ready"
                              : "Uploading"}
                      </span>

                      {/* Draft / Published */}
                      <span className="video-visibility">
                        {video.visibility === "private" ? (
                          <LockKeyhole size={12} />
                        ) : (
                          <Globe2 size={12} />
                        )}

                        {video.visibility === "private" ? "Draft" : "Published"}
                      </span>

                      {/* Publish / Move to Draft */}
                      {video.status === "ready" && (
                        <Button
                          size="small"
                          disabled={visibilityMutation.isPending}
                          onClick={() =>
                            visibilityMutation.mutate({
                              videoId: video.video_id,
                              visibility:
                                video.visibility === "private"
                                  ? "public"
                                  : "private",
                            })
                          }
                        >
                          {video.visibility === "private"
                            ? "Publish"
                            : "Move to Draft"}
                        </Button>
                      )}

                      {/* Retry failed processing */}
                      {video.status === "failed" && (
                        <Button
                          size="small"
                          startIcon={<RefreshCw size={14} />}
                          disabled={retryMutation.isPending}
                          onClick={() => retryMutation.mutate(video.video_id)}
                        >
                          Retry
                        </Button>
                      )}

                      {/* Delete video */}
                      {video.status !== "uploading" &&
                        video.status !== "processing" &&
                        video.status !== "uploaded" && (
                          <Button
                            size="small"
                            color="error"
                            startIcon={<Trash2 size={14} />}
                            onClick={() => {
                              setActionError("");
                              setSelectedVideo(video);
                            }}
                          >
                            Delete
                          </Button>
                        )}
                    </div>
                  </article>
                ))}
              </div>

              {/* Infinite scroll sentinel */}
              {videosQuery.hasNextPage && (
                <div
                  ref={loadMoreRef}
                  className="load-more-videos"
                  aria-live="polite"
                >
                  {videosQuery.isFetchingNextPage && (
                    <span>Loading more videos...</span>
                  )}
                </div>
              )}

              {/* Next-page error */}
              {videosQuery.isFetchNextPageError && (
                <div className="my-videos-state error">
                  Could not load more videos.
                  <Button size="small" onClick={() => void fetchNextPage()}>
                    Try again
                  </Button>
                </div>
              )}
            </>
          )}
        </section>

        {/* Profile editing */}
        <form className="profile-edit-form" onSubmit={saveProfile}>
          <label className="form-field">
            <span>Display name</span>

            <input
              value={name}
              onChange={(event) => {
                setName(event.target.value);
                setNotice("");
                setError("");
              }}
              required
              maxLength={80}
            />
          </label>

          {notice && (
            <p className="profile-success" role="status">
              {notice}
            </p>
          )}

          {error && (
            <p className="profile-error" role="alert">
              {error}
            </p>
          )}

          <div className="profile-actions">
            <Button
              type="submit"
              variant="contained"
              disabled={!hasNameChanged || !name.trim() || busy}
            >
              {busy ? "Saving..." : "Save Profile"}
            </Button>

            <Button
              type="button"
              color="inherit"
              onClick={handleSignOut}
              disabled={busy}
            >
              Sign out
            </Button>
          </div>
        </form>
      </div>

      {/* Delete confirmation dialog */}
      <Dialog
        open={Boolean(selectedVideo)}
        onClose={() => {
          if (!deleteMutation.isPending) {
            setSelectedVideo(null);
          }
        }}
      >
        <DialogTitle>Delete video?</DialogTitle>

        <DialogContent>
          This will permanently delete <strong>{selectedVideo?.title}</strong>{" "}
          and its stored video and thumbnail files.
          {actionError && (
            <p className="profile-error" role="alert">
              {actionError}
            </p>
          )}
        </DialogContent>

        <DialogActions>
          <Button
            onClick={() => {
              setSelectedVideo(null);
              setActionError("");
            }}
            disabled={deleteMutation.isPending}
          >
            Cancel
          </Button>

          <Button
            color="error"
            variant="contained"
            disabled={deleteMutation.isPending}
            onClick={() => {
              if (selectedVideo) {
                deleteMutation.mutate(selectedVideo.video_id);
              }
            }}
          >
            {deleteMutation.isPending ? "Deleting..." : "Delete"}
          </Button>
        </DialogActions>
      </Dialog>
    </section>
  );
}
