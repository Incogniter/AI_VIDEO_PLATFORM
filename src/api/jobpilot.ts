import { apiClient } from "./client";

// =========================================================
// CAREER PROFILE API
// =========================================================

export interface CareerProfileData {
  full_name: string | null;
  professional_title: string | null;
  location: string | null;
  professional_summary: string | null;

  current_company: string | null;
  current_role: string | null;

  years_of_experience: number;
  notice_period_days: number | null;

  target_roles: string[];
  preferred_locations: string[];
  employment_types: string[];
  work_modes: string[];

  expected_salary_min: number | null;
  expected_salary_max: number | null;
  salary_currency: string;

  skills: string[];
  tools_and_technologies: string[];

  experience: {
    company: string;
    role: string;
    employment_type?: string | null;
    start_date?: string | null;
    end_date?: string | null;
    location?: string | null;
    description?: string | null;
    responsibilities: string[];
    technologies: string[];
  }[];

  projects: {
    name: string;
    description?: string | null;
    technologies: string[];
    achievements: string[];
    project_url?: string | null;
  }[];

  education: {
    institution: string;
    degree?: string | null;
    specialization?: string | null;
    start_year?: string | null;
    end_year?: string | null;
    grade?: string | null;
  }[];

  certifications: string[];
  links: Record<string, string>;
}

export interface CareerProfileRecord {
  id: string;
  profile: CareerProfileData;
  created_at: string;
  updated_at: string;
}

interface CareerProfileResponse {
  success: boolean;
  profile: CareerProfileRecord | null;
  message?: string;
}

// =========================================================
// JOB DISCOVERY TYPES
// =========================================================

export interface DiscoveredJob {
  job_id: string;
  created: boolean;
  duplicate: boolean;
  title: string;
  company: string | null;
  location: string | null;
  source_url: string;
  posted_at: string | null;
  salary_min: number | null;
  salary_max: number | null;
  currency: string | null;
  description_partial: boolean;
}

export interface DiscoverJobsRequest {
  query: string;
  location?: string;
  page?: number;
  per_page?: number;
  days_old?: number;
  employment_type?: string;
  work_mode?: string;
}

export interface DiscoverJobsResponse {
  success: boolean;
  provider: string;
  total_available: number;
  imported: number;
  duplicates: number;
  skipped: number;
  page: number;
  per_page: number;
  attribution: string;
  jobs: DiscoveredJob[];
}

export interface InventoryJob {
  id: string;
  job_id?: string;
  job_title: string;
  company_name: string | null;
  location: string | null;
  description?: string | null;
  source: string;
  source_url: string | null;
  employment_type?: string | null;
  salary_min: number | null;
  salary_max: number | null;
  currency: string | null;
  is_saved: boolean;
  posted_at?: string | null;
  created_at?: string;
  updated_at?: string;
}

export interface JobListResponse {
  success: boolean;
  jobs: InventoryJob[];
  total: number;
  limit: number;
  offset: number;
}

// =========================================================
// RESUME STUDIO TYPES
// =========================================================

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

interface TailoredResumeResponse {
  resumes: TailoredResume[];
}

interface SingleTailoredResumeResponse {
  resume: TailoredResume;
}

interface DeleteResumeResponse {
  deleted: boolean;
}

// =========================================================
// JOB DISCOVERY API
// =========================================================

export async function discoverJobs(
  filters: DiscoverJobsRequest,
): Promise<DiscoverJobsResponse> {
  const response = await apiClient.get<DiscoverJobsResponse>(
    "/jobpilot/jobs/discover",
    {
      params: filters,
      timeout: 45_000,
    },
  );

  return response.data;
}

export async function getDiscoveredJobs(
  limit = 30,
  offset = 0,
): Promise<JobListResponse> {
  const response = await apiClient.get<JobListResponse>("/jobpilot/jobs", {
    params: {
      limit,
      offset,
    },
  });

  return response.data;
}

export async function saveDiscoveredJob(jobId: string) {
  const response = await apiClient.patch(`/jobpilot/jobs/${jobId}`, {
    is_saved: true,
  });

  return response.data;
}

// =========================================================
// CAREER PROFILE API
// =========================================================

export async function getCareerProfile(): Promise<CareerProfileRecord | null> {
  const response = await apiClient.get<CareerProfileResponse>(
    "/jobpilot/career-profile",
  );

  return response.data.profile;
}

export async function saveCareerProfile(
  profile: CareerProfileData,
): Promise<CareerProfileRecord> {
  const response = await apiClient.put<CareerProfileResponse>(
    "/jobpilot/career-profile",
    profile,
  );

  if (!response.data.profile) {
    throw new Error("The server did not return the saved career profile.");
  }

  return response.data.profile;
}

// =========================================================
// ORIGINAL RESUME API
// =========================================================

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

  const response = await apiClient.post<OriginalResumeResponse>(
    "/jobpilot/resume",
    formData,
    {
      onUploadProgress: (event) => {
        if (event.total && onProgress) {
          const progress = Math.round((event.loaded * 100) / event.total);

          onProgress(progress);
        }
      },
    },
  );

  if (!response.data.resume) {
    throw new Error("The server did not return the uploaded resume.");
  }

  return response.data.resume;
}

export async function deleteOriginalResume(): Promise<DeleteResumeResponse> {
  const response =
    await apiClient.delete<DeleteResumeResponse>("/jobpilot/resume");

  return response.data;
}

// =========================================================
// TAILORED RESUME API
// =========================================================

export async function getTailoredResumes(): Promise<TailoredResume[]> {
  const response = await apiClient.get<TailoredResumeResponse>(
    "/jobpilot/resumes/tailored",
  );

  return response.data.resumes ?? [];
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

  const response = await apiClient.post<SingleTailoredResumeResponse>(
    "/jobpilot/resumes/tailored",
    formData,
  );

  if (!response.data.resume) {
    throw new Error("The server did not return the tailored resume.");
  }

  return response.data.resume;
}

export async function deleteTailoredResume(
  id: string,
): Promise<DeleteResumeResponse> {
  const response = await apiClient.delete<DeleteResumeResponse>(
    `/jobpilot/resumes/tailored/${id}`,
  );

  return response.data;
}
