import { useEffect, useRef, useState } from "react";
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

  const [orientation, setOrientation] = useState<
    "landscape" | "portrait" | "square"
  >("landscape");

  const [hasError, setHasError] = useState(false);

  const { data: progress } = useWatchProgress(videoId, Boolean(user));

  const saveProgress = useSaveWatchProgress(videoId);

  // Restore playback position once metadata is available.
  useEffect(() => {
    const video = videoRef.current;

    if (!video || !user || !progress) return;

    if (restoredRef.current) return;

    const restorePosition = () => {
      if (restoredRef.current) return;

      const position = progress.position_seconds;

      if (
        !progress.completed &&
        position > 5 &&
        Number.isFinite(video.duration) &&
        position < video.duration - 5
      ) {
        video.currentTime = position;
      }

      restoredRef.current = true;
    };

    if (video.readyState >= 1) {
      restorePosition();
    } else {
      video.addEventListener("loadedmetadata", restorePosition, { once: true });
    }

    return () => {
      video.removeEventListener("loadedmetadata", restorePosition);
    };
  }, [progress, user]);

  // Reset restore state when navigating to another video.
  useEffect(() => {
    restoredRef.current = false;
    lastSavedRef.current = 0;
  }, [videoId]);

  // Save current playback progress.
  useEffect(() => {
    if (!user) return;

    const video = videoRef.current;

    if (!video) return;

    const save = () => {
      if (!Number.isFinite(video.currentTime)) return;

      const position = video.currentTime;
      const duration = Number.isFinite(video.duration) ? video.duration : null;

      if (position < 1) return;

      if (Math.abs(position - lastSavedRef.current) < 5) {
        return;
      }

      lastSavedRef.current = position;

      saveProgress.mutate({
        position_seconds: position,
        duration_seconds: duration,
        completed:
          duration !== null && duration > 0 && position >= duration - 5,
      });
    };

    const interval = window.setInterval(save, 15000);

    video.addEventListener("pause", save);
    video.addEventListener("ended", save);

    const handleVisibility = () => {
      if (document.visibilityState === "hidden") {
        save();
      }
    };

    document.addEventListener("visibilitychange", handleVisibility);

    return () => {
      window.clearInterval(interval);

      video.removeEventListener("pause", save);
      video.removeEventListener("ended", save);

      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [user, videoId]);

  // HLS playback and MP4 fallback.
  useEffect(() => {
    const video = videoRef.current;

    if (!video) return;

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
      if (cancelled || usingFallback) return;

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
      if (cancelled) return;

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

        if (cancelled) return;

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

        if (cancelled) return;

        if (Hls.isSupported()) {
          const hls = new Hls({
            enableWorker: true,
            manifestLoadingMaxRetry: 1,
            levelLoadingMaxRetry: 1,
            fragLoadingMaxRetry: 2,

            xhrSetup: (xhr, requestUrl) => {
              if (!accessToken) return;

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
            if (!data.fatal || cancelled) return;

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

  if (hasError) {
    return (
      <div className="watch-player watch-player-unavailable">
        <FileVideo size={38} />
        <strong>Unable to play this video</strong>
        <span>The video could not be loaded. Please try again.</span>
      </div>
    );
  }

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
