import { useEffect, useRef, useState } from "react";
import Hls from "hls.js";
import { FileVideo } from "lucide-react";

import { getApiBaseUrl } from "../../config/api";
import { supabase } from "../../auth/supabase";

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
  const videoRef = useRef<HTMLVideoElement>(null);
  const hlsRef = useRef<Hls | null>(null);
  const [orientation, setOrientation] = useState<
    "landscape" | "portrait" | "square"
  >("landscape");
  const [hasError, setHasError] = useState(false);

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

      // If native HLS fails, try the existing MP4 URL.
      if (usingNativeHls) {
        useMp4Fallback();
        return;
      }

      // If MP4 fallback also fails, show the error state.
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

        // HLS.js playback for browsers supporting Media Source Extensions.
        if (Hls.isSupported()) {
          const hls = new Hls({
            enableWorker: true,

            manifestLoadingMaxRetry: 1,
            levelLoadingMaxRetry: 1,
            fragLoadingMaxRetry: 2,

            // Attach Bearer token only to our FastAPI requests.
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
                // Never attach credentials to unknown URLs.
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

        // Native HLS support, primarily Safari.
        const supportsNativeHls =
          video.canPlayType("application/vnd.apple.mpegurl") !== "";

        // Native playback cannot attach our Bearer token.
        // Use it only for public videos.
        if (supportsNativeHls && visibility === "public") {
          usingNativeHls = true;

          video.src = hlsUrl;
          video.load();

          return;
        }

        // Private Safari and unsupported browsers use MP4.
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
)
}