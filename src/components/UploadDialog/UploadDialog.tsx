import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  LinearProgress,
} from "@mui/material";
import { FileVideo2, Upload, X } from "lucide-react";

import {
  cancelVideoUpload,
  uploadVideoDirectly,
  type VideoUploadSession,
  type VideoVisibility,
} from "../../api/videoUploads";

import {
  UPLOAD_LIMITS,
  USER_FACING_ERRORS,
  VIDEO_UPLOAD_ACCEPT,
  VIDEO_UPLOAD_FORMATS_LABEL,
} from "../../constants/app";

import "./UploadDialog.css";

type Props = {
  open: boolean;
  onClose: () => void;
};

export default function UploadDialog({ open, onClose }: Props) {
  const queryClient = useQueryClient();

  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [visibility, setVisibility] = useState<VideoVisibility>("private");

  const [uploadProgress, setUploadProgress] = useState(0);

  const [uploadSession, setUploadSession] = useState<VideoUploadSession | null>(
    null,
  );

  const [uploadHandle, setUploadHandle] = useState<{
    abort: () => Promise<void>;
  } | null>(null);

  const [isCancelling, setIsCancelling] = useState(false);

  const mutation = useMutation({
    mutationFn: uploadVideoDirectly,

    onSuccess: async () => {
      setUploadProgress(100);

      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: ["my-videos"],
        }),
        queryClient.invalidateQueries({
          queryKey: ["videos"],
        }),
      ]);

      setUploadSession(null);
      setUploadHandle(null);

      onClose();
    },

    onError: () => {
      setUploadHandle(null);
    },
  });

  // Reset dialog when closed
  useEffect(() => {
    if (!open) {
      setFile(null);
      setFileError("");
      setTitle("");
      setDescription("");
      setVisibility("private");
      setUploadProgress(0);
      setUploadSession(null);
      setUploadHandle(null);
      setIsCancelling(false);

      mutation.reset();
    }
  }, [open]);

  // Start upload
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (!file) return;

    if (file.size > UPLOAD_LIMITS.videoFileBytes) {
      setFileError(
        `Choose a video that is ${UPLOAD_LIMITS.videoFileMegabytes} MB or smaller.`,
      );
      setFile(null);
      return;
    }

    setFileError("");
    setUploadProgress(0);

    mutation.mutate({
      file,

      metadata: {
        title: title.trim(),
        description: description.trim(),
        filename: file.name,
        mime_type: file.type,
        size_bytes: file.size,
        visibility,
      },

      previousSession: uploadSession,

      onProgress: (percentage) => {
        setUploadProgress(percentage);
      },

      onSession: setUploadSession,

      onUploadCreated: setUploadHandle,

      onSessionCleared: () => {
        setUploadSession(null);
        setUploadHandle(null);
        setUploadProgress(0);
      },
    });
  }

  // Select video
  function selectFile(selectedFile?: File) {
    setFileError("");

    if (selectedFile && selectedFile.size > UPLOAD_LIMITS.videoFileBytes) {
      setFile(null);
      setUploadSession(null);
      setUploadProgress(0);

      setFileError(
        `This video is larger than the ${UPLOAD_LIMITS.videoFileMegabytes} MB upload limit.`,
      );

      return;
    }

    setFile(selectedFile ?? null);

    if (
      !selectedFile ||
      selectedFile.name !== file?.name ||
      selectedFile.size !== file?.size ||
      selectedFile.lastModified !== file?.lastModified
    ) {
      setUploadSession(null);
      setUploadProgress(0);
      mutation.reset();
    }
  }

  // Cancel upload
  async function handleCancelUpload() {
    if (isCancelling) return;

    setIsCancelling(true);

    try {
      if (uploadHandle) {
        await uploadHandle.abort();
      }

      if (uploadSession) {
        await cancelVideoUpload(uploadSession.video_id);
      }

      await queryClient.invalidateQueries({
        queryKey: ["my-videos"],
      });

      mutation.reset();

      setFile(null);
      setUploadSession(null);
      setUploadHandle(null);
      setUploadProgress(0);

      onClose();
    } catch (error) {
      console.error("Video cancellation failed:", error);

      setFileError("Could not cancel the upload completely. Please retry.");
    } finally {
      setIsCancelling(false);
    }
  }

  return (
    <Dialog
      className="upload-dialog"
      open={open}
      onClose={() => {
        if (isCancelling) return;

        if (mutation.isPending || uploadSession) {
          void handleCancelUpload();
        } else {
          onClose();
        }
      }}
      fullWidth
      maxWidth="sm"
    >
      <form onSubmit={submit}>
        {/* Dialog header */}
        <DialogTitle className="upload-dialog-title" id="upload-title">
          <span>
            <span className="eyebrow">YOUR STUDIO</span>
            <strong>Upload a video</strong>
          </span>

          <button
            type="button"
            className="icon-button"
            onClick={handleCancelUpload}
            disabled={isCancelling}
            aria-label="Cancel upload"
          >
            <X size={19} />
          </button>
        </DialogTitle>

        <DialogContent className="upload-dialog-content">
          {/* File picker */}
          <label
            className={`file-picker${file ? " has-file" : ""}`}
            htmlFor="video-file"
          >
            <input
              id="video-file"
              type="file"
              accept={VIDEO_UPLOAD_ACCEPT}
              required
              disabled={mutation.isPending}
              onChange={(event) => {
                const selectedFile = event.target.files?.[0];

                selectFile(selectedFile);

                if (
                  selectedFile &&
                  selectedFile.size > UPLOAD_LIMITS.videoFileBytes
                ) {
                  event.target.value = "";
                }
              }}
            />

            <span className="file-picker-icon">
              <FileVideo2 size={21} />
            </span>

            <strong
              className="file-picker-name"
              title={file?.name}
              aria-label={
                file
                  ? `Selected file: ${file.name}`
                  : "Choose a video to upload"
              }
            >
              {file ? file.name : "Choose a video to upload"}
            </strong>

            <small>
              {file
                ? `${(file.size / (1024 * 1024)).toFixed(1)} MB`
                : `${VIDEO_UPLOAD_FORMATS_LABEL} · up to ${UPLOAD_LIMITS.videoFileMegabytes} MB`}
            </small>

            <span className="file-picker-button">
              <Upload size={15} />
              Browse files
            </span>
          </label>

          {/* Video title */}
          <label className="form-field">
            <span>
              Video title <i>*</i>
            </span>

            <input
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              required
              maxLength={UPLOAD_LIMITS.title}
              disabled={Boolean(uploadSession)}
              placeholder="Give your video a clear title"
            />

            <small>
              {title.length}/{UPLOAD_LIMITS.title}
            </small>
          </label>

          {/* Description */}
          <label className="form-field">
            <span>
              Description <i>*</i>
            </span>

            <textarea
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              required
              maxLength={UPLOAD_LIMITS.description}
              disabled={Boolean(uploadSession)}
              rows={4}
              placeholder="What should viewers know about this video?"
            />

            <small>
              {description.length}/{UPLOAD_LIMITS.description}
            </small>
          </label>

          {/* Publishing visibility */}
          <label className="form-field">
            <span>Publishing</span>

            <select
              value={visibility}
              onChange={(event) =>
                setVisibility(event.target.value as VideoVisibility)
              }
              disabled={Boolean(uploadSession) || mutation.isPending}
            >
              <option value="private">Save as Draft</option>
              <option value="public">Publish</option>
            </select>

            <small>
              {visibility === "private"
                ? "Only you can see this video."
                : "This video will become publicly available after processing."}
            </small>
          </label>

          {/* File validation error */}
          {fileError && (
            <p className="upload-error" role="alert">
              {fileError}
            </p>
          )}

          <p className="upload-metadata-note">
            Videos can be up to {UPLOAD_LIMITS.videoFileMegabytes} MB. Upload
            date and duration are recorded during processing.
          </p>

          {/* LIVE UPLOAD PROGRESS */}
          {mutation.isPending && (
            <div
              className="upload-progress-panel"
              role="status"
              aria-live="polite"
            >
              <div className="upload-progress-heading">
                <strong>Uploading video</strong>

                <span>{uploadProgress}%</span>
              </div>

              <LinearProgress
                className="upload-progress-bar"
                variant="determinate"
                value={uploadProgress}
              />

              <small>Keep this window open until the upload finishes.</small>
            </div>
          )}

          {/* Upload error */}
          {mutation.isError && (
            <p className="upload-error" role="alert">
              {USER_FACING_ERRORS.upload}
            </p>
          )}
        </DialogContent>

        {/* Dialog actions */}
        <DialogActions className="upload-dialog-actions">
          <Button
            onClick={
              mutation.isPending || uploadSession ? handleCancelUpload : onClose
            }
            color="inherit"
            disabled={isCancelling}
          >
            {isCancelling ? "Cancelling…" : "Cancel"}
          </Button>

          <Button
            type="submit"
            variant="contained"
            startIcon={<Upload size={16} />}
            disabled={
              !file ||
              Boolean(fileError) ||
              !title.trim() ||
              !description.trim() ||
              mutation.isPending ||
              isCancelling
            }
          >
            {mutation.isPending ? "Uploading…" : "Upload video"}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}
