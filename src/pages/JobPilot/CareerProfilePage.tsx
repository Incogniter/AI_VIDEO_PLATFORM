import { useState } from "react";
import JobPilotPageHeader from "../../components/JobPilot/JobPilotPageHeader";
export default function CareerProfilePage() {
  const [profile, setProfile] = useState({
    target_roles: "Full Stack Engineer, Backend Engineer",
    preferred_locations: "Bengaluru, Remote",
    experience_years: "3",
    minimum_salary: "18",
    maximum_salary: "25",
    skills: "Python, FastAPI, React, Node.js, SQL, Azure",
  });

  function update(key: keyof typeof profile, value: string) {
    setProfile((current) => ({
      ...current,
      [key]: value,
    }));
  }

  return (
    <div className="jp-page">
      <JobPilotPageHeader
        eyebrow="PROFILE / CAREER PREFERENCES"
        title="Career profile"
        description="Define the roles and opportunities you want JobPilot to prioritize."
      />

      <div className="jp-form-card">
        <h2>Professional preferences</h2>

        <label>
          Target roles
          <input
            value={profile.target_roles}
            onChange={(e) => update("target_roles", e.target.value)}
          />
        </label>

        <label>
          Preferred locations
          <input
            value={profile.preferred_locations}
            onChange={(e) => update("preferred_locations", e.target.value)}
          />
        </label>

        <label>
          Experience in years
          <input
            type="number"
            value={profile.experience_years}
            onChange={(e) => update("experience_years", e.target.value)}
          />
        </label>

        <div className="jp-form-row">
          <label>
            Minimum salary (LPA)
            <input
              type="number"
              value={profile.minimum_salary}
              onChange={(e) => update("minimum_salary", e.target.value)}
            />
          </label>

          <label>
            Maximum salary (LPA)
            <input
              type="number"
              value={profile.maximum_salary}
              onChange={(e) => update("maximum_salary", e.target.value)}
            />
          </label>
        </div>

        <label>
          Skills
          <textarea
            rows={4}
            value={profile.skills}
            onChange={(e) => update("skills", e.target.value)}
          />
        </label>

        <button
          type="button"
          className="jp-primary-button"
          disabled
          title="Saving will be enabled when the career profile API is implemented."
        >
          Save career profile
        </button>

        <small className="jp-integration-note">
          Form is ready. Persistence will be connected to the JobPilot career
          profile API in the next backend phase.
        </small>
      </div>
    </div>
  );
}
