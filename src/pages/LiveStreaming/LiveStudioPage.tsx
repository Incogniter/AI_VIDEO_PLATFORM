import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Alert,
  Button,
  CircularProgress,
  MenuItem,
  TextField,
  Typography,
} from "@mui/material";
import { ArrowLeft, Radio, Share2, Video } from "lucide-react";

import { LiveKitRoom, VideoConference } from "@livekit/components-react";

import "@livekit/components-styles";

import {
  createLiveStream,
  startLiveStream,
  endLiveStream,
  type LiveKitTokenResponse,
  type LiveStreamVisibility,
} from "../../api/liveStreaming";

import "./LiveStreaming.css";

export default function LiveStudioPage() {
  const navigate = useNavigate();

  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [visibility, setVisibility] = useState<LiveStreamVisibility>("public");

  const [loading, setLoading] = useState(false);
  const [ending, setEnding] = useState(false);
  const endingRef = useRef(false);
  const [error, setError] = useState("");
  const [streamId, setStreamId] = useState<string | null>(null);

  const [liveKit, setLiveKit] = useState<LiveKitTokenResponse | null>(null);

  const [shareUrl, setShareUrl] = useState("");
  // Automatically end the broadcast when the host leaves Live Studio.
  useEffect(() => {
    if (!streamId || !liveKit) return;

    const activeStreamId = streamId;

    return () => {
      // Manual End Broadcast already handles this request.
      if (endingRef.current) return;

      endingRef.current = true;

      void endLiveStream(activeStreamId).catch((err) => {
        console.error(
          "Failed to automatically end broadcast after leaving Live Studio:",
          err,
        );
      });
    };
  }, [streamId, liveKit]);
  async function handleStartBroadcast() {
    if (!title.trim()) {
      setError("Please enter a stream title.");
      return;
    }

    try {
      setLoading(true);
      setError("");

      // Create stream metadata.
      const stream = await createLiveStream({
        title: title.trim(),
        description: description.trim(),
        visibility,
      });

      setStreamId(stream.id);

      // Start the stream and receive host token.
      const tokenResponse = await startLiveStream(stream.id);

      setLiveKit(tokenResponse);

      const url = stream.share_token
        ? `${window.location.origin}/live/unlisted/${stream.share_token}`
        : `${window.location.origin}/live/${stream.id}`;

      setShareUrl(url);
    } catch (err) {
      console.error("Unable to start live stream:", err);

      setError(
        err instanceof Error ? err.message : "Unable to start your broadcast.",
      );
    } finally {
      setLoading(false);
    }
  }

async function handleEndBroadcast() {
  if (!streamId || endingRef.current) return;

  try {
    endingRef.current = true;
    setEnding(true);
    setError("");

    await endLiveStream(streamId);

    setLiveKit(null);
    setStreamId(null);

    navigate("/");
  } catch (err) {
    endingRef.current = false;

    console.error("Unable to end broadcast:", err);

    setError(
      err instanceof Error ? err.message : "Unable to end the broadcast.",
    );
  } finally {
    setEnding(false);
  }
}

  async function copyShareLink() {
    if (!shareUrl) return;

    try {
      await navigator.clipboard.writeText(shareUrl);
    } catch {
      setError("Unable to copy the share link.");
    }
  }

  // -------------------------------------------------------
  // Live broadcasting interface
  // -------------------------------------------------------

  if (liveKit) {
    return (
      <div className="live-studio-page">
        <div className="live-studio-header">
          <div>
            <div className="live-status-indicator">
              <span />
              LIVE STUDIO
            </div>

            <Typography variant="h5">{title}</Typography>
          </div>

          <div className="live-studio-actions">
            <Button
              variant="outlined"
              startIcon={<Share2 size={16} />}
              onClick={copyShareLink}
            >
              Copy link
            </Button>

            <Button
              color="error"
              variant="contained"
              disabled={ending}
              onClick={handleEndBroadcast}
            >
              {ending ? "Ending..." : "End broadcast"}
            </Button>
          </div>
        </div>

        {error && <Alert severity="error">{error}</Alert>}

        <div className="live-room-container">
          <LiveKitRoom
            serverUrl={liveKit.livekit_url}
            token={liveKit.token}
            connect={true}
            video={true}
            audio={true}
            onError={(err) => {
              console.error("LiveKit connection error:", err);
              setError("Unable to connect to the live media server.");
            }}
            data-lk-theme="default"
          >
            <VideoConference />
          </LiveKitRoom>
        </div>

        <div className="live-share-panel">
          <Typography variant="subtitle2">Share your broadcast</Typography>

          <div className="live-share-url">
            <span>{shareUrl}</span>

            <Button onClick={copyShareLink}>Copy</Button>
          </div>
        </div>
      </div>
    );
  }

  // -------------------------------------------------------
  // Stream creation form
  // -------------------------------------------------------

  return (
    <div className="live-studio-page">
      <Button
        className="live-back-button"
        startIcon={<ArrowLeft size={17} />}
        onClick={() => navigate(-1)}
      >
        Back
      </Button>

      <div className="live-studio-intro">
        <div className="live-studio-icon">
          <Radio size={28} />
        </div>

        <Typography variant="h4">Go live on Streamline</Typography>

        <Typography color="text.secondary">
          Broadcast using your camera, microphone, or screen.
        </Typography>
      </div>

      <div className="live-create-layout">
        <div className="live-create-form">
          <Typography variant="h6">Stream details</Typography>

          <TextField
            fullWidth
            label="Stream title"
            placeholder="What are you streaming?"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            inputProps={{ maxLength: 120 }}
          />

          <TextField
            fullWidth
            multiline
            minRows={4}
            label="Description"
            placeholder="Tell viewers what this stream is about."
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            inputProps={{ maxLength: 2000 }}
          />

          <TextField
            select
            fullWidth
            label="Visibility"
            value={visibility}
            onChange={(event) =>
              setVisibility(event.target.value as LiveStreamVisibility)
            }
          >
            <MenuItem value="public">Public — visible to everyone</MenuItem>

            <MenuItem value="unlisted">
              Unlisted — accessible through a link
            </MenuItem>
          </TextField>

          {visibility === "unlisted" && (
            <Alert severity="info">
              Your stream will not appear in public discovery. Anyone with the
              share link can watch it.
            </Alert>
          )}

          {error && <Alert severity="error">{error}</Alert>}

          <Button
            variant="contained"
            size="large"
            fullWidth
            startIcon={
              loading ? (
                <CircularProgress size={18} color="inherit" />
              ) : (
                <Video size={18} />
              )
            }
            disabled={loading || !title.trim()}
            onClick={handleStartBroadcast}
          >
            {loading ? "Preparing broadcast..." : "Start live broadcast"}
          </Button>
        </div>

        <div className="live-create-info">
          <div className="live-preview-placeholder">
            <Video size={42} />

            <Typography variant="h6">Your live studio</Typography>

            <Typography color="text.secondary">
              Your camera and microphone controls will appear after connecting
              to LiveKit.
            </Typography>
          </div>

          <Typography variant="subtitle1">Before you go live</Typography>

          <ul>
            <li>Allow camera and microphone permissions.</li>
            <li>Check your internet connection.</li>
            <li>Choose whether the broadcast is public or unlisted.</li>
            <li>Share the link with your viewers.</li>
          </ul>
        </div>
      </div>
    </div>
  );
}
