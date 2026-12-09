import { useEffect, useState } from "react";

import {
  AlertCircle,
  ArrowDownToLine,
  ArrowLeft,
  CheckCircle2,
  Loader2,
  Sparkles,
  Target,
  WandSparkles,
  MapPin,
  BriefcaseBusiness,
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

import {
  generateJobTailoredResume,
  getJobById,
  matchSavedJob,
} from "../../api/jobpilot";

import type { GeneratedTailoredResume, InventoryJob } from "../../api/jobpilot";

import "./JobDetailsPage.css";

type Props = {
  jobId: string | null;
  goBack: () => void;
};

type Operation =
  | "load"
  | "analyze"
  | "match"
  | "skills"
  | "tailor"
  | "generate"
  | null;

function formatRecommendation(value: string) {
  return value.replaceAll("_", " ");
}

function createExtractedJob(record: InventoryJob): ExtractedJob {
  const extracted = record.extracted_data;

  return {
    job_title: record.job_title,
    company_name: record.company_name,
    location: record.location,
    employment_type: record.employment_type,
    experience_min: record.experience_min,
    experience_max: record.experience_max,
    salary_min: record.salary_min,
    salary_max: record.salary_max,
    currency: record.currency,

    required_skills: extracted?.required_skills ?? [],

    preferred_skills: extracted?.preferred_skills ?? [],

    responsibilities: extracted?.responsibilities ?? [],

    qualifications: extracted?.qualifications ?? [],

    description: extracted?.description ?? record.description ?? null,
  };
}

export default function JobDetailsPage({ jobId, goBack }: Props) {
  const [jobDescription, setJobDescription] = useState("");

  const [savedJob, setSavedJob] = useState<InventoryJob | null>(null);

  const [job, setJob] = useState<ExtractedJob | null>(null);

  const [match, setMatch] = useState<JobMatchResult | null>(null);

  const [matchEligible, setMatchEligible] = useState(false);

  const [skillGaps, setSkillGaps] = useState<SkillGapResult | null>(null);

  const [tailoredResume, setTailoredResume] =
    useState<TailoredResumeContent | null>(null);

  const [generatedResume, setGeneratedResume] =
    useState<GeneratedTailoredResume | null>(null);

  const [operation, setOperation] = useState<Operation>(null);

  const [error, setError] = useState("");

  // =====================================================
  // LOAD SAVED JOB
  // =====================================================

  useEffect(() => {
    let active = true;

    async function loadSavedJob() {
      if (!jobId) {
        setSavedJob(null);
        setJob(null);
        setJobDescription("");
        setMatch(null);
        setMatchEligible(false);
        setSkillGaps(null);
        setTailoredResume(null);
        setGeneratedResume(null);
        setError("");

        return;
      }

      setOperation("load");
      setError("");

      setSavedJob(null);
      setJob(null);
      setJobDescription("");
      setMatch(null);
      setMatchEligible(false);
      setSkillGaps(null);
      setTailoredResume(null);
      setGeneratedResume(null);

      try {
        const result = await getJobById(jobId);

        if (!active) return;

        setSavedJob(result);

        const extracted = createExtractedJob(result);

        setJob(extracted);

        setJobDescription(extracted.description ?? "");
      } catch (err) {
        if (!active) return;

        setError(
          err instanceof Error ? err.message : "Could not load the saved job.",
        );
      } finally {
        if (active) {
          setOperation(null);
        }
      }
    }

    void loadSavedJob();

    return () => {
      active = false;
    };
  }, [jobId]);

  // =====================================================
  // MANUAL JOB ANALYSIS
  // =====================================================

  async function handleAnalyze() {
    if (jobDescription.trim().length < 50) {
      setError("Enter a job description containing at least 50 characters.");

      return;
    }

    setError("");
    setOperation("analyze");

    setMatch(null);
    setMatchEligible(false);
    setSkillGaps(null);
    setTailoredResume(null);
    setGeneratedResume(null);

    try {
      const result = await analyzeJobDescription(jobDescription.trim());

      setJob(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Job analysis failed.");
    } finally {
      setOperation(null);
    }
  }

  // =====================================================
  // JOB MATCHING
  // =====================================================

  async function handleMatch() {
    if (!job) return;

    setError("");
    setOperation("match");

    setGeneratedResume(null);
    setMatchEligible(false);

    try {
      let result: JobMatchResult;

      if (jobId && savedJob) {
        // Persisted match for saved jobs.
        // Required by the automatic PDF-generation service.

        const response = await matchSavedJob(jobId);

        result = response.match;

        setMatchEligible(response.auto_tailoring.eligible);
      } else {
        // Temporary match for manually analysed jobs.
        // This does not enable automatic PDF generation.

        result = await matchJobToProfile(job);
      }

      setMatch(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Job matching failed.");
    } finally {
      setOperation(null);
    }
  }

  // =====================================================
  // SKILL GAP ANALYSIS
  // =====================================================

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

  // =====================================================
  // RESUME CONTENT PREVIEW
  // =====================================================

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

  // =====================================================
  // GENERATE AND SAVE PDF
  // =====================================================

  async function handleGenerateResume() {
    if (!jobId || !savedJob) {
      setError("Open a saved job before generating a downloadable resume.");

      return;
    }

    if (!match || !matchEligible) {
      setError(
        "Run job matching first. This job must meet the resume tailoring threshold.",
      );

      return;
    }

    setError("");
    setOperation("generate");

    try {
      const result = await generateJobTailoredResume(jobId);

      setGeneratedResume(result);

      // Use the saved generated content for the preview.
      setTailoredResume(result.tailored_content);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Resume PDF generation failed.",
      );
    } finally {
      setOperation(null);
    }
  }

  const isBusy = operation !== null;

  const canGeneratePdf =
    Boolean(jobId) && Boolean(savedJob) && Boolean(match) && matchEligible;

  // =====================================================
  // RENDER
  // =====================================================

  return (
    <div className="jp-page jp-job-details">
      <button
        type="button"
        className="jp-job-back"
        onClick={goBack}
        disabled={isBusy}
      >
        <ArrowLeft size={15} />
        Back to Discover Jobs
      </button>

      <JobPilotPageHeader
        eyebrow="OPPORTUNITIES / JOB DETAILS"
        title="Job intelligence."
        description="Evaluate opportunities against your saved Career Profile."
      />

      {/* LOADING */}

      {operation === "load" && (
        <div className="jp-job-panel">
          <Loader2 size={20} className="jp-job-spin" />

          <p>Loading saved job details...</p>
        </div>
      )}

      {/* ERROR */}

      {error && (
        <div className="jp-job-error">
          <AlertCircle size={17} />
          <span>{error}</span>
        </div>
      )}

      {/* SAVED JOB HEADER */}

      {savedJob && (
        <section className="jp-job-panel">
          <div className="jp-job-panel-heading">
            <div>
              <span>SAVED OPPORTUNITY</span>

              <h2>{savedJob.job_title}</h2>

              <p>{savedJob.company_name || "Company not identified"}</p>
            </div>

            <BriefcaseBusiness size={21} />
          </div>

          <div className="jp-discovery-meta">
            {savedJob.location && (
              <span>
                <MapPin size={13} />
                {savedJob.location}
              </span>
            )}

            {savedJob.employment_type && (
              <span>{savedJob.employment_type}</span>
            )}

            {savedJob.source && <span>Source: {savedJob.source}</span>}
          </div>

          {savedJob.source_url && (
            <a
              href={savedJob.source_url}
              target="_blank"
              rel="noopener noreferrer"
              className="jp-discovery-external"
              style={{
                display: "inline-flex",
                width: "auto",
                padding: "8px 12px",
                marginTop: "12px",
                textDecoration: "none",
                fontSize: "10px",
              }}
            >
              Open original job posting
            </a>
          )}
        </section>
      )}

      {/* JOB DESCRIPTION */}

      {operation !== "load" && (
        <section className="jp-job-panel">
          <div className="jp-job-panel-heading">
            <div>
              <span>01 / JOB INPUT</span>

              <h2>Job description</h2>

              <p>
                {savedJob
                  ? "Loaded from your saved opportunity."
                  : "Paste a complete job description to begin."}
              </p>
            </div>

            <Sparkles size={21} />
          </div>

          <textarea
            className="jp-job-description-input"
            value={jobDescription}
            onChange={(event) => {
              setJobDescription(event.target.value);

              if (savedJob) {
                setSavedJob(null);
                setJob(null);
                setMatch(null);
                setMatchEligible(false);
                setSkillGaps(null);
                setTailoredResume(null);
                setGeneratedResume(null);
              }
            }}
            placeholder="Paste the job description here..."
            maxLength={30000}
            disabled={isBusy}
          />

          <div className="jp-job-input-footer">
            <span>
              {jobDescription.length.toLocaleString("en-IN")} / 30,000
            </span>

            <button
              type="button"
              className="jp-primary-button"
              onClick={() => void handleAnalyze()}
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
      )}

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
                  {job.required_skills.length > 0 ? (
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
                  {job.preferred_skills.length > 0 ? (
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
                onClick={() => void handleMatch()}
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
                onClick={() => void handleSkillAnalysis()}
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
                onClick={() => void handleResumeTailoring()}
                disabled={isBusy}
              >
                {operation === "tailor" ? (
                  <Loader2 size={15} className="jp-job-spin" />
                ) : (
                  <WandSparkles size={15} />
                )}
                Preview Tailored Content
              </button>
            </div>

            {/* PDF GENERATION */}

            <div className="jp-job-list">
              <h3>Generate your application-ready resume</h3>

              <p>
                Generate a tailored PDF using your saved Career Profile and this
                job's persisted match result. The PDF will be saved to Resume
                Studio.
              </p>

              <button
                type="button"
                className="jp-primary-button"
                onClick={() => void handleGenerateResume()}
                disabled={isBusy || !canGeneratePdf}
              >
                {operation === "generate" ? (
                  <Loader2 size={15} className="jp-job-spin" />
                ) : (
                  <ArrowDownToLine size={15} />
                )}

                {operation === "generate"
                  ? "Generating PDF..."
                  : "Generate & Save PDF"}
              </button>

              {!savedJob && (
                <div className="jp-job-disclaimer">
                  Save or open a discovered job to enable automatic PDF
                  generation.
                </div>
              )}

              {savedJob && !match && (
                <div className="jp-job-disclaimer">
                  Run Match Profile before generating your PDF.
                </div>
              )}

              {savedJob && match && !matchEligible && (
                <div className="jp-job-disclaimer">
                  This job does not currently meet the automatic
                  resume-generation eligibility threshold.
                </div>
              )}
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
            <span
              style={{
                width: `${Math.max(0, Math.min(100, match.match_score))}%`,
              }}
            />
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

          {savedJob && (
            <div className="jp-job-disclaimer">
              {matchEligible
                ? "This opportunity meets the resume-generation eligibility threshold."
                : "This opportunity does not currently meet the resume-generation eligibility threshold."}
            </div>
          )}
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

      {/* GENERATED PDF RESULT */}

      {generatedResume && (
        <section className="jp-job-panel">
          <div className="jp-job-panel-heading">
            <div>
              <span>06 / PDF GENERATION</span>

              <h2>Your tailored resume is ready</h2>

              <p>{generatedResume.company_name}</p>
            </div>

            <CheckCircle2 size={21} />
          </div>

          <div className="jp-job-facts">
            <div>
              <span>FILE NAME</span>

              <strong>{generatedResume.original_filename}</strong>
            </div>

            <div>
              <span>FILE SIZE</span>

              <strong>
                {(generatedResume.size_bytes / 1024).toFixed(1)} KB
              </strong>
            </div>

            <div>
              <span>MATCH SCORE</span>

              <strong>{generatedResume.match_score}%</strong>
            </div>
          </div>

          <div className="jp-job-disclaimer">
            {generatedResume.cached
              ? "Your existing tailored resume was reused because your Career Profile has not changed."
              : "Your tailored PDF has been generated and saved to private Supabase Storage."}
          </div>

          {generatedResume.signed_url ? (
            <a
              href={generatedResume.signed_url}
              target="_blank"
              rel="noopener noreferrer"
              className="jp-primary-button"
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: "8px",
                marginTop: "16px",
                textDecoration: "none",
              }}
            >
              <ArrowDownToLine size={16} />
              Download PDF
            </a>
          ) : (
            <div className="jp-job-error">
              <AlertCircle size={17} />

              <span>
                The PDF was saved, but the server did not return a download
                link. Refresh and try again.
              </span>
            </div>
          )}
        </section>
      )}

      {/* TAILORED RESUME CONTENT PREVIEW */}

      {tailoredResume && (
        <section className="jp-job-panel">
          <div className="jp-job-panel-heading">
            <div>
              <span>07 / RESUME OPTIMIZATION</span>

              <h2>Tailored resume content</h2>

              <p>Review the generated content before using it.</p>
            </div>

            <WandSparkles size={21} />
          </div>

          <div className="jp-job-list">
            <h3>Professional summary</h3>

            <p>{tailoredResume.professional_summary}</p>
          </div>

          <div className="jp-job-list">
            <h3>Technical skills</h3>

            <div className="jp-job-tags">
              {tailoredResume.technical_skills.map((skill) => (
                <span key={skill}>{skill}</span>
              ))}
            </div>
          </div>

          {/* EXPERIENCE */}

          {tailoredResume.experience.map((experience, index) => (
            <div className="jp-job-list" key={`${experience.company}-${index}`}>
              <h3>{experience.role}</h3>

              <p>{experience.company}</p>

              <ul>
                {experience.bullets.map((bullet, bulletIndex) => (
                  <li key={bulletIndex}>{bullet}</li>
                ))}
              </ul>
            </div>
          ))}

          {/* PROJECTS */}

          {tailoredResume.projects.map((project, index) => (
            <div className="jp-job-list" key={`${project.name}-${index}`}>
              <h3>{project.name}</h3>

              <ul>
                {project.bullets.map((bullet, bulletIndex) => (
                  <li key={bulletIndex}>{bullet}</li>
                ))}
              </ul>
            </div>
          ))}

          {/* CERTIFICATIONS */}

          <div className="jp-job-list">
            <h3>Certifications</h3>

            <ul>
              {tailoredResume.certifications.map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>
          </div>

          {/* KEYWORDS */}

          <div className="jp-job-list">
            <h3>Keywords added</h3>

            <div className="jp-job-tags">
              {tailoredResume.keywords_added.map((item) => (
                <span key={item}>{item}</span>
              ))}
            </div>
          </div>

          {/* CHANGES */}

          <div className="jp-job-list">
            <h3>Changes made</h3>

            <ul>
              {tailoredResume.changes_summary.map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>
          </div>

          {!generatedResume && (
            <div className="jp-job-disclaimer">
              This is a content preview. Use Generate & Save PDF above to create
              the downloadable document.
            </div>
          )}
        </section>
      )}
    </div>
  );
}
