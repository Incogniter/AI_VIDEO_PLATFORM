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