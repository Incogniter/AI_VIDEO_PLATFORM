import { useState } from "react";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Loader2,
  Sparkles,
  Target,
  WandSparkles,
} from "lucide-react";

import JobPilotPageHeader from "../../components/JobPilot/JobPilotPageHeader";

import {
  analyzeJobDescription,
  analyzeJobSkillGaps,
  generateTailoredResumeContent,
  matchJobToProfile,
} from "../../api/jobpilotAI";

import type {
  ExtractedJob,
  JobMatchResult,
  SkillGapResult,
  TailoredResumeContent,
} from "../../api/jobpilotAI";

import "./JobDetailsPage.css";

type Props = {
  jobId: string | null;
  goBack: () => void;
};

type Operation = "analyze" | "match" | "skills" | "tailor" | null;

function formatRecommendation(value: string) {
  return value.replaceAll("_", " ");
}

export default function JobDetailsPage({ jobId, goBack }: Props) {
  const [jobDescription, setJobDescription] = useState("");

  const [job, setJob] = useState<ExtractedJob | null>(null);
  const [match, setMatch] = useState<JobMatchResult | null>(null);
  const [skillGaps, setSkillGaps] = useState<SkillGapResult | null>(null);
  const [tailoredResume, setTailoredResume] =
    useState<TailoredResumeContent | null>(null);

  const [operation, setOperation] = useState<Operation>(null);
  const [error, setError] = useState("");

  async function handleAnalyze() {
    if (jobDescription.trim().length < 50) {
      setError("Enter a job description containing at least 50 characters.");
      return;
    }

    setError("");
    setOperation("analyze");

    setMatch(null);
    setSkillGaps(null);
    setTailoredResume(null);

    try {
      const result = await analyzeJobDescription(jobDescription.trim());
      setJob(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Job analysis failed.");
    } finally {
      setOperation(null);
    }
  }

  async function handleMatch() {
    if (!job) return;

    setError("");
    setOperation("match");

    try {
      const result = await matchJobToProfile(job);
      setMatch(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Job matching failed.");
    } finally {
      setOperation(null);
    }
  }

  async function handleSkillAnalysis() {
    if (!job) return;

    setError("");
    setOperation("skills");

    try {
      const result = await analyzeJobSkillGaps(job);
      setSkillGaps(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Skill analysis failed.");
    } finally {
      setOperation(null);
    }
  }

  async function handleResumeTailoring() {
    if (!job) return;

    setError("");
    setOperation("tailor");

    try {
      const result = await generateTailoredResumeContent(job);
      setTailoredResume(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Resume tailoring failed.");
    } finally {
      setOperation(null);
    }
  }

  const isBusy = operation !== null;

  return (
    <div className="jp-page jp-job-details">
      <button type="button" className="jp-job-back" onClick={goBack}>
        <ArrowLeft size={15} />
        Back to Discover Jobs
      </button>

      <JobPilotPageHeader
        eyebrow="OPPORTUNITIES / JOB DETAILS"
        title="Job intelligence."
        description="Analyze a job description against your saved Career Profile."
      />

      {jobId && (
        <div className="jp-job-id">
          Selected job reference: <strong>{jobId}</strong>
        </div>
      )}

      {error && (
        <div className="jp-job-error">
          <AlertCircle size={17} />
          <span>{error}</span>
        </div>
      )}

      {/* JOB DESCRIPTION */}

      <section className="jp-job-panel">
        <div className="jp-job-panel-heading">
          <div>
            <span>01 / JOB INPUT</span>
            <h2>Job description</h2>
            <p>Paste the complete job description to begin.</p>
          </div>

          <Sparkles size={21} />
        </div>

        <textarea
          className="jp-job-description-input"
          value={jobDescription}
          onChange={(event) => setJobDescription(event.target.value)}
          placeholder="Paste the job description here..."
          maxLength={30000}
          disabled={isBusy}
        />

        <div className="jp-job-input-footer">
          <span>{jobDescription.length.toLocaleString()} / 30,000</span>

          <button
            type="button"
            className="jp-primary-button"
            onClick={handleAnalyze}
            disabled={isBusy || jobDescription.trim().length < 50}
          >
            {operation === "analyze" ? (
              <Loader2 size={15} className="jp-job-spin" />
            ) : (
              <Sparkles size={15} />
            )}
            Analyze Job
          </button>
        </div>
      </section>

      {/* EXTRACTED JOB */}

      {job && (
        <>
          <section className="jp-job-panel">
            <div className="jp-job-panel-heading">
              <div>
                <span>02 / EXTRACTED INFORMATION</span>
                <h2>{job.job_title}</h2>
                <p>
                  {job.company_name || "Company not identified"}
                  {job.location ? ` · ${job.location}` : ""}
                </p>
              </div>

              <CheckCircle2 size={21} />
            </div>

            <div className="jp-job-facts">
              <div>
                <span>EMPLOYMENT</span>
                <strong>{job.employment_type || "Not specified"}</strong>
              </div>

              <div>
                <span>EXPERIENCE</span>
                <strong>
                  {job.experience_min != null || job.experience_max != null
                    ? `${job.experience_min ?? "?"}–${job.experience_max ?? "?"} years`
                    : "Not specified"}
                </strong>
              </div>

              <div>
                <span>SALARY</span>
                <strong>
                  {job.salary_min != null || job.salary_max != null
                    ? `${job.currency || ""} ${job.salary_min ?? "?"}–${job.salary_max ?? "?"}`
                    : "Not specified"}
                </strong>
              </div>
            </div>

            <div className="jp-job-skill-groups">
              <div>
                <h3>Required skills</h3>
                <div className="jp-job-tags">
                  {job.required_skills.length ? (
                    job.required_skills.map((skill) => (
                      <span key={skill}>{skill}</span>
                    ))
                  ) : (
                    <small>None extracted</small>
                  )}
                </div>
              </div>

              <div>
                <h3>Preferred skills</h3>
                <div className="jp-job-tags jp-job-tags-muted">
                  {job.preferred_skills.length ? (
                    job.preferred_skills.map((skill) => (
                      <span key={skill}>{skill}</span>
                    ))
                  ) : (
                    <small>None extracted</small>
                  )}
                </div>
              </div>
            </div>

            {job.responsibilities.length > 0 && (
              <div className="jp-job-list">
                <h3>Responsibilities</h3>
                <ul>
                  {job.responsibilities.map((item, index) => (
                    <li key={index}>{item}</li>
                  ))}
                </ul>
              </div>
            )}

            {job.qualifications.length > 0 && (
              <div className="jp-job-list">
                <h3>Qualifications</h3>
                <ul>
                  {job.qualifications.map((item, index) => (
                    <li key={index}>{item}</li>
                  ))}
                </ul>
              </div>
            )}
          </section>

          {/* AI OPERATIONS */}

          <section className="jp-job-panel">
            <div className="jp-job-panel-heading">
              <div>
                <span>03 / CANDIDATE INTELLIGENCE</span>
                <h2>Evaluate this opportunity</h2>
                <p>These operations use your saved Career Profile.</p>
              </div>

              <Target size={21} />
            </div>

            <div className="jp-job-actions">
              <button
                type="button"
                className="jp-primary-button"
                onClick={handleMatch}
                disabled={isBusy}
              >
                {operation === "match" ? (
                  <Loader2 size={15} className="jp-job-spin" />
                ) : (
                  <Target size={15} />
                )}
                Match Profile
              </button>

              <button
                type="button"
                className="jp-secondary-button"
                onClick={handleSkillAnalysis}
                disabled={isBusy}
              >
                {operation === "skills" ? (
                  <Loader2 size={15} className="jp-job-spin" />
                ) : (
                  <Sparkles size={15} />
                )}
                Analyze Skill Gaps
              </button>

              <button
                type="button"
                className="jp-secondary-button"
                onClick={handleResumeTailoring}
                disabled={isBusy}
              >
                {operation === "tailor" ? (
                  <Loader2 size={15} className="jp-job-spin" />
                ) : (
                  <WandSparkles size={15} />
                )}
                Tailor Resume Content
              </button>
            </div>
          </section>
        </>
      )}

      {/* MATCH RESULT */}

      {match && (
        <section className="jp-job-panel">
          <div className="jp-job-panel-heading">
            <div>
              <span>04 / MATCH RESULT</span>
              <h2>Profile compatibility</h2>
            </div>

            <strong className="jp-job-match-score">{match.match_score}%</strong>
          </div>

          <div className="jp-job-match-track">
            <span style={{ width: `${match.match_score}%` }} />
          </div>

          <div className="jp-job-match-recommendation">
            {formatRecommendation(match.recommendation)}
          </div>

          <p className="jp-job-reasoning">{match.reasoning}</p>

          <div className="jp-job-result-grid">
            <div>
              <h3>Matching skills</h3>
              <div className="jp-job-tags">
                {match.matching_skills.map((skill) => (
                  <span key={skill}>{skill}</span>
                ))}
              </div>
            </div>

            <div>
              <h3>Missing skills</h3>
              <div className="jp-job-tags jp-job-tags-muted">
                {match.missing_skills.map((skill) => (
                  <span key={skill}>{skill}</span>
                ))}
              </div>
            </div>
          </div>

          <p className="jp-job-experience-match">
            Experience compatibility:{" "}
            <strong>{formatRecommendation(match.experience_match)}</strong>
          </p>
        </section>
      )}

      {/* SKILL GAPS */}

      {skillGaps && (
        <section className="jp-job-panel">
          <div className="jp-job-panel-heading">
            <div>
              <span>05 / SKILL DEVELOPMENT</span>
              <h2>Your skill gap analysis</h2>
            </div>
          </div>

          <div className="jp-job-result-grid">
            <div>
              <h3>Existing skills</h3>
              <div className="jp-job-tags">
                {skillGaps.existing_skills.map((skill) => (
                  <span key={skill}>{skill}</span>
                ))}
              </div>
            </div>

            <div>
              <h3>Missing skills</h3>
              <div className="jp-job-tags jp-job-tags-muted">
                {skillGaps.missing_skills.map((skill) => (
                  <span key={skill}>{skill}</span>
                ))}
              </div>
            </div>

            <div>
              <h3>Transferable skills</h3>
              <div className="jp-job-tags">
                {skillGaps.transferable_skills.map((skill) => (
                  <span key={skill}>{skill}</span>
                ))}
              </div>
            </div>
          </div>

          <div className="jp-job-list">
            <h3>Learning recommendations</h3>
            <ul>
              {skillGaps.learning_recommendations.map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>
          </div>
        </section>
      )}

      {/* TAILORED RESUME CONTENT */}

      {tailoredResume && (
        <section className="jp-job-panel">
          <div className="jp-job-panel-heading">
            <div>
              <span>06 / RESUME OPTIMIZATION</span>
              <h2>Tailored resume content</h2>
              <p>Review the generated content before creating a PDF version.</p>
            </div>

            <WandSparkles size={21} />
          </div>

          <div className="jp-job-list">
            <h3>Professional summary</h3>
            <p>{tailoredResume.professional_summary}</p>
          </div>

          {[
            ["Technical skills", tailoredResume.technical_skills],
            ["Experience", tailoredResume.experience_bullets],
            ["Projects", tailoredResume.project_bullets],
            ["Certifications", tailoredResume.certifications],
            ["Keywords added", tailoredResume.keywords_added],
            ["Changes made", tailoredResume.changes_summary],
          ].map(([heading, items]) => (
            <div className="jp-job-list" key={heading as string}>
              <h3>{heading as string}</h3>
              <ul>
                {(items as string[]).map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            </div>
          ))}

          <div className="jp-job-disclaimer">
            Review all generated content for accuracy before using it in an
            application. Generated content is not yet a downloadable PDF.
          </div>
        </section>
      )}
    </div>
  );
}
