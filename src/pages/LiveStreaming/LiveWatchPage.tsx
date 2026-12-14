import { useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { Alert, Button, CircularProgress, Typography } from "@mui/material";
import { ArrowLeft, Radio } from "lucide-react";

import { LiveKitRoom, VideoConference } from "@livekit/components-react";

import "@livekit/components-styles";

import {
  getLiveStream,
  getLiveStreamToken,
  resolveUnlistedStream,
  type LiveKitTokenResponse,
  type LiveStream,
} from "../../api/liveStreaming";

import "./LiveStreaming.css";

export default function LiveWatchPage() {
  const { streamId, shareToken } = useParams();
  const navigate = useNavigate();

  const [stream, setStream] = useState<LiveStream | null>(null);

  const [liveKit, setLiveKit] = useState<LiveKitTokenResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;

    async function connectToStream() {
      try {
        setLoading(true);
        setError("");

        let streamData: LiveStream;

        if (shareToken) {
          streamData = await resolveUnlistedStream(shareToken);
        } else if (streamId) {
          streamData = await getLiveStream(streamId);
        } else {
          throw new Error("Invalid live stream link.");
        }

        if (!active) return;

        setStream(streamData);

        const token = await getLiveStreamToken(streamData.id, shareToken);

        if (!active) return;

        setLiveKit(token);
      } catch (err) {
        console.error("Unable to join live stream:", err);

        if (active) {
          setError(
            err instanceof Error
              ? err.message
              : "Unable to join this live stream.",
          );
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }

    void connectToStream();

    return () => {
      active = false;
    };
  }, [streamId, shareToken]);

  if (loading) {
    return (
      <div className="live-loading">
        <CircularProgress />

        <Typography>Connecting to live stream...</Typography>
      </div>
    );
  }

  if (error || !stream || !liveKit) {
    return (
      <div className="live-error-page">
        <Radio size={38} />

        <Typography variant="h5">Unable to watch this stream</Typography>

        <Alert severity="error">
          {error || "This live stream is unavailable."}
        </Alert>

        <Button variant="contained" onClick={() => navigate("/")}>
          Back to Streamline
        </Button>
      </div>
    );
  }

  return (
    <div className="live-watch-page">
      <div className="live-watch-header">
        <Button
          startIcon={<ArrowLeft size={17} />}
          onClick={() => navigate(-1)}
        >
          Back
        </Button>

        <div className="live-watch-status">
          <span />
          LIVE
        </div>
      </div>

      <div className="live-watch-content">
        <div className="live-watch-player">
          <LiveKitRoom
            serverUrl={liveKit.livekit_url}
            token={liveKit.token}
            connect={true}
            video={false}
            audio={false}
            onError={(err) => {
              console.error("Live viewer connection failed:", err);
              setError("Connection to the broadcast was interrupted.");
            }}
            data-lk-theme="default"
          >
            <VideoConference />
          </LiveKitRoom>
        </div>

        <div className="live-watch-details">
          <div>
            <div className="live-status-indicator">
              <span />
              LIVE NOW
            </div>

            <Typography variant="h5">{stream.title}</Typography>

            {stream.description && (
              <Typography color="text.secondary">
                {stream.description}
              </Typography>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
