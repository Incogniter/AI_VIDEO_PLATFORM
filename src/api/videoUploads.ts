import { Upload as TusUpload } from "tus-js-client";
import { ApiError, apiClient } from "./client";

import {
  API_ROUTES,
  VIDEO_UPLOAD_CHUNK_BYTES,
  VIDEO_UPLOAD_RETRY_DELAYS_MS,
} from "../constants/app";

import {
  supabase,
  SUPABASE_PUBLISHABLE_KEY,
  SUPABASE_STORAGE_URL,
} from "../auth/supabase";

export type VideoVisibility = "public" | "private";

export type VideoUploadSession = {
  video_id: string;
  bucket_name: string;
  storage_path: string;
  mime_type: string;
  chunk_size: number;
};

type VideoUploadMetadata = {
  title: string;
  description: string;
  filename: string;
  mime_type: string;
  size_bytes: number;
  visibility: VideoVisibility;
};

type TusUploadHandle = {
  abort: () => Promise<void>;
};

type UploadOptions = {
  file: File;
  metadata: VideoUploadMetadata;
  previousSession: VideoUploadSession | null;
  signal?: AbortSignal;
  onProgress: (percentage: number) => void;
  onSession: (session: VideoUploadSession) => void;
  onUploadCreated: (handle: TusUploadHandle) => void;
  onSessionCleared: () => void;
};

export class UploadCancelledError extends Error {
  constructor() {
    super("Upload cancelled by user.");
    this.name = "UploadCancelledError";
  }
}

async function initiateVideoUpload(
  metadata: VideoUploadMetadata,
): Promise<VideoUploadSession> {
  const response = await apiClient.post<VideoUploadSession>(
    API_ROUTES.videoUploadInitiate,
    metadata,
  );

  return response.data;
}

export async function cancelVideoUpload(videoId: string) {
  const response = await apiClient.delete<{
    video_id: string;
    status: "cancelled";
  }>(API_ROUTES.videoUploadCancel(videoId));

  return response.data;
}

async function completeVideoUpload(videoId: string) {
  const response = await apiClient.post<{
    video_id: string;
    status: "uploaded";
  }>(API_ROUTES.videoUploadComplete(videoId));

  return response.data;
}

/**
 * Attempts backend cleanup without replacing the original upload error.
 */
async function cleanupUploadSession(
  videoId: string,
  onSessionCleared: () => void,
): Promise<void> {
  try {
    await cancelVideoUpload(videoId);
    onSessionCleared();

    console.info("[Upload] Backend upload session cleaned up:", videoId);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      onSessionCleared();
      return;
    }

    // A 409 can mean the upload has already moved out of the
    // "uploading" state. Do not hide the original upload result.
    console.error(
      "[Upload] Could not clean up backend upload session:",
      videoId,
      error,
    );
  }
}

