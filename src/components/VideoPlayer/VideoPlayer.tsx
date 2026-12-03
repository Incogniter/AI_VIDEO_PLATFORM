import { useCallback, useEffect, useRef, useState } from "react";
import Hls from "hls.js";
import { FileVideo } from "lucide-react";

import { getApiBaseUrl } from "../../config/api";
import { supabase } from "../../auth/supabase";
import { useAuth } from "../../auth/AuthProvider";

import { useSaveWatchProgress, useWatchProgress } from "../../hooks/useWatch";

import "./VideoPlayer.css";

type Props = {
  videoId: string;
  title: string;
  thumbnailUrl?: string | null;
  videoUrl?: string | null;
  visibility: "public" | "private";
};

export default function VideoPlayer({
  videoId,
  title,
  thumbnailUrl,
  videoUrl,
  visibility,
}: Props) {
  const { user } = useAuth();

  const videoRef = useRef<HTMLVideoElement>(null);
  const hlsRef = useRef<Hls | null>(null);

  const restoredRef = useRef(false);

  const lastSavedRef = useRef(0);
  const lastSavedCompletedRef = useRef(false);
  const saveInFlightRef = useRef(false);

  const saveProgress = useSaveWatchProgress(videoId);

  // Keep the latest mutation function available to event handlers.
  const saveProgressRef = useRef(saveProgress.mutateAsync);
  saveProgressRef.current = saveProgress.mutateAsync;

  const [orientation, setOrientation] = useState<
    "landscape" | "portrait" | "square"
  >("landscape");

  const [hasError, setHasError] = useState(false);

  const { data: progress } = useWatchProgress(videoId, Boolean(user));

  // =====================================================
  // RESET WHEN VIDEO CHANGES
  // =====================================================

  useEffect(() => {
    restoredRef.current = false;
    lastSavedRef.current = 0;
    lastSavedCompletedRef.current = false;
    saveInFlightRef.current = false;
  }, [videoId]);

  // =====================================================
  // RESTORE PLAYBACK POSITION
  // =====================================================

  useEffect(() => {
    const video = videoRef.current;

    if (!video || !user || !progress) {
      return;
    }

    if (restoredRef.current) {
      return;
    }

    const restorePosition = () => {
      if (restoredRef.current) {
        return;
      }

      // Completed videos always start from the beginning.
      if (progress.completed) {
        restoredRef.current = true;
        return;
      }

      const position = progress.position_seconds;
      const duration = video.duration;

      if (!Number.isFinite(position) || position <= 5) {
        restoredRef.current = true;
        return;
      }

      // HLS duration may not be available immediately.
      // Wait for durationchange or another metadata event.
      if (!Number.isFinite(duration) || duration <= 0) {
        return;
      }

      // Avoid seeking to the final few seconds.
      if (position >= duration - 5) {
        restoredRef.current = true;
        return;
      }

      try {
        video.currentTime = position;
        restoredRef.current = true;
      } catch (error) {
        console.error("Could not restore playback position:", error);
      }
    };

    video.addEventListener("loadedmetadata", restorePosition);
    video.addEventListener("durationchange", restorePosition);

    // Handle metadata that was loaded before the effect ran.
    restorePosition();

    return () => {
      video.removeEventListener("loadedmetadata", restorePosition);
      video.removeEventListener("durationchange", restorePosition);
    };
  }, [progress, user, videoId]);

  // =====================================================
  // SAVE PLAYBACK PROGRESS
  // =====================================================

  const saveCurrentProgress = useCallback(async () => {
    const video = videoRef.current;

    if (!user || !video || video.readyState < 1) {
      return;
    }

    if (saveInFlightRef.current) {
      return;
    }

    const position = video.currentTime;

    const duration = Number.isFinite(video.duration) ? video.duration : null;

    if (!Number.isFinite(position) || position < 1) {
      return;
    }

    const completed =
      duration !== null && duration > 0 && position >= duration - 5;

    const positionChanged = Math.abs(position - lastSavedRef.current) >= 5;

    const completionChanged = completed !== lastSavedCompletedRef.current;

    if (!positionChanged && !completionChanged) {
      return;
    }

    saveInFlightRef.current = true;

    try {
      await saveProgressRef.current({
        position_seconds: position,
        duration_seconds: duration,
        completed,
      });

      // Update only after the API successfully saves.
      lastSavedRef.current = position;
      lastSavedCompletedRef.current = completed;
    } catch (error) {
      console.error("Could not save playback progress:", error);
    } finally {
      saveInFlightRef.current = false;
    }
  }, [user]);

  useEffect(() => {
    if (!user) {
      return;
    }

    const video = videoRef.current;

    if (!video) {
      return;
    }

    const interval = window.setInterval(() => {
      void saveCurrentProgress();
    }, 15000);

    const handleVisibilityChange = () => {
      if (document.visibilityState === "hidden") {
        void saveCurrentProgress();
      }
    };

    video.addEventListener("pause", saveCurrentProgress);
    video.addEventListener("ended", saveCurrentProgress);
    video.addEventListener("seeking", saveCurrentProgress);

    document.addEventListener("visibilitychange", handleVisibilityChange);

    return () => {
      window.clearInterval(interval);

      // Save the last position before leaving this video.
      void saveCurrentProgress();

      video.removeEventListener("pause", saveCurrentProgress);
      video.removeEventListener("ended", saveCurrentProgress);
      video.removeEventListener("seeking", saveCurrentProgress);

      document.removeEventListener("visibilitychange", handleVisibilityChange);
    };
  }, [user, videoId, saveCurrentProgress]);

  // =====================================================
  // HLS PLAYBACK AND MP4 FALLBACK
  // =====================================================

  useEffect(() => {
    const video = videoRef.current;

    if (!video) {
      return;
    }

    let cancelled = false;
    let usingFallback = false;
    let usingNativeHls = false;

    setHasError(false);

    const destroyHls = () => {
      if (hlsRef.current) {
        hlsRef.current.destroy();
        hlsRef.current = null;
      }
    };

    const useMp4Fallback = () => {
      if (cancelled || usingFallback) {
        return;
      }

      usingFallback = true;
      usingNativeHls = false;

      destroyHls();

      if (!videoUrl) {
        setHasError(true);
        return;
      }

      video.src = videoUrl;
      video.load();
    };

    const handleVideoError = () => {
      if (cancelled) {
        return;
      }

      if (usingNativeHls) {
        useMp4Fallback();
        return;
      }

      if (usingFallback) {
        setHasError(true);
      }
    };

    video.addEventListener("error", handleVideoError);

    const initializePlayer = async () => {
      try {
        const apiBaseUrl = (await getApiBaseUrl()).replace(/\/+$/, "");

        if (cancelled) {
          return;
        }

        const hlsUrl =
          `${apiBaseUrl}/videos/` +
          `${encodeURIComponent(videoId)}/hls/master.m3u8`;

        let accessToken: string | null = null;

        if (supabase) {
          const { data, error } = await supabase.auth.getSession();

          if (!error) {
            accessToken = data.session?.access_token ?? null;
          }
        }

        if (cancelled) {
          return;
        }

        if (Hls.isSupported()) {
          const hls = new Hls({
            enableWorker: true,
            manifestLoadingMaxRetry: 1,
            levelLoadingMaxRetry: 1,
            fragLoadingMaxRetry: 2,

            xhrSetup: (xhr, requestUrl) => {
              if (!accessToken) {
                return;
              }

              try {
                const requestOrigin = new URL(requestUrl).origin;
                const apiOrigin = new URL(apiBaseUrl).origin;

                if (requestOrigin === apiOrigin) {
                  xhr.setRequestHeader(
                    "Authorization",
                    `Bearer ${accessToken}`,
                  );
                }
              } catch {
                // Do not attach tokens to unknown URLs.
              }
            },
          });

          hlsRef.current = hls;

          hls.on(Hls.Events.ERROR, (_event, data) => {
            if (!data.fatal || cancelled) {
              return;
            }

            console.error("HLS playback failed:", data.type, data.details);

            useMp4Fallback();
          });

          hls.on(Hls.Events.MANIFEST_PARSED, () => {
            if (!cancelled) {
              setHasError(false);
            }
          });

          hls.on(Hls.Events.MEDIA_ATTACHED, () => {
            if (!cancelled) {
              hls.loadSource(hlsUrl);
            }
          });

          hls.attachMedia(video);

          return;
        }

        const supportsNativeHls =
          video.canPlayType("application/vnd.apple.mpegurl") !== "";

        if (supportsNativeHls && visibility === "public") {
          usingNativeHls = true;
          video.src = hlsUrl;
          video.load();
          return;
        }

        useMp4Fallback();
      } catch (error) {
        console.error("Could not initialize HLS playback:", error);

        useMp4Fallback();
      }
    };

    void initializePlayer();

    return () => {
      cancelled = true;

      video.removeEventListener("error", handleVideoError);

      destroyHls();

      video.pause();
      video.removeAttribute("src");
      video.load();
    };
  }, [videoId, videoUrl, visibility]);

  // =====================================================
  // PLAYER ERROR STATE
  // =====================================================

  if (hasError) {
    return (
      <div className="watch-player watch-player-unavailable">
        <FileVideo size={38} />

        <strong>Unable to play this video</strong>

        <span>The video could not be loaded. Please try again.</span>
      </div>
    );
  }

  // =====================================================
  // PLAYER
  // =====================================================

  return (
    <div className={`watch-player watch-player-${orientation}`}>
      <video
        ref={videoRef}
        className="watch-player-video"
        controls
        playsInline
        preload="metadata"
        poster={thumbnailUrl || undefined}
        aria-label={title}
        onLoadedMetadata={(event) => {
          const { videoWidth, videoHeight } = event.currentTarget;

          if (videoWidth > videoHeight) {
            setOrientation("landscape");
          } else if (videoHeight > videoWidth) {
            setOrientation("portrait");
          } else {
            setOrientation("square");
          }
        }}
      />
    </div>
  );
}
