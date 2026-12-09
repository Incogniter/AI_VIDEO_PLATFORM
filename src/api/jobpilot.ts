import { apiClient } from "./client";

export interface OriginalResume {
  id: string;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  storage_path: string;
  created_at: string;
  updated_at: string;
  signed_url: string | null;
}

export interface TailoredResume {
  id: string;
  company_name: string;
  job_id: string;
  storage_path: string;
  original_filename: string;
  size_bytes: number;
  created_at: string;
  signed_url: string | null;
}

interface OriginalResumeResponse {
  resume: OriginalResume | null;
}

interface UploadResumeResponse {
  resume: OriginalResume;
}

interface TailoredResumeListResponse {
  resumes: TailoredResume[];
}

interface TailoredResumeResponse {
  resume: TailoredResume;
}

export async function getOriginalResume(): Promise<OriginalResume | null> {
  const response =
    await apiClient.get<OriginalResumeResponse>("/jobpilot/resume");

  return response.data.resume;
}

export async function uploadOriginalResume(
  file: File,
  onProgress?: (progress: number) => void,
): Promise<OriginalResume> {
  const formData = new FormData();
  formData.append("file", file);

  const response = await apiClient.post<UploadResumeResponse>(
    "/jobpilot/resume",
    formData,
    {
      timeout: 300_000,
      onUploadProgress: (event) => {
        if (!event.total || !onProgress) return;
        onProgress(Math.round((event.loaded / event.total) * 100));
      },
    },
  );

  return response.data.resume;
}

export async function deleteOriginalResume(): Promise<void> {
  await apiClient.delete("/jobpilot/resume");
}

export async function getTailoredResumes(): Promise<TailoredResume[]> {
  const response = await apiClient.get<TailoredResumeListResponse>(
    "/jobpilot/resumes/tailored",
  );

  return response.data.resumes;
}

export async function uploadTailoredResume(
  file: File,
  companyName: string,
  jobId: string,
): Promise<TailoredResume> {
  const formData = new FormData();

  formData.append("file", file);
  formData.append("company_name", companyName);
  formData.append("job_id", jobId);

  const response = await apiClient.post<TailoredResumeResponse>(
    "/jobpilot/resumes/tailored",
    formData,
    {
      timeout: 300_000,
    },
  );

  return response.data.resume;
}

export async function deleteTailoredResume(resumeId: string): Promise<void> {
  await apiClient.delete(`/jobpilot/resumes/tailored/${resumeId}`);
}
