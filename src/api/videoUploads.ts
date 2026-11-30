import { Upload as TusUpload } from "tus-js-client";
import { ApiError, apiClient } from "./client";
import {
  API_ROUTES,
  VIDEO_UPLOAD_CHUNK_BYTES,
  VIDEO_UPLOAD_RETRY_DELAYS_MS,
} from "../constants/app";
import {
  SUPABASE_PUBLISHABLE_KEY,
  SUPABASE_STORAGE_URL,
} from "../auth/supabase";

export type VideoVisibility = "public" | "private";

export type VideoUploadSession = {
  video_id: string;
  bucket_name: string;
  storage_path: string;
  upload_token: string;
  mime_type: string;
  expires_in: number;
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
};

async function initiateVideoUpload(metadata: VideoUploadMetadata) {
  const response = await apiClient.post<VideoUploadSession>(
    API_ROUTES.videoUploadInitiate,
    metadata,
  );
  return response.data;
}

async function renewVideoUploadToken(videoId: string) {
  const response = await apiClient.post<VideoUploadSession>(
    API_ROUTES.videoUploadToken(videoId),
  );
  return response.data;
}

async function completeVideoUpload(videoId: string) {
  const response = await apiClient.post<{
    video_id: string;
    status: "uploaded";
  }>(API_ROUTES.videoUploadComplete(videoId));
  return response.data;
}

function uploadWithTus(
  file: File,
  session: VideoUploadSession,
  onProgress: (percentage: number) => void,
) {
  if (!SUPABASE_STORAGE_URL || !SUPABASE_PUBLISHABLE_KEY) {
    return Promise.reject(new Error("Storage is not configured."));
  }

  const endpoint = new URL(
    "/storage/v1/upload/resumable",
    SUPABASE_STORAGE_URL,
  ).toString();
  console.log("[TUS] Upload configuration:", {
    endpoint,
    storageUrl: SUPABASE_STORAGE_URL,
    hasPublishableKey: Boolean(SUPABASE_PUBLISHABLE_KEY),
    bucket: session.bucket_name,
    storagePath: session.storage_path,
    chunkSize: session.chunk_size,
  });
  return new Promise<void>((resolve, reject) => {
    const upload = new TusUpload(file, {
      endpoint,
      headers: {
        apikey: SUPABASE_PUBLISHABLE_KEY,
        "x-signature": session.upload_token,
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
        onProgress(
          bytesTotal > 0 ? Math.round((bytesUploaded / bytesTotal) * 100) : 0,
        );
      },

      onError: (error) => {
        console.error("[TUS] Upload failed:", error);
        reject(error);
      },

      onSuccess: () => {
        console.log("[TUS] Upload completed successfully");
        resolve();
      },
    });

    void upload
      .findPreviousUploads()
      .then((previousUploads) => {
        console.log("[TUS] Previous uploads:", previousUploads.length);

        if (previousUploads.length) {
          upload.resumeFromPreviousUpload(previousUploads[0]);
        }

        console.log("[TUS] Starting upload...");
        upload.start();
      })
      .catch((error) => {
        console.error("[TUS] Failed to start upload:", error);
        reject(error);
      });
  });
}

export async function uploadVideoDirectly({
  file,
  metadata,
  previousSession,
  onProgress,
  onSession,
}: UploadOptions) {
  let session: VideoUploadSession;

  if (previousSession) {
    console.log("[Upload] Previous session:", previousSession);
    try {
      return await completeVideoUpload(previousSession.video_id);
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 409) {
        throw error;
      }
    }
    session = await renewVideoUploadToken(previousSession.video_id);
  } else {
    session = await initiateVideoUpload(metadata);
  }

  onSession(session);
  await uploadWithTus(file, session, onProgress);
  return completeVideoUpload(session.video_id);
}
