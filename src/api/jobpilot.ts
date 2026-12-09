import { apiClient } from "./client";

export type JobPilotResume = {
  id: string;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  storage_path: string;
  created_at: string;
  updated_at?: string;
  signed_url: string | null;
};

export type TailoredResume = {
  id: string;
  company_name: string;
  job_id: string;
  storage_path: string;
  original_filename: string;
  size_bytes: number;
  created_at: string;
  signed_url: string | null;
};

// GET ORIGINAL RESUME

export async function getOriginalResume(): Promise<JobPilotResume | null> {
  const { data } = await apiClient.get<{
    resume: JobPilotResume | null;
  }>("/jobpilot/resume");

  return data.resume;
}

// UPLOAD ORIGINAL RESUME

export async function uploadOriginalResume(
  file: File,
): Promise<JobPilotResume> {
  const form = new FormData();

  form.append("file", file);

  const { data } = await apiClient.post<{
    resume: JobPilotResume;
  }>("/jobpilot/resume", form, {
    timeout: 90000,
  });

  return data.resume;
}

// DELETE ORIGINAL RESUME

export async function deleteOriginalResume(): Promise<void> {
  await apiClient.delete("/jobpilot/resume");
}

// GET TAILORED RESUMES

export async function getTailoredResumes(): Promise<TailoredResume[]> {
  const { data } = await apiClient.get<{
    resumes: TailoredResume[];
  }>("/jobpilot/resumes/tailored");

  return data.resumes;
}

// UPLOAD TAILORED RESUME

export async function uploadTailoredResume(
  file: File,
  companyName: string,
  jobId: string,
): Promise<TailoredResume> {
  const form = new FormData();

  form.append("file", file);
  form.append("company_name", companyName);
  form.append("job_id", jobId);

  const { data } = await apiClient.post<{
    resume: TailoredResume;
  }>("/jobpilot/resumes/tailored", form, {
    timeout: 90000,
  });

  return data.resume;
}
