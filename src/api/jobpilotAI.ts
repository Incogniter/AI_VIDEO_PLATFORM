import { apiClient } from "./client";

// ======================================================
// JOB TYPES
// ======================================================

export interface ExtractedJob {
  job_title: string;
  company_name: string | null;
  location: string | null;
  employment_type: string | null;
  experience_min: number | null;
  experience_max: number | null;
  salary_min: number | null;
  salary_max: number | null;
  currency: string | null;
  required_skills: string[];
  preferred_skills: string[];
  responsibilities: string[];
  qualifications: string[];
  description?: string | null;
}

export interface JobMatchResult {
  match_score: number;
  matching_skills: string[];
  missing_skills: string[];
  partially_matching_skills: string[];
  experience_match: "strong" | "good" | "partial" | "weak" | "unknown";
  recommendation:
    | "strong_match"
    | "good_match"
    | "possible_match"
    | "weak_match";
  reasoning: string;
}

export interface SkillGapResult {
  existing_skills: string[];
  missing_skills: string[];
  transferable_skills: string[];
  learning_recommendations: string[];
}

// ======================================================
// TAILORED RESUME TYPES
// Matches backend/app/api/LLM/schemas.py
// ======================================================

export interface TailoredExperience {
  company: string;
  role: string;
  bullets: string[];
}

export interface TailoredProject {
  name: string;
  bullets: string[];
}

export interface TailoredResumeContent {
  professional_summary: string;
  technical_skills: string[];
  experience: TailoredExperience[];
  projects: TailoredProject[];
  certifications: string[];
  keywords_added: string[];
  changes_summary: string[];
}

// ======================================================
// RECRUITMENT EMAIL
// ======================================================

export interface RecruitmentEmailResult {
  category:
    | "application_confirmation"
    | "assessment"
    | "interview"
    | "rejection"
    | "offer"
    | "recruiter_contact"
    | "other";

  company_name: string | null;
  job_title: string | null;
  application_status: string | null;
  requires_action: boolean;
  action_deadline: string | null;
  summary: string;
  confidence: number;
}

// ======================================================
// RESPONSE TYPES
// ======================================================

interface JobAnalysisResponse {
  success: boolean;
  analysis: ExtractedJob;
}

interface JobMatchResponse {
  success: boolean;
  match: JobMatchResult;
}

interface SkillGapResponse {
  success: boolean;
  skill_gaps: SkillGapResult;
}

interface TailoredResumeResponse {
  success: boolean;
  tailored_resume: TailoredResumeContent;
}

interface EmailClassificationResponse {
  success: boolean;
  classification: RecruitmentEmailResult;
}

// ======================================================
// JOB DESCRIPTION ANALYSIS
// ======================================================

export async function analyzeJobDescription(
  jobDescription: string,
): Promise<ExtractedJob> {
  const response = await apiClient.post<JobAnalysisResponse>(
    "/jobpilot/jobs/analyze",
    {
      job_description: jobDescription,
    },
  );

  return response.data.analysis;
}

// ======================================================
// JOB MATCHING
// ======================================================

export async function matchJobToProfile(
  job: ExtractedJob,
): Promise<JobMatchResult> {
  const response = await apiClient.post<JobMatchResponse>(
    "/jobpilot/jobs/match",
    {
      job,
    },
  );

  return response.data.match;
}

// ======================================================
// SKILL GAP ANALYSIS
// ======================================================

export async function analyzeJobSkillGaps(
  job: ExtractedJob,
): Promise<SkillGapResult> {
  const response = await apiClient.post<SkillGapResponse>(
    "/jobpilot/jobs/skill-gaps",
    {
      job,
    },
  );

  return response.data.skill_gaps;
}

// ======================================================
// RESUME TAILORING CONTENT
// ======================================================

export async function generateTailoredResumeContent(
  job: ExtractedJob,
): Promise<TailoredResumeContent> {
  const response = await apiClient.post<TailoredResumeResponse>(
    "/jobpilot/resumes/tailor",
    {
      job,
    },
  );

  return response.data.tailored_resume;
}

// ======================================================
// RECRUITMENT EMAIL CLASSIFICATION
// ======================================================

export async function classifyRecruitmentEmail(
  subject: string,
  body: string,
): Promise<RecruitmentEmailResult> {
  const response = await apiClient.post<EmailClassificationResponse>(
    "/jobpilot/emails/classify",
    {
      subject,
      body,
    },
  );

  return response.data.classification;
}
