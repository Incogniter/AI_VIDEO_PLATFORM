import { useCallback, useEffect, useState } from "react";

import {
  Search,
  ExternalLink,
  RefreshCw,
  MapPin,
  BriefcaseBusiness,
  AlertCircle,
  CheckCircle2,
  Sparkles,
  Plus,
} from "lucide-react";

import JobPilotPageHeader from "../../components/JobPilot/JobPilotPageHeader";

import { analyzeJobDescription } from "../../api/jobpilotAI";

import type { ExtractedJob } from "../../api/jobpilotAI";

import { getDiscoveredJobs, importJob } from "../../api/jobpilot";

import type { InventoryJob } from "../../api/jobpilot";

import "./JobPilotPage.css";

type Props = {
  openJob: (jobId: string) => void;
};

function formatSalary(
  min: number | null | undefined,
  max: number | null | undefined,
  currency: string | null | undefined,
): string {
  if (min == null && max == null) {
    return "Salary not disclosed";
  }

  const formatter = new Intl.NumberFormat("en-IN", {
    maximumFractionDigits: 0,
  });

  const prefix =
    currency?.toUpperCase() === "INR"
      ? "₹"
      : currency
        ? `${currency.toUpperCase()} `
        : "";

  if (min != null && max != null) {
    return `${prefix}${formatter.format(min)} – ${prefix}${formatter.format(max)}`;
  }

  return `${prefix}${formatter.format(min ?? max ?? 0)}`;
}

