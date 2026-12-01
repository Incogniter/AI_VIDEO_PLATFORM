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

type UploadOptions = {
  file: File;
  metadata: VideoUploadMetadata;
  previousSession: VideoUploadSession | null;
  onProgress: (percentage: number) => void;
  onSession: (session: VideoUploadSession) => void;
  onUploadCreated: (handle: TusUploadHandle) => void;
  onSessionCleared: () => void;
};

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

type TusUploadHandle = {
  abort: () => Promise<void>;
};

async function uploadWithTus(
  file: File,
  session: VideoUploadSession,
  accessToken: string,
  onProgress: (percentage: number) => void,
  onUploadCreated: (handle: TusUploadHandle) => void,
): Promise<void> {
  if (!SUPABASE_STORAGE_URL || !SUPABASE_PUBLISHABLE_KEY) {
    throw new Error("Supabase Storage is not configured.");
  }

  const endpoint = new URL(
    "/storage/v1/upload/resumable",
    SUPABASE_STORAGE_URL,
  ).toString();

  return new Promise<void>((resolve, reject) => {
    let settled = false;
    let cancelRequested = false;

    const settleResolve = () => {
      if (settled) return;
      settled = true;
      resolve();
    };

    const settleReject = (error: unknown) => {
      if (settled) return;
      settled = true;
      reject(error);
    };

    const upload = new TusUpload(file, {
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

    onUploadCreated({
      abort: async () => {
        if (settled || cancelRequested) return;

        cancelRequested = true;

        try {
          await upload.abort(true);
        } finally {
          settleReject(new UploadCancelledError());
        }
      },
    });

    void upload
      .findPreviousUploads()
      .then((previousUploads) => {
        if (cancelRequested) return;

        if (previousUploads.length > 0) {
          upload.resumeFromPreviousUpload(previousUploads[0]);
        }

        upload.start();
      })
      .catch((error) => {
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
}: UploadOptions) {
  if (!supabase) {
    throw new Error("Supabase authentication is not configured.");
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

  let session: VideoUploadSession;

  if (previousSession) {
    console.info(
      "[Upload] Resuming existing session:",
      previousSession.video_id,
    );

    try {
      return await completeVideoUpload(previousSession.video_id);
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 409) {
        throw error;
      }
    }

    session = previousSession;
  } else {
    console.info("[Upload] Creating a new upload session");
    session = await initiateVideoUpload(metadata);
  }

  onSession(session);

  try {
    await uploadWithTus(
      file,
      session,
      accessToken,
      onProgress,
      onUploadCreated,
    );
  } catch (uploadError) {
    if (uploadError instanceof UploadCancelledError) {
      throw uploadError;
    }

    console.error("[Upload] Upload failed:", uploadError);

    try {
      await cancelVideoUpload(session.video_id);
      onSessionCleared();
    } catch (cleanupError) {
      console.error("[Upload] Cleanup failed:", cleanupError);
    }

    throw uploadError;
  }

  console.info("[Upload] Verifying uploaded object");
  return completeVideoUpload(session.video_id);
}
export class UploadCancelledError extends Error {
  constructor() {
    super("Upload cancelled by user.");
    this.name = "UploadCancelledError";
  }
}
