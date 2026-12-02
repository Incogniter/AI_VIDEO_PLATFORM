import { useEffect, useRef, useState, type FormEvent } from "react";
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
  UploadCancelledError,
  type VideoUploadSession,
  type VideoVisibility,
} from "../../api/videoUploads";

import { ApiError } from "../../api/client";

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

type TusUploadHandle = {
  abort: () => Promise<void>;
};

export default function UploadDialog({ open, onClose }: Props) {
  const queryClient = useQueryClient();

  // Form state
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [visibility, setVisibility] = useState<VideoVisibility>("private");

  // Upload state
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadSession, setUploadSession] = useState<VideoUploadSession | null>(
    null,
  );

  const [isCancelling, setIsCancelling] = useState(false);

  // Keep cancellation and upload references outside React render state.
  const abortControllerRef = useRef<AbortController | null>(null);
  const activeUploadPromiseRef = useRef<Promise<unknown> | null>(null);
  const uploadHandleRef = useRef<TusUploadHandle | null>(null);
  const uploadSessionRef = useRef<VideoUploadSession | null>(null);
  const isCancellingRef = useRef(false);

  const mutation = useMutation({
    mutationFn: uploadVideoDirectly,

    onSuccess: async () => {
      // Completion may win the race against cancellation.
      // Do not close or reset the dialog while cancellation is running.
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: ["my-videos"],
        }),
        queryClient.invalidateQueries({
          queryKey: ["videos"],
        }),
      ]);

      if (isCancellingRef.current) {
        return;
      }

      setUploadProgress(100);

      setUploadSession(null);
      uploadSessionRef.current = null;

      uploadHandleRef.current = null;
      abortControllerRef.current = null;

      onClose();
    },

    onError: (error) => {
      uploadHandleRef.current = null;

      if (error instanceof UploadCancelledError) {
        return;
      }

      console.error("[UploadDialog] Upload failed:", error);
    },
  });

  function updateUploadSession(session: VideoUploadSession) {
    uploadSessionRef.current = session;
    setUploadSession(session);
  }

  function updateUploadHandle(handle: TusUploadHandle) {
    uploadHandleRef.current = handle;
  }

  function clearUploadSession() {
    uploadSessionRef.current = null;
    uploadHandleRef.current = null;

    setUploadSession(null);
    setUploadProgress(0);
  }

  // Reset dialog when closed.
  useEffect(() => {
    if (open) return;

    // Avoid resetting an upload while cancellation is still running.
    if (isCancellingRef.current) return;

    setFile(null);
    setFileError("");
    setTitle("");
    setDescription("");
    setVisibility("private");

    setUploadProgress(0);
    setUploadSession(null);
    setIsCancelling(false);

    uploadSessionRef.current = null;
    uploadHandleRef.current = null;
    abortControllerRef.current = null;
    activeUploadPromiseRef.current = null;

    mutation.reset();
  }, [open]);

  // Start upload.
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (!file || mutation.isPending || isCancellingRef.current) {
      return;
    }

    if (file.size > UPLOAD_LIMITS.videoFileBytes) {
      setFileError(
        `Choose a video that is ${UPLOAD_LIMITS.videoFileMegabytes} MB or smaller.`,
      );

      setFile(null);
      return;
    }

    setFileError("");
    setUploadProgress(0);

    const abortController = new AbortController();

    abortControllerRef.current = abortController;

    const uploadPromise = mutation.mutateAsync({
      file,

      metadata: {
        title: title.trim(),
        description: description.trim(),
        filename: file.name,
        mime_type: file.type,
        size_bytes: file.size,
        visibility,
      },

      previousSession: uploadSessionRef.current,

      signal: abortController.signal,

      onProgress: (percentage) => {
        if (abortController.signal.aborted) return;

        setUploadProgress(percentage);
      },

      onSession: updateUploadSession,

      onUploadCreated: updateUploadHandle,

      onSessionCleared: clearUploadSession,
    });

    activeUploadPromiseRef.current = uploadPromise;

    void uploadPromise
      .catch((error) => {
        if (error instanceof UploadCancelledError) {
          console.info("[UploadDialog] Upload cancellation completed.");
          return;
        }

        console.error("[UploadDialog] Upload operation failed:", error);
      })
      .finally(() => {
        if (activeUploadPromiseRef.current === uploadPromise) {
          activeUploadPromiseRef.current = null;
        }

        if (abortControllerRef.current === abortController) {
          abortControllerRef.current = null;
        }

        uploadHandleRef.current = null;
      });
  }

  // Select video.
  function selectFile(selectedFile?: File) {
    setFileError("");

    if (selectedFile && selectedFile.size > UPLOAD_LIMITS.videoFileBytes) {
      setFile(null);
      clearUploadSession();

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
      clearUploadSession();
      mutation.reset();
    }
  }

  // Cancel upload.
  async function handleCancelUpload() {
    if (isCancellingRef.current) return;

    isCancellingRef.current = true;
    setIsCancelling(true);
    setFileError("");

    try {
      const abortController = abortControllerRef.current;
      const activeUploadPromise = activeUploadPromiseRef.current;
      const activeUploadHandle = uploadHandleRef.current;

      // 1. Signal cancellation to uploadVideoDirectly.
      // This also handles cancellation while initiation is pending.
      if (abortController && !abortController.signal.aborted) {
        abortController.abort();
      }

      // 2. Abort the active TUS upload if it has been created.
      if (activeUploadHandle) {
        try {
          await activeUploadHandle.abort();
        } catch (error) {
          console.warn("[UploadDialog] TUS abort encountered an error:", error);
        }
      }

      // 3. Wait for uploadVideoDirectly to finish backend cleanup.
      if (activeUploadPromise) {
        try {
          await activeUploadPromise;
        } catch (error) {
          if (!(error instanceof UploadCancelledError)) {
            console.warn("[UploadDialog] Upload stopped with an error:", error);
          }
        }
      }

      // 4. If a session remains, make one final cancellation attempt.
      const remainingSession = uploadSessionRef.current;

      if (remainingSession) {
        try {
          await cancelVideoUpload(remainingSession.video_id);

          console.info(
            "[UploadDialog] Remaining session cancelled:",
            remainingSession.video_id,
          );
        } catch (error) {
          console.warn(
            "[UploadDialog] Final session cleanup attempt failed:",
            error,
          );

          // Completion may have won the race. A 409 means the backend
          // no longer considers this an active upload.
          if (error instanceof ApiError && error.status === 409) {
            setFileError(
              "Upload completed and processing has started. You can track its status in My Videos.",
            );

            setUploadSession(null);
            uploadSessionRef.current = null;
            uploadHandleRef.current = null;

            await Promise.all([
              queryClient.invalidateQueries({
                queryKey: ["my-videos"],
              }),
              queryClient.invalidateQueries({
                queryKey: ["videos"],
              }),
            ]);

            return;
          }

          if (error instanceof ApiError && error.status === 404) {
            // The backend session was already removed.
            clearUploadSession();
          } else {
            setFileError(
              "Could not confirm cancellation. Refresh your videos to check the upload status.",
            );

            await Promise.all([
              queryClient.invalidateQueries({
                queryKey: ["my-videos"],
              }),
              queryClient.invalidateQueries({
                queryKey: ["videos"],
              }),
            ]);

            return;
          }
        }
      }

      // 5. Refresh video data.
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: ["my-videos"],
        }),
        queryClient.invalidateQueries({
          queryKey: ["videos"],
        }),
      ]);

      // 6. Reset upload state.
      mutation.reset();

      setFile(null);
      setFileError("");
      setUploadProgress(0);

      setUploadSession(null);

      uploadSessionRef.current = null;
      uploadHandleRef.current = null;
      abortControllerRef.current = null;
      activeUploadPromiseRef.current = null;

      onClose();
    } catch (error) {
      console.error("[UploadDialog] Video cancellation failed:", error);

      setFileError("Could not cancel the upload completely. Please retry.");
    } finally {
      isCancellingRef.current = false;
      setIsCancelling(false);
    }
  }

  function handleDialogClose() {
    if (isCancellingRef.current) return;

    if (mutation.isPending || uploadSessionRef.current) {
      void handleCancelUpload();
      return;
    }

    onClose();
  }

  const uploadInProgress = mutation.isPending || Boolean(uploadSession);

  return (
    <Dialog
      className="upload-dialog"
      open={open}
      onClose={handleDialogClose}
      fullWidth
      maxWidth="sm"
      disableEscapeKeyDown={isCancelling}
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
              disabled={mutation.isPending || isCancelling}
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
              disabled={Boolean(uploadSession) || mutation.isPending}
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
              disabled={Boolean(uploadSession) || mutation.isPending}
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

          {/* File validation and cancellation errors */}
          {fileError && (
            <p className="upload-error" role="alert">
              {fileError}
            </p>
          )}

          <p className="upload-metadata-note">
            Videos can be up to {UPLOAD_LIMITS.videoFileMegabytes} MB. Upload
            date and duration are recorded during processing.
          </p>

          {/* Live upload progress */}
          {mutation.isPending && (
            <div
              className="upload-progress-panel"
              role="status"
              aria-live="polite"
            >
              <div className="upload-progress-heading">
                <strong>
                  {isCancelling ? "Cancelling upload" : "Uploading video"}
                </strong>

                <span>{uploadProgress}%</span>
              </div>

              <LinearProgress
                className="upload-progress-bar"
                variant="determinate"
                value={uploadProgress}
              />

              <small>
                {isCancelling
                  ? "Stopping the transfer and cleaning up the upload session…"
                  : "Keep this window open until the upload finishes."}
              </small>
            </div>
          )}

          {/* Upload error */}
          {mutation.isError &&
            !(mutation.error instanceof UploadCancelledError) && (
              <p className="upload-error" role="alert">
                {USER_FACING_ERRORS.upload}
              </p>
            )}
        </DialogContent>

        {/* Dialog actions */}
        <DialogActions className="upload-dialog-actions">
          <Button
            onClick={uploadInProgress ? handleCancelUpload : onClose}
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