function formatDate(date: string | null | undefined): string | null {
  if (!date) return null;

  const parsed = new Date(date);

  if (Number.isNaN(parsed.getTime())) {
    return null;
  }

  return parsed.toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

export default function DiscoverJobsPage({ openJob }: Props) {
  const [description, setDescription] = useState("");

  const [sourceUrl, setSourceUrl] = useState("");

  const [analyzedJob, setAnalyzedJob] = useState<ExtractedJob | null>(null);

  const [inventory, setInventory] = useState<InventoryJob[]>([]);

  const [loadingInventory, setLoadingInventory] = useState(true);

  const [analyzing, setAnalyzing] = useState(false);

  const [importing, setImporting] = useState(false);

  const [error, setError] = useState("");

  const [message, setMessage] = useState("");

  // =====================================================
  // LOAD JOB INVENTORY
  // =====================================================

  const loadInventory = useCallback(async () => {
    setLoadingInventory(true);

    try {
      const response = await getDiscoveredJobs(100, 0);

      setInventory(response.jobs ?? []);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not load your job inventory.",
      );
    } finally {
      setLoadingInventory(false);
    }
  }, []);

  useEffect(() => {
    void loadInventory();
  }, [loadInventory]);

  // =====================================================
  // ANALYZE JOB DESCRIPTION
  // =====================================================

  const analyzeJob = async () => {
    if (description.trim().length < 50) {
      setError("Enter a job description containing at least 50 characters.");

      return;
    }

    setError("");
    setMessage("");

    setAnalyzing(true);

    setAnalyzedJob(null);

    try {
      const result = await analyzeJobDescription(description.trim());

      setAnalyzedJob(result);

      setMessage("Job description analyzed successfully.");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to analyze this job description.",
      );
    } finally {
      setAnalyzing(false);
    }
  };

  // =====================================================
  // IMPORT JOB
  // =====================================================

  const handleImportJob = async () => {
    if (!analyzedJob) {
      return;
    }

    setError("");
    setMessage("");

    setImporting(true);

    try {
      await importJob(analyzedJob, sourceUrl.trim() || undefined);

      setMessage("Job successfully imported into your inventory.");

      setDescription("");

      setSourceUrl("");

      setAnalyzedJob(null);

      await loadInventory();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to import this job.",
      );
    } finally {
      setImporting(false);
    }
  };

  // =====================================================
  // JOB CARD
  // =====================================================

  const renderJobCard = (job: InventoryJob) => {
    const salary = formatSalary(job.salary_min, job.salary_max, job.currency);

    const postedDate = formatDate(job.posted_at ?? job.created_at);

    return (
      <article className="jp-discovery-card" key={job.id}>
        <div className="jp-discovery-card-main">
          <div className="jp-discovery-company-icon">
            <BriefcaseBusiness size={19} />
          </div>

          <div className="jp-discovery-job-info">
            <h3>{job.job_title}</h3>

            <div className="jp-discovery-meta">
              {job.company_name && <span>{job.company_name}</span>}

              {job.location && (
                <span>
                  <MapPin size={12} />
                  {job.location}
                </span>
              )}

              {postedDate && <span>{postedDate}</span>}
            </div>

            <div className="jp-discovery-salary">{salary}</div>

            <span className="jp-discovery-saved">
              <CheckCircle2 size={12} />
              Imported into JobPilot
            </span>
          </div>
        </div>

        <div className="jp-discovery-actions">
          <button
            type="button"
            className="jp-secondary-button"
            onClick={() => openJob(job.id)}
          >
            View details
          </button>

          {job.source_url && (
            <a
              className="jp-discovery-external"
              href={job.source_url}
              target="_blank"
              rel="noopener noreferrer"
              aria-label={`Open original posting for ${job.job_title}`}
              title="Open original job posting"
            >
              <ExternalLink size={15} />
            </a>
          )}
        </div>
      </article>
    );
  };

  // =====================================================
  // RENDER
  // =====================================================

  return (
    <div className="jp-page jp-discovery-page">
      <JobPilotPageHeader
        eyebrow="OPPORTUNITIES / DISCOVERY"
        title="Discover jobs."
        description="Import opportunities from company career pages and other job sources using AI-powered job analysis."
      />

      {/* =================================================
          MANUAL JOB IMPORT
      ================================================= */}

      <section className="jp-discovery-search">
        <div className="jp-section-title">
          <div>
            <span>JOB IMPORT</span>

            <h2>Add a job opportunity</h2>
          </div>

          <Sparkles size={20} />
        </div>

        <div className="jp-manual-import-form">
          <label>
            Original job posting URL
            <input
              type="url"
              value={sourceUrl}
              onChange={(event) => setSourceUrl(event.target.value)}
              placeholder="https://careers.company.com/jobs/123"
              disabled={analyzing || importing}
            />
          </label>

          <label>
            Job description
            <textarea
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="Paste the complete job description here..."
              maxLength={30000}
              disabled={analyzing || importing}
            />
            <small>
              {description.length.toLocaleString("en-IN")} / 30,000 characters
            </small>
          </label>

          <div className="jp-discovery-import-actions">
            <button
              type="button"
              className="jp-primary-button"
              onClick={() => void analyzeJob()}
              disabled={
                analyzing || importing || description.trim().length < 50
              }
            >
              {analyzing ? (
                <RefreshCw size={15} className="jp-spin" />
              ) : (
                <Sparkles size={15} />
              )}

              {analyzing ? "Analyzing..." : "Analyze job description"}
            </button>
          </div>
        </div>
      </section>

      {/* =================================================
          FEEDBACK
      ================================================= */}

      {error && (
        <div className="jp-discovery-alert error">
          <AlertCircle size={16} />

          <span>{error}</span>
        </div>
      )}

      {message && (
        <div className="jp-discovery-alert success">
          <CheckCircle2 size={16} />

          <span>{message}</span>
        </div>
      )}

      {/* =================================================
          ANALYZED JOB PREVIEW
      ================================================= */}

      {analyzedJob && (
        <section className="jp-section">
          <div className="jp-section-title">
            <div>
              <span>AI ANALYSIS</span>

              <h2>Extracted job information</h2>
            </div>

            <CheckCircle2 size={20} />
          </div>

          <article className="jp-discovery-card">
            <div className="jp-discovery-card-main">
              <div className="jp-discovery-company-icon">
                <BriefcaseBusiness size={19} />
              </div>

              <div className="jp-discovery-job-info">
                <h3>{analyzedJob.job_title}</h3>

                <div className="jp-discovery-meta">
                  {analyzedJob.company_name && (
                    <span>{analyzedJob.company_name}</span>
                  )}

                  {analyzedJob.location && (
                    <span>
                      <MapPin size={12} />
                      {analyzedJob.location}
                    </span>
                  )}
                </div>

                <div className="jp-discovery-salary">
                  {formatSalary(
                    analyzedJob.salary_min,
                    analyzedJob.salary_max,
                    analyzedJob.currency,
                  )}
                </div>
              </div>
            </div>
          </article>

          {/* JOB FACTS */}

          <div className="jp-job-facts">
            <div>
              <span>EMPLOYMENT TYPE</span>

              <strong>{analyzedJob.employment_type || "Not specified"}</strong>
            </div>

            <div>
              <span>EXPERIENCE</span>

              <strong>
                {analyzedJob.experience_min != null ||
                analyzedJob.experience_max != null
                  ? `${analyzedJob.experience_min ?? "?"}–${analyzedJob.experience_max ?? "?"} years`
                  : "Not specified"}
              </strong>
            </div>

            <div>
              <span>REQUIRED SKILLS</span>

              <strong>{analyzedJob.required_skills.length}</strong>
            </div>
          </div>

          {/* SKILLS */}

          <div className="jp-job-skill-groups">
            <div>
              <h3>Required skills</h3>

              <div className="jp-job-tags">
                {analyzedJob.required_skills.length > 0 ? (
                  analyzedJob.required_skills.map((skill) => (
                    <span key={skill}>{skill}</span>
                  ))
                ) : (
                  <small>No skills extracted</small>
                )}
              </div>
            </div>

            <div>
              <h3>Preferred skills</h3>

              <div className="jp-job-tags jp-job-tags-muted">
                {analyzedJob.preferred_skills.length > 0 ? (
                  analyzedJob.preferred_skills.map((skill) => (
                    <span key={skill}>{skill}</span>
                  ))
                ) : (
                  <small>No preferred skills extracted</small>
                )}
              </div>
            </div>
          </div>

          {/* RESPONSIBILITIES */}

          {analyzedJob.responsibilities.length > 0 && (
            <div className="jp-job-list">
              <h3>Responsibilities</h3>

              <ul>
                {analyzedJob.responsibilities.map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            </div>
          )}

          {/* QUALIFICATIONS */}

          {analyzedJob.qualifications.length > 0 && (
            <div className="jp-job-list">
              <h3>Qualifications</h3>

              <ul>
                {analyzedJob.qualifications.map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            </div>
          )}

          {/* IMPORT */}

          <div className="jp-discovery-import-actions">
            <button
              type="button"
              className="jp-primary-button"
              onClick={() => void handleImportJob()}
              disabled={importing || analyzing}
            >
              {importing ? (
                <RefreshCw size={15} className="jp-spin" />
              ) : (
                <Plus size={15} />
              )}

              {importing ? "Importing..." : "Import into JobPilot"}
            </button>

            <button
              type="button"
              className="jp-secondary-button"
              onClick={() => {
                setAnalyzedJob(null);
                setError("");
                setMessage("");
              }}
              disabled={importing}
            >
              Discard
            </button>
          </div>
        </section>
      )}

      {/* =================================================
          JOB INVENTORY
      ================================================= */}

      <section className="jp-section">
        <div className="jp-section-title">
          <div>
            <span>YOUR INVENTORY</span>

            <h2>Imported opportunities</h2>
          </div>

          <button
            type="button"
            className="jp-secondary-button"
            onClick={() => void loadInventory()}
            disabled={loadingInventory}
          >
            <RefreshCw
              size={14}
              className={loadingInventory ? "jp-spin" : ""}
            />
            Refresh
          </button>
        </div>

        {loadingInventory ? (
          <div className="jp-empty-state">
            <RefreshCw size={19} className="jp-spin" />

            <p>Loading your job inventory...</p>
          </div>
        ) : inventory.length > 0 ? (
          <div className="jp-discovery-list">
            {inventory.map(renderJobCard)}
          </div>
        ) : (
          <div className="jp-empty-state">
            <Search size={28} />

            <h3>No imported jobs yet</h3>

            <p>
              Paste a job description above to analyze and import your first
              opportunity.
            </p>
          </div>
        )}
      </section>

      <p className="jp-discovery-attribution">
        JobPilot supports manual job imports. Always review the original posting
        and its application requirements before applying.
      </p>
    </div>
  );
}