async function uploadWithTus(
  file: File,
  session: VideoUploadSession,
  accessToken: string,
  onProgress: (percentage: number) => void,
  onUploadCreated: (handle: TusUploadHandle) => void,
  signal?: AbortSignal,
): Promise<void> {
  if (!SUPABASE_STORAGE_URL || !SUPABASE_PUBLISHABLE_KEY) {
    throw new Error("Supabase Storage is not configured.");
  }

  if (signal?.aborted) {
    throw new UploadCancelledError();
  }

  const endpoint = new URL(
    "/storage/v1/upload/resumable",
    SUPABASE_STORAGE_URL,
  ).toString();

  return new Promise<void>((resolve, reject) => {
    let settled = false;
    let cancelRequested = false;
    let abortPromise: Promise<void> | null = null;

    const cleanupListeners = () => {
      signal?.removeEventListener("abort", handleSignalAbort);
    };

    const settleResolve = () => {
      if (settled) return;

      settled = true;
      cleanupListeners();
      resolve();
    };

    const settleReject = (error: unknown) => {
      if (settled) return;

      settled = true;
      cleanupListeners();
      reject(error);
    };

    let upload: TusUpload;

    /**
     * One cancellation path is shared by:
     * - the AbortSignal
     * - the UploadDialog cancel button
     *
     * This prevents duplicate abort operations.
     */
    const cancelTusUpload = (): Promise<void> => {
      if (abortPromise) {
        return abortPromise;
      }

      if (settled) {
        return Promise.resolve();
      }

      cancelRequested = true;

      abortPromise = (async () => {
        try {
          await upload.abort(true);
        } catch (error) {
          console.warn("[Upload] TUS abort returned an error:", error);
        } finally {
          settleReject(new UploadCancelledError());
        }
      })();

      return abortPromise;
    };

    const handleSignalAbort = () => {
      void cancelTusUpload();
    };

    upload = new TusUpload(file, {
      endpoint,

      headers: {
        apikey: SUPABASE_PUBLISHABLE_KEY,
        Authorization: `Bearer ${accessToken}`,
        "x-upsert": "false",
      },

      metadata: {
        bucketName: session.bucket_name,
        objectName: session.storage_path,
        contentType: session.mime_type,
        cacheControl: "3600",
      },

      chunkSize: session.chunk_size || VIDEO_UPLOAD_CHUNK_BYTES,
      retryDelays: [...VIDEO_UPLOAD_RETRY_DELAYS_MS],
      removeFingerprintOnSuccess: true,

      fingerprint: async () =>
        `streamline:${session.video_id}:${file.name}:${file.size}:${file.lastModified}`,

      onProgress: (bytesUploaded, bytesTotal) => {
        if (cancelRequested || settled) return;

        const percentage =
          bytesTotal > 0 ? Math.round((bytesUploaded / bytesTotal) * 100) : 0;

        onProgress(percentage);
      },

      onError: (error) => {
        if (cancelRequested) {
          settleReject(new UploadCancelledError());
          return;
        }

        settleReject(error);
      },

      onSuccess: () => {
        if (cancelRequested) {
          settleReject(new UploadCancelledError());
          return;
        }

        settleResolve();
      },
    });

    // Register cancellation before searching for previous uploads.
    signal?.addEventListener("abort", handleSignalAbort, {
      once: true,
    });

    onUploadCreated({
      abort: cancelTusUpload,
    });

    // Handle a signal that was aborted immediately before listener setup.
    if (signal?.aborted) {
      void cancelTusUpload();
      return;
    }

    void upload
      .findPreviousUploads()
      .then((previousUploads) => {
        if (cancelRequested || settled) return;

        if (previousUploads.length > 0) {
          upload.resumeFromPreviousUpload(previousUploads[0]);
        }

        if (cancelRequested || settled) return;

        upload.start();
      })
      .catch((error) => {
        if (cancelRequested) {
          settleReject(new UploadCancelledError());
          return;
        }

        settleReject(error);
      });
  });
}

export async function uploadVideoDirectly({
  file,
  metadata,
  previousSession,
  onProgress,
  onSession,
  onUploadCreated,
  onSessionCleared,
  signal,
}: UploadOptions) {
  if (!supabase) {
    throw new Error("Supabase authentication is not configured.");
  }

  if (signal?.aborted) {
    throw new UploadCancelledError();
  }

  const {
    data: { session: authSession },
    error,
  } = await supabase.auth.getSession();

  if (error) {
    throw error;
  }

  const accessToken = authSession?.access_token;

  if (!accessToken) {
    throw new Error("Your session has expired. Please log in again.");
  }

  if (signal?.aborted) {
    throw new UploadCancelledError();
  }

  let session: VideoUploadSession;
  let sessionCreatedByThisRequest = false;

  if (previousSession) {
    console.info(
      "[Upload] Checking existing upload session:",
      previousSession.video_id,
    );

    try {
      // If the previous upload already completed, this returns successfully.
      return await completeVideoUpload(previousSession.video_id);
    } catch (completeError) {
      if (
        !(completeError instanceof ApiError) ||
        completeError.status !== 409
      ) {
        throw completeError;
      }
    }

    session = previousSession;
  } else {
    console.info("[Upload] Creating a new upload session");

    // The initiation request itself cannot be cancelled by this AbortSignal.
    // We check the signal immediately after it resolves and clean up the
    // backend session if cancellation happened while it was pending.
    session = await initiateVideoUpload(metadata);
    sessionCreatedByThisRequest = true;

    onSession(session);
  }

  try {
    if (signal?.aborted) {
      throw new UploadCancelledError();
    }

    if (previousSession) {
      onSession(session);
    }

    console.info("[Upload] Starting TUS upload:", session.video_id);

    await uploadWithTus(
      file,
      session,
      accessToken,
      onProgress,
      onUploadCreated,
      signal,
    );

    if (signal?.aborted) {
      throw new UploadCancelledError();
    }

    console.info("[Upload] Verifying uploaded object:", session.video_id);

    return await completeVideoUpload(session.video_id);
  } catch (uploadError) {
    if (uploadError instanceof UploadCancelledError || signal?.aborted) {
      console.info("[Upload] Upload cancelled:", session.video_id);
    } else {
      console.error("[Upload] Upload failed:", uploadError);
    }
    await cleanupUploadSession(session.video_id, onSessionCleared);

    throw uploadError instanceof UploadCancelledError || signal?.aborted
      ? new UploadCancelledError()
      : uploadError;
  }
}
