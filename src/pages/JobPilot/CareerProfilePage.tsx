import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import JobPilotPageHeader from "../../components/JobPilot/JobPilotPageHeader";

import {
  getCareerProfile,
  saveCareerProfile,
  type CareerProfileData,
} from "../../api/jobpilot";

import "./CareerProfilePage.css";

const EMPTY_PROFILE: CareerProfileData = {
  full_name: "",
  professional_title: "",
  location: "",
  professional_summary: "",

  current_company: "",
  current_role: "",

  years_of_experience: 0,
  notice_period_days: null,

  target_roles: [],
  preferred_locations: [],
  employment_types: [],
  work_modes: [],

  expected_salary_min: null,
  expected_salary_max: null,
  salary_currency: "INR",

  skills: [],
  tools_and_technologies: [],

  experience: [],
  projects: [],
  education: [],

  certifications: [],
  links: {},
};

function parseList(value: string): string[] {
  return value
    .split(/[,;\n]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function formatList(value: string[]): string {
  return value.join(", ");
}

function getErrorMessage(error: unknown): string {
  if (error instanceof Error) {
    return error.message;
  }

  return "Something went wrong. Please try again.";
}

export default function CareerProfilePage() {
  const [profile, setProfile] = useState<CareerProfileData>(EMPTY_PROFILE);

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;

    async function loadProfile() {
      try {
        setLoading(true);
        setError("");

        const result = await getCareerProfile();

        if (!active) return;

        if (result?.profile) {
          setProfile({
            ...EMPTY_PROFILE,
            ...result.profile,
          });
        }
      } catch (err) {
        if (!active) return;

        setError(getErrorMessage(err));
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }

    loadProfile();

    return () => {
      active = false;
    };
  }, []);

  function updateField<K extends keyof CareerProfileData>(
    key: K,
    value: CareerProfileData[K],
  ) {
    setProfile((current) => ({
      ...current,
      [key]: value,
    }));

    setSaved(false);
    setError("");
  }

  function updateList(
    key:
      | "target_roles"
      | "preferred_locations"
      | "employment_types"
      | "work_modes"
      | "skills"
      | "tools_and_technologies"
      | "certifications",
    value: string,
  ) {
    updateField(key, parseList(value) as CareerProfileData[typeof key]);
  }

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (saving || loading) return;

    setSaving(true);
    setSaved(false);
    setError("");

    try {
      const minSalary = profile.expected_salary_min;
      const maxSalary = profile.expected_salary_max;

      if (minSalary !== null && maxSalary !== null && minSalary > maxSalary) {
        throw new Error(
          "Minimum expected salary cannot exceed maximum salary.",
        );
      }

      const result = await saveCareerProfile(profile);

      setProfile({
        ...EMPTY_PROFILE,
        ...result.profile,
      });

      setSaved(true);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <div className="jp-page">
        <JobPilotPageHeader
          eyebrow="PROFILE / CAREER PREFERENCES"
          title="Career profile"
          description="Loading your saved career information..."
        />

        <div className="jp-form-card">Loading career profile...</div>
      </div>
    );
  }

  return (
    <div className="jp-page">
      <JobPilotPageHeader
        eyebrow="PROFILE / CAREER PREFERENCES"
        title="Career profile"
        description="Manage your professional identity, skills and job preferences. JobPilot uses this information for AI job matching and resume tailoring."
      />

      <form onSubmit={handleSave}>
        {/* PROFESSIONAL INFORMATION */}

        <section className="jp-form-card">
          <h2>Professional information</h2>

          <div className="jp-form-row">
            <label>
              Full name
              <input
                value={profile.full_name ?? ""}
                onChange={(e) => updateField("full_name", e.target.value)}
                placeholder="Your full name"
              />
            </label>

            <label>
              Professional title
              <input
                value={profile.professional_title ?? ""}
                onChange={(e) =>
                  updateField("professional_title", e.target.value)
                }
                placeholder="Full Stack Engineer"
              />
            </label>
          </div>

          <div className="jp-form-row">
            <label>
              Current company
              <input
                value={profile.current_company ?? ""}
                onChange={(e) => updateField("current_company", e.target.value)}
                placeholder="Company name"
              />
            </label>

            <label>
              Current role
              <input
                value={profile.current_role ?? ""}
                onChange={(e) => updateField("current_role", e.target.value)}
                placeholder="Software Engineer"
              />
            </label>
          </div>

          <div className="jp-form-row">
            <label>
              Current location
              <input
                value={profile.location ?? ""}
                onChange={(e) => updateField("location", e.target.value)}
                placeholder="Bengaluru, India"
              />
            </label>

            <label>
              Total experience (years)
              <input
                type="number"
                min="0"
                max="60"
                step="0.5"
                value={profile.years_of_experience}
                onChange={(e) =>
                  updateField("years_of_experience", Number(e.target.value))
                }
              />
            </label>
          </div>

          <label>
            Professional summary
            <textarea
              rows={4}
              value={profile.professional_summary ?? ""}
              onChange={(e) =>
                updateField("professional_summary", e.target.value)
              }
              placeholder="Describe your professional background, experience and strengths..."
            />
          </label>
        </section>

        {/* CAREER PREFERENCES */}

        <section className="jp-form-card">
          <h2>Career preferences</h2>

          <label>
            Target roles
            <textarea
              rows={2}
              value={formatList(profile.target_roles)}
              onChange={(e) => updateList("target_roles", e.target.value)}
              placeholder="Full Stack Engineer, Backend Engineer, Python Developer"
            />
            <small>Separate multiple roles with commas.</small>
          </label>

          <label>
            Preferred locations
            <input
              value={formatList(profile.preferred_locations)}
              onChange={(e) =>
                updateList("preferred_locations", e.target.value)
              }
              placeholder="Bengaluru, Remote, Hyderabad"
            />
          </label>

          <div className="jp-form-row">
            <label>
              Employment types
              <input
                value={formatList(profile.employment_types)}
                onChange={(e) => updateList("employment_types", e.target.value)}
                placeholder="Full-time, Contract"
              />
            </label>

            <label>
              Work modes
              <input
                value={formatList(profile.work_modes)}
                onChange={(e) => updateList("work_modes", e.target.value)}
                placeholder="Remote, Hybrid, On-site"
              />
            </label>
          </div>

          <div className="jp-form-row">
            <label>
              Minimum expected salary (₹ LPA)
              <input
                type="number"
                min="0"
                step="0.5"
                value={
                  profile.expected_salary_min !== null
                    ? profile.expected_salary_min / 100000
                    : ""
                }
                onChange={(e) =>
                  updateField(
                    "expected_salary_min",
                    e.target.value === ""
                      ? null
                      : Number(e.target.value) * 100000,
                  )
                }
                placeholder="18"
              />
            </label>

            <label>
              Maximum expected salary (₹ LPA)
              <input
                type="number"
                min="0"
                step="0.5"
                value={
                  profile.expected_salary_max !== null
                    ? profile.expected_salary_max / 100000
                    : ""
                }
                onChange={(e) =>
                  updateField(
                    "expected_salary_max",
                    e.target.value === ""
                      ? null
                      : Number(e.target.value) * 100000,
                  )
                }
                placeholder="25"
              />
            </label>
          </div>

          <label>
            Notice period (days)
            <input
              type="number"
              min="0"
              max="365"
              value={profile.notice_period_days ?? ""}
              onChange={(e) =>
                updateField(
                  "notice_period_days",
                  e.target.value === "" ? null : Number(e.target.value),
                )
              }
              placeholder="30"
            />
          </label>
        </section>

        {/* SKILLS */}

        <section className="jp-form-card">
          <h2>Skills and technologies</h2>

          <label>
            Technical skills
            <textarea
              rows={3}
              value={formatList(profile.skills)}
              onChange={(e) => updateList("skills", e.target.value)}
              placeholder="Python, JavaScript, SQL, System Design"
            />
          </label>

          <label>
            Tools and technologies
            <textarea
              rows={3}
              value={formatList(profile.tools_and_technologies)}
              onChange={(e) =>
                updateList("tools_and_technologies", e.target.value)
              }
              placeholder="FastAPI, React, Node.js, Azure, PostgreSQL, Docker"
            />
          </label>

          <label>
            Certifications
            <textarea
              rows={2}
              value={formatList(profile.certifications)}
              onChange={(e) => updateList("certifications", e.target.value)}
              placeholder="Azure certifications, AWS certifications..."
            />
          </label>
        </section>

        {/* SAVE */}

        {error && (
          <div className="jp-form-card" role="alert">
            <strong>Unable to save career profile</strong>
            <p>{error}</p>
          </div>
        )}

        {saved && (
          <div className="jp-form-card" role="status">
            Career profile saved successfully.
          </div>
        )}

        <div className="jp-form-card">
          <button type="submit" className="jp-primary-button" disabled={saving}>
            {saving ? "Saving..." : "Save career profile"}
          </button>

          <small className="jp-integration-note">
            Your saved profile is used by JobPilot for job matching, skill-gap
            analysis and resume tailoring.
          </small>
        </div>
      </form>
    </div>
  );
}
