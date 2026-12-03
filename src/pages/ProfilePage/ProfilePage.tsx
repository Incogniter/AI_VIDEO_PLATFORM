import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ChangeEvent,
} from "react";
import {} from "react-router-dom";
import { getPublicProfile, getPublicProfileVideos } from "../../api/profiles";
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
  Camera,
  MessageCircle,
} from "lucide-react";

import { getCurrentBackendUser } from "../../api/auth";
import { useNavigate, useParams } from "react-router-dom";
import {
  deleteVideo,
  updateVideoVisibility,
  retryVideoProcessing,
  type VideoSummary,
} from "../../api/videos";

import { supabase } from "../../auth/supabase";

import { useAuth } from "../../auth/AuthProvider";
import { useAuthDialog } from "../../auth/AuthDialogProvider";

import {
  getDisplayName,
  getProfile,
  saveProfile as persistProfile,
  uploadProfileAvatar,
  deleteProfileAvatar,
} from "../../auth/profile";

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
  const { userId: publicUserId } = useParams<{ userId: string }>();

  const isPublicProfile = Boolean(publicUserId);
  // --------------------------------------------------
  // Profile state
  // --------------------------------------------------

  const [name, setName] = useState("");
  const [initialName, setInitialName] = useState("");

  const [bio, setBio] = useState("");
  const [initialBio, setInitialBio] = useState("");

  const [avatarUrl, setAvatarUrl] = useState<string | null>(null);

  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [avatarError, setAvatarError] = useState("");
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [avatarBusy, setAvatarBusy] = useState(false);
  const [profileLoading, setProfileLoading] = useState(false);

  // --------------------------------------------------
  // Video state
  // --------------------------------------------------

  const [selectedVideo, setSelectedVideo] = useState<VideoSummary | null>(null);

  const [actionError, setActionError] = useState("");

  const loadMoreRef = useRef<HTMLDivElement | null>(null);
  const isLoadingMoreRef = useRef(false);

  // --------------------------------------------------
  // My videos query
  // --------------------------------------------------

  const videosQuery = useMyVideos({
    enabled: Boolean(user) && !isAuthLoading && !isPublicProfile,
  });

  const videos = videosQuery.data?.pages.flatMap((page) => page.items) ?? [];

  const fetchNextPage = videosQuery.fetchNextPage;
  const hasNextPage = videosQuery.hasNextPage;
  const isFetching = videosQuery.isFetching;
  const isFetchingNextPage = videosQuery.isFetchingNextPage;
  const isFetchNextPageError = videosQuery.isFetchNextPageError;

  const isVideosLoading = videosQuery.isLoading;
  const isVideosError = videosQuery.isError;
  const isVideosSuccess = videosQuery.isSuccess;

  const refetchVideos = videosQuery.refetch;
  // --------------------------------------------------
  // Backend authentication status
  // --------------------------------------------------

  const backendUser = useQuery({
    queryKey: ["auth", "me", user?.id],

    queryFn: getCurrentBackendUser,

    enabled: Boolean(user) && !isAuthLoading,

    retry: false,
  });

  // --------------------------------------------------
  // Profile change detection
  // --------------------------------------------------

  const hasNameChanged = name.trim() !== initialName.trim();

  const hasBioChanged = bio.trim() !== initialBio.trim();

  const hasProfileChanged = hasNameChanged || hasBioChanged;

  // --------------------------------------------------
  // Load profile
  // --------------------------------------------------

  useEffect(() => {
    let active = true;

    async function loadUserProfile() {
      if (!user?.id) {
        setName("");
        setInitialName("");

        setBio("");
        setInitialBio("");

        setAvatarUrl(null);

        setProfileLoading(false);

        return;
      }

      setProfileLoading(true);

      setNotice("");
      setError("");
      setAvatarError("");

      const authDisplayName = getDisplayName(user);

      setName(authDisplayName);
      setInitialName(authDisplayName);

      try {
        const profile = await getProfile(user.id);

        if (!active) return;

        if (profile) {
          const profileName = profile.display_name?.trim() || authDisplayName;

          const profileBio = profile.bio ?? "";

          setName(profileName);
          setInitialName(profileName);

          setBio(profileBio);
          setInitialBio(profileBio);

          setAvatarUrl(profile.avatar_url ?? null);
        } else {
          setBio("");
          setInitialBio("");

          setAvatarUrl(null);
        }
      } catch {
        if (active) {
          setError(
            "Could not load your profile. Please refresh and try again.",
          );
        }
      } finally {
        if (active) {
          setProfileLoading(false);
        }
      }
    }

    void loadUserProfile();

    return () => {
      active = false;
    };
  }, [user]);

  // --------------------------------------------------
  // Delete video
  // --------------------------------------------------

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

  // --------------------------------------------------
  // Change Draft / Published status
  // --------------------------------------------------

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

  // --------------------------------------------------
  // Retry failed video processing
  // --------------------------------------------------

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

  // --------------------------------------------------
  // Save profile
  // --------------------------------------------------

  async function handleSaveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (!user || busy || profileLoading) return;

    const trimmedName = name.trim();
    const trimmedBio = bio.trim();

    if (!trimmedName) {
      setError("Display name cannot be empty.");
      return;
    }

    if (trimmedName.length > 80) {
      setError("Display name cannot exceed 80 characters.");
      return;
    }

    if (trimmedBio.length > 300) {
      setError("Bio cannot exceed 300 characters.");
      return;
    }

    setBusy(true);
    setNotice("");
    setError("");

    try {
      await updateDisplayName(trimmedName);

      await persistProfile({
        id: user.id,
        display_name: trimmedName,
        bio: trimmedBio,
      });

      setName(trimmedName);
      setInitialName(trimmedName);

      setBio(trimmedBio);
      setInitialBio(trimmedBio);

      await queryClient.invalidateQueries({
        queryKey: ["profile", user.id],
      });

      setNotice("Your profile has been updated.");
    } catch {
      setError(USER_FACING_ERRORS.profileUpdate);
    } finally {
      setBusy(false);
    }
  }

  // --------------------------------------------------
  // Upload / replace avatar
  // --------------------------------------------------

  async function handleAvatarUpload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];

    if (!file || !user || avatarBusy) return;

    setAvatarBusy(true);

    setAvatarError("");
    setNotice("");
    setError("");

    let uploadedAvatarUrl: string | null = null;

    try {
      if (!supabase) {
        throw new Error("Supabase is not configured.");
      }

      const previousAvatarUrl = avatarUrl;

      uploadedAvatarUrl = await uploadProfileAvatar(user.id, file);

      await persistProfile({
        id: user.id,
        display_name: name.trim() || getDisplayName(user),
        bio: bio.trim(),
      });

      const { error: updateError } = await supabase
        .from("profiles")
        .update({
          avatar_url: uploadedAvatarUrl,
        })
        .eq("id", user.id);

      if (updateError) {
        throw updateError;
      }

      setAvatarUrl(uploadedAvatarUrl);

      if (previousAvatarUrl) {
        try {
          await deleteProfileAvatar(previousAvatarUrl, user.id);
        } catch {
          console.warn("Could not remove the previous avatar.");
        }
      }

      await queryClient.invalidateQueries({
        queryKey: ["profile", user.id],
      });

      setNotice("Profile picture updated.");
    } catch (uploadError) {
      if (uploadedAvatarUrl) {
        try {
          await deleteProfileAvatar(uploadedAvatarUrl, user.id);
        } catch {
          console.warn("Could not clean up the failed avatar upload.");
        }
      }

      console.error("Avatar upload failed:", uploadError);

      setAvatarError(
        "Could not upload your profile picture. Please try again.",
      );
    } finally {
      setAvatarBusy(false);
      event.target.value = "";
    }
  }

  // --------------------------------------------------
  // Remove avatar
  // --------------------------------------------------

  async function handleRemoveAvatar() {
    if (!user || !avatarUrl || avatarBusy) return;

    setAvatarBusy(true);

    setAvatarError("");
    setNotice("");

    try {
      if (!supabase) {
        throw new Error("Supabase is not configured.");
      }

      const previousAvatarUrl = avatarUrl;

      const { error: updateError } = await supabase
        .from("profiles")
        .update({
          avatar_url: null,
        })
        .eq("id", user.id);

      if (updateError) {
        throw updateError;
      }

      setAvatarUrl(null);

      try {
        await deleteProfileAvatar(previousAvatarUrl, user.id);
      } catch {
        console.warn("Could not remove the previous avatar file.");
      }

      await queryClient.invalidateQueries({
        queryKey: ["profile", user.id],
      });

      setNotice(
        "Profile picture removed. Your Google photo will be used if available.",
      );
    } catch (removeError) {
      console.error("Avatar removal failed:", removeError);

      setAvatarError(
        "Could not remove your profile picture. Please try again.",
      );
    } finally {
      setAvatarBusy(false);
    }
  }

  // --------------------------------------------------
  // Sign out
  // --------------------------------------------------

  async function handleSignOut() {
    if (busy) return;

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

  // --------------------------------------------------
  // File size formatter
  // --------------------------------------------------

  function formatFileSize(bytes: number | null) {
    if (bytes == null) {
      return "Size unavailable";
    }

    if (bytes < 1024 * 1024) {
      return `${(bytes / 1024).toFixed(0)} KB`;
    }

    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  // --------------------------------------------------
  // Upload date formatter
  // --------------------------------------------------

  function formatUploadDate(value: string) {
    const date = new Date(value);

    if (Number.isNaN(date.getTime())) {
      return "Date unavailable";
    }

    return new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
    }).format(date);
  }

  // --------------------------------------------------
  // Infinite scrolling
  // --------------------------------------------------

  useEffect(() => {
    const sentinel = loadMoreRef.current;

    if (!sentinel || !hasNextPage || isFetching || isFetchNextPageError) {
      return;
    }

    const observer = new IntersectionObserver(
      async ([entry]) => {
        if (
          !entry.isIntersecting ||
          isLoadingMoreRef.current ||
          !hasNextPage ||
          isFetching
        ) {
          return;
        }

        isLoadingMoreRef.current = true;

        try {
          await fetchNextPage({
            cancelRefetch: false,
          });
        } catch (error) {
          console.error("Failed to load more videos:", error);
        } finally {
          isLoadingMoreRef.current = false;
        }
      },
      {
        root: null,
        rootMargin: "300px",
        threshold: 0,
      },
    );

    observer.observe(sentinel);

    return () => {
      observer.disconnect();
    };
  }, [hasNextPage, isFetching, isFetchNextPageError, fetchNextPage]);
  // --------------------------------------------------
  // Authentication loading
  // --------------------------------------------------

  if (isAuthLoading) {
    return <PageSkeleton />;
  }
  if (isPublicProfile && publicUserId) {
    return <PublicProfileView userId={publicUserId} />;
  }
  // --------------------------------------------------
  // Guest profile
  // --------------------------------------------------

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

  // --------------------------------------------------
  // Main profile page
  // --------------------------------------------------

  return (
    <section className="profile-page">
      <p className="eyebrow">ACCOUNT SETTINGS</p>

      <h1>Your profile</h1>

      <p className="profile-subtitle">
        Manage your profile picture, display name and bio. Your Google profile
        photo is used automatically when you have not uploaded a custom picture.
      </p>

      <div className="profile-card">
        {/* Profile avatar editor */}

        <div className="profile-avatar-editor">
          <UserAvatar
            user={user}
            name={name || getDisplayName(user)}
            avatarUrl={avatarUrl}
            size="large"
          />

          <div className="profile-avatar-actions">
            <label
              className={`avatar-upload-button ${
                avatarBusy ? "is-disabled" : ""
              }`}
            >
              <Camera size={15} />

              {avatarBusy ? "Uploading..." : "Change photo"}

              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                hidden
                disabled={avatarBusy}
                onChange={handleAvatarUpload}
              />
            </label>

            {avatarUrl && (
              <Button
                size="small"
                color="error"
                disabled={avatarBusy}
                onClick={handleRemoveAvatar}
              >
                Remove
              </Button>
            )}
          </div>
        </div>

        {avatarError && (
          <p className="profile-error" role="alert">
            {avatarError}
          </p>
        )}

        {/* Profile identity */}

        <div className="profile-identity">
          <strong>{name || getDisplayName(user)}</strong>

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

          {isVideosLoading && (
            <div className="my-videos-state">Loading your videos...</div>
          )}

          {/* Initial loading error */}

          {isVideosError && !isFetchNextPageError && (
            <div className="my-videos-state error">
              <span>Could not load your videos.</span>

              <Button size="small" onClick={() => void refetchVideos()}>
                Try again
              </Button>
            </div>
          )}

          {/* Empty library */}

          {isVideosSuccess && videos.length === 0 && (
            <div className="my-videos-empty">
              <FileVideo2 size={26} />

              <strong>Your library is empty</strong>

              <span>Videos you upload will appear here.</span>
            </div>
          )}

          {/* Video list */}

          {isVideosSuccess && videos.length > 0 && (
            <>
            <div className="profile-library-scroll">

              <div className="my-videos-list">
                {videos.map((video) => (
                  <article className="my-video-row" key={video.video_id}>
                    {/* Thumbnail */}

                    {/* Thumbnail */}

                    <button
                      type="button"
                      className={`my-video-icon ${
                        video.status === "ready" ? "is-clickable" : ""
                      }`}
                      disabled={video.status !== "ready"}
                      onClick={() => navigate(`/watch/${video.video_id}`)}
                      aria-label={`Watch ${video.title}`}
                    >
                      {video.thumbnail_url ? (
                        <img src={video.thumbnail_url} alt="" />
                      ) : (
                        <FileVideo2 size={21} />
                      )}
                    </button>

                    {/* Video information */}

                    <div className="my-video-details">
                      <button
                        type="button"
                        className="my-video-title-button"
                        disabled={video.status !== "ready"}
                        onClick={() => navigate(`/watch/${video.video_id}`)}
                      >
                        {video.title}
                      </button>
                      <span>
                        <strong>
                          {video.description || "No description provided"}
                        </strong>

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
                </div>
              {/* Infinite scroll sentinel */}

              {hasNextPage && (
                <div
                  ref={loadMoreRef}
                  className="load-more-videos"
                  aria-live="polite"
                >
                  {isFetchingNextPage && <span>Loading more videos...</span>}
                </div>
              )}

              {/* Next-page error */}

              {isFetchNextPageError && (
                <div className="my-videos-state error">
                  <span>Could not load more videos.</span>

                  <Button
                    size="small"
                    disabled={isFetchingNextPage}
                    onClick={() =>
                      void fetchNextPage({
                        cancelRefetch: false,
                      })
                    }
                  >
                    Try again
                  </Button>
                </div>
              )}
            </>
          )}
        </section>

        {/* Profile editing */}

        <form className="profile-edit-form" onSubmit={handleSaveProfile}>
          <label className="form-field">
            <span>Display name</span>

            <input
              value={name}
              onChange={(event) => {
                setName(event.target.value);
                setNotice("");
                setError("");
              }}
              placeholder="Enter your display name"
              required
              maxLength={80}
              disabled={profileLoading}
            />
          </label>

          <label className="form-field">
            <span>About you</span>

            <textarea
              value={bio}
              onChange={(event) => {
                setBio(event.target.value);
                setNotice("");
                setError("");
              }}
              placeholder="Tell people a little about yourself..."
              maxLength={300}
              rows={4}
              disabled={profileLoading}
            />

            <small className="bio-character-count">{bio.length}/300</small>
          </label>

          {profileLoading && (
            <p className="profile-subtitle">Loading profile...</p>
          )}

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
              disabled={
                !hasProfileChanged || !name.trim() || busy || profileLoading
              }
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
function PublicProfileView({ userId }: { userId: string }) {
  const navigate = useNavigate();

  const profileQuery = useQuery({
    queryKey: ["public-profile", userId],
    queryFn: () => getPublicProfile(userId),
    staleTime: 60_000,
    retry: false,
  });

  const videosQuery = useQuery({
    queryKey: ["public-profile-videos", userId],
    queryFn: () => getPublicProfileVideos(userId, 50, 0),
    staleTime: 60_000,
    retry: false,
  });

  if (profileQuery.isLoading) {
    return <PageSkeleton />;
  }

  if (profileQuery.isError || !profileQuery.data) {
    return (
      <section className="profile-page">
        <p className="eyebrow">CREATOR</p>
        <h1>Profile unavailable</h1>
        <p className="profile-subtitle">This profile could not be found.</p>
      </section>
    );
  }

  const profile = profileQuery.data;
  const videos = videosQuery.data?.items ?? [];

  return (
    <section className="profile-page is-public-profile">
      <p className="eyebrow">CREATOR PROFILE</p>
      <h1>{profile.display_name}</h1>

      <div className="profile-card">
        <div className="profile-avatar-editor">
          <UserAvatar
            user={null}
            name={profile.display_name}
            avatarUrl={profile.avatar_url}
            size="large"
          />

          <div className="public-profile-actions">
            <strong>{profile.display_name}</strong>

            <Button
              variant="contained"
              startIcon={<MessageCircle size={16} />}
              onClick={() =>
                navigate(`/inbox?user=${encodeURIComponent(userId)}`)
              }
            >
              Text
            </Button>
          </div>
        </div>

        <div className="public-profile-bio">
          <span>About you</span>
          <p>{profile.bio || "No introduction added yet."}</p>
        </div>

        <section className="my-videos-section">
          <div className="my-videos-heading">
            <div>
              <p className="eyebrow">LIBRARY</p>
              <h2>Published videos</h2>
            </div>

            <span>{videosQuery.data?.total ?? 0} videos</span>
          </div>

          {videosQuery.isLoading && (
            <div className="my-videos-state">Loading published videos...</div>
          )}

          {videosQuery.isError && (
            <div className="my-videos-state error">
              Could not load published videos.
            </div>
          )}

          {videosQuery.isSuccess && videos.length === 0 && (
            <div className="my-videos-empty">
              <FileVideo2 size={26} />
              <strong>No published videos yet</strong>
              <span>Published videos will appear here.</span>
            </div>
          )}

          {videos.length > 0 && (
            <div className="public-library-scroll">
              <div className="profile-library-scroll">

              <div className="my-videos-list">
                {videos.map((video) => (
                  <article className="my-video-row" key={video.video_id}>
                    <button
                      type="button"
                      className="my-video-icon is-clickable"
                      onClick={() => navigate(`/watch/${video.video_id}`)}
                      aria-label={`Watch ${video.title}`}
                    >
                      {video.thumbnail_url ? (
                        <img src={video.thumbnail_url} alt="" />
                      ) : (
                        <FileVideo2 size={21} />
                      )}
                    </button>

                    <div className="my-video-details">
                      <button
                        type="button"
                        className="my-video-title-button"
                        onClick={() => navigate(`/watch/${video.video_id}`)}
                      >
                        {video.title}
                      </button>

                      <span>
                        {video.description || "No description provided"}
                      </span>

                      <small>
                        <CalendarDays size={12} />
                        {new Intl.DateTimeFormat(undefined, {
                          dateStyle: "medium",
                        }).format(new Date(video.created_at))}
                      </small>
                    </div>

                    <div className="my-video-meta">
                      <span className="video-status status-ready">Ready</span>
                      <span className="video-visibility">
                        <Globe2 size={12} />
                        Published
                      </span>
                    </div>
                  </article>
                ))}
              </div>
              </div>
            </div>
          )}
        </section>
      </div>
    </section>
  );
}