import { apiClient } from "./client";

import type {
  ExtractedJob,
  JobMatchResult,
  TailoredResumeContent,
} from "./jobpilotAI";

export interface PublicDiscoveredJob {
  job_id?: string;

  title: string;
  company: string | null;
  location: string | null;
  description: string;
  url: string;
  source: string;
  posted_at: string | null;
  discovered_at: string;

  date_status: "verified" | "unverified";
  date_source: string | null;
}

export interface DiscoveryDiagnostics {
  queries_attempted?: number;
  queries_succeeded?: number;
  queries_failed?: number;
  linkedin_results_found?: number;
  jobs_returned?: number;
  verified_date_matches?: number;
  unverified_date_results?: number;
  missing_publication_dates?: number;
  outside_date_range?: number;
  invalid_results?: number;

  failed_queries?: {
    query: string;
    error: string;
  }[];
}

export interface JobDiscoveryResponse {
  success: boolean;
  total: number;
  posted_after: string;
  posted_before: string;
  jobs: PublicDiscoveredJob[];

  verified_date_matches?: number;
  unverified_date_results?: number;

  diagnostics?: DiscoveryDiagnostics;
  warnings?: string[];

  cached?: boolean;
  discovery_run_id?: string;
  cache_expires_at?: string;
}

// =========================================================
// CAREER PROFILE TYPES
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
// JOB INVENTORY TYPES
// =========================================================

export interface InventoryJob {
  id: string;

  job_title: string;

  company_name: string | null;

  location: string | null;

  description: string | null;

  source: string;

  source_url: string | null;

  employment_type: string | null;

  experience_min: number | null;

  experience_max: number | null;

  salary_min: number | null;

  salary_max: number | null;

  currency: string | null;

  posted_at?: string | null;

  status?: string | null;

  is_saved: boolean;

  is_hidden?: boolean;

  extracted_data?: ExtractedJob | null;

  match_score?: number | null;

  match_result?: Record<string, unknown> | null;

  tailoring_status?: string | null;

  created_at?: string;

  updated_at?: string;
}

export interface JobListResponse {
  success: boolean;
  jobs: InventoryJob[];
  total: number;
}

interface SingleJobResponse {
  success: boolean;
  job: InventoryJob;
}

// =========================================================
// JOB IMPORT TYPES
// =========================================================

export interface JobImportResponse {
  success: boolean;
  job_id?: string;
  id?: string;
  created?: boolean;
  duplicate?: boolean;
  message?: string;
  [key: string]: unknown;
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
// PERSISTENT JOB MATCHING TYPES
// =========================================================

export interface SavedJobMatchResponse {
  success: boolean;
  cached: boolean;
  job_id: string;

  match: JobMatchResult;

  auto_tailoring: {
    eligible: boolean;
    threshold: number;
    status: string;
  };
}

// =========================================================
// GENERATED TAILORED RESUME TYPES
// =========================================================

export interface GeneratedTailoredResume {
  id: string;

  company_name: string;

  job_id: string | null;

  job_uuid: string | null;

  match_score: number;

  tailored_content: TailoredResumeContent;

  changes_summary: string[];

  status: string;

  storage_path: string;

  original_filename: string;

  size_bytes: number;

  created_at: string;

  updated_at: string;

  signed_url: string | null;

  cached: boolean;
}

interface GenerateTailoredResumeResponse {
  success: boolean;
  resume: GeneratedTailoredResume;
}

// =========================================================
// JOB INVENTORY API
// =========================================================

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
// =========================================================
// PUBLIC JOB DISCOVERY
// =========================================================

export async function discoverPublicJobs(
  postedAfter: string,
  postedBefore: string,
  forceRefresh = false,
): Promise<JobDiscoveryResponse> {
  const response = await apiClient.get<JobDiscoveryResponse>(
    "/jobpilot/discover",
    {
      params: {
        posted_after: postedAfter,
        posted_before: postedBefore,
        force_refresh: forceRefresh,
      },
      timeout: 120_000,
    },
  );

  return response.data;
}

// =========================================================
// IMPORT PUBLICLY DISCOVERED JOB
// =========================================================

export async function importPublicDiscoveredJob(
  job: PublicDiscoveredJob,
): Promise<JobImportResponse> {
  const response = await apiClient.post<JobImportResponse>(
    "/jobpilot/jobs/import",
    {
      source: "linkedin",
      source_url: job.url,
      job: {
        job_title: job.title,
        company_name: job.company,
        location: job.location,
        employment_type: null,
        experience_min: null,
        experience_max: null,
        salary_min: null,
        salary_max: null,
        currency: null,
        required_skills: [],
        preferred_skills: [],
        responsibilities: [],
        qualifications: [],
        description: job.description,
      },
      raw_metadata: {
        imported_from: "jobpilot_public_discovery",
        source: "linkedin",
        posted_at: job.posted_at,
        discovered_at: job.discovered_at,
      },
    },
    {
      timeout: 30_000,
    },
  );

  return response.data;
}
// =========================================================
// GET SINGLE SAVED JOB
// =========================================================

export async function getJobById(jobId: string): Promise<InventoryJob> {
  const response = await apiClient.get<SingleJobResponse>(
    `/jobpilot/jobs/${jobId}`,
  );

  return response.data.job;
}

// =========================================================
// IMPORT JOB
// =========================================================

export async function importJob(
  job: ExtractedJob,
  sourceUrl?: string,
): Promise<JobImportResponse> {
  const response = await apiClient.post<JobImportResponse>(
    "/jobpilot/jobs/import",
    {
      source: "manual",
      source_url: sourceUrl || null,
      job,
      raw_metadata: {
        imported_from: "jobpilot_manual_import",
      },
    },
  );

  return response.data;
}

// =========================================================
// SAVE JOB
// =========================================================

export async function saveDiscoveredJob(jobId: string) {
  const response = await apiClient.patch(`/jobpilot/jobs/${jobId}`, {
    is_saved: true,
  });

  return response.data;
}

// =========================================================
// UPDATE JOB STATUS
// =========================================================

export async function updateJobStatus(jobId: string, status: string) {
  const response = await apiClient.patch(`/jobpilot/jobs/${jobId}`, {
    status,
  });

  return response.data;
}

// =========================================================
// PERSISTENT JOB MATCHING
// =========================================================

export async function matchSavedJob(
  jobId: string,
  force = false,
): Promise<SavedJobMatchResponse> {
  const response = await apiClient.post<SavedJobMatchResponse>(
    `/jobpilot/jobs/${jobId}/match`,
    null,
    {
      params: {
        force,
      },
    },
  );

  return response.data;
}

// =========================================================
// AUTOMATIC TAILORED PDF GENERATION
// =========================================================

export async function generateJobTailoredResume(
  jobId: string,
  force = false,
): Promise<GeneratedTailoredResume> {
  const response = await apiClient.post<GenerateTailoredResumeResponse>(
    `/jobpilot/jobs/${jobId}/tailor`,
    null,
    {
      params: {
        force,
      },
    },
  );

  if (!response.data.resume) {
    throw new Error("The server did not return the generated resume.");
  }

  return response.data.resume;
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
          onProgress(Math.round((event.loaded * 100) / event.total));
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
