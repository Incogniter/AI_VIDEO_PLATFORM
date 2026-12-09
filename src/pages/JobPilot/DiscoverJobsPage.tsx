import { useCallback, useEffect, useState } from "react";

import {
  Search,
  ExternalLink,
  Bookmark,
  RefreshCw,
  MapPin,
  BriefcaseBusiness,
  AlertCircle,
  CheckCircle2,
} from "lucide-react";

import JobPilotPageHeader from "../../components/JobPilot/JobPilotPageHeader";

import {
  discoverJobs,
  getDiscoveredJobs,
  saveDiscoveredJob,
} from "../../api/jobpilot";

import type { DiscoveredJob, InventoryJob } from "../../api/jobpilot";

import "./DiscoverJobsPage.css";

type Props = {
  openJob: (jobId: string) => void;
};

type Filters = {
  query: string;
  location: string;
  employment_type: string;
  work_mode: string;
  days_old: number;
};

const PAGE_SIZE = 20;
const MAX_PAGE = 5;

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

function getJobCompany(job: DiscoveredJob | InventoryJob): string | null {
  return "company" in job ? job.company : job.company_name;
}

function getJobTitle(job: DiscoveredJob | InventoryJob): string {
  return "title" in job ? job.title : job.job_title;
}

function getJobId(
  job: DiscoveredJob | InventoryJob,
  isSearchResult: boolean,
): string {
  return isSearchResult
    ? (job as DiscoveredJob).job_id
    : (job as InventoryJob).id;
}

function getJobSourceUrl(job: DiscoveredJob | InventoryJob): string | null {
  return job.source_url ?? null;
}

function getJobSalary(job: DiscoveredJob | InventoryJob): string {
  return formatSalary(job.salary_min, job.salary_max, job.currency);
}

function isInventoryJob(
  job: DiscoveredJob | InventoryJob,
): job is InventoryJob {
  return "job_title" in job;
}

export default function DiscoverJobsPage({ openJob }: Props) {
  const [filters, setFilters] = useState<Filters>({
    query: "",
    location: "Bengaluru",
    employment_type: "any",
    work_mode: "any",
    days_old: 30,
  });

  const [jobs, setJobs] = useState<DiscoveredJob[]>([]);
  const [inventory, setInventory] = useState<InventoryJob[]>([]);

  const [loading, setLoading] = useState(false);
  const [loadingInventory, setLoadingInventory] = useState(true);

  const [savingJob, setSavingJob] = useState<string | null>(null);

  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const [totalAvailable, setTotalAvailable] = useState(0);
  const [imported, setImported] = useState(0);
  const [duplicates, setDuplicates] = useState(0);

  const [page, setPage] = useState(1);

  const loadInventory = useCallback(async () => {
    setLoadingInventory(true);

    try {
      const response = await getDiscoveredJobs(50, 0);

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

  const updateFilter = (key: keyof Filters, value: string | number) => {
    setFilters((previous) => ({
      ...previous,
      [key]: value,
    }));
  };

  const searchJobs = async (requestedPage = 1) => {
    if (filters.query.trim().length < 2) {
      setError("Enter at least two characters to search.");
      return;
    }

    setLoading(true);
    setError("");
    setMessage("");

    try {
      const response = await discoverJobs({
        query: filters.query.trim(),
        location: filters.location.trim() || undefined,
        page: requestedPage,
        per_page: PAGE_SIZE,
        days_old: filters.days_old,
        employment_type:
          filters.employment_type === "any"
            ? undefined
            : filters.employment_type,
        work_mode: filters.work_mode === "any" ? undefined : filters.work_mode,
      });

      setJobs(response.jobs ?? []);
      setTotalAvailable(response.total_available ?? 0);
      setImported(response.imported ?? 0);
      setDuplicates(response.duplicates ?? 0);
      setPage(requestedPage);

      setMessage(
        `${response.imported ?? 0} new jobs imported, ${
          response.duplicates ?? 0
        } duplicates found.`,
      );

      await loadInventory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to search jobs.");
    } finally {
      setLoading(false);
    }
  };

  const saveJob = async (jobId: string) => {
    setSavingJob(jobId);
    setError("");
    setMessage("");

    try {
      await saveDiscoveredJob(jobId);

      setJobs((previous) => previous.filter((job) => job.job_id !== jobId));

      setMessage("Job saved successfully.");

      await loadInventory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save this job.");
    } finally {
      setSavingJob(null);
    }
  };

  const renderJobCard = (
    job: DiscoveredJob | InventoryJob,
    isSearchResult: boolean,
  ) => {
    const id = getJobId(job, isSearchResult);
    const title = getJobTitle(job);
    const company = getJobCompany(job);
    const location = job.location;
    const sourceUrl = getJobSourceUrl(job);
    const salary = getJobSalary(job);

    const alreadySaved = isInventoryJob(job) && Boolean(job.is_saved);

    const postedDate =
      "posted_at" in job
        ? formatDate(job.posted_at)
        : formatDate(job.created_at);

    return (
      <article
        className="jp-discovery-card"
        key={`${id}-${isSearchResult ? "search" : "inventory"}`}
      >
        <div className="jp-discovery-card-main">
          <div className="jp-discovery-company-icon">
            <BriefcaseBusiness size={19} />
          </div>

          <div className="jp-discovery-job-info">
            <h3>{title}</h3>

            <div className="jp-discovery-meta">
              {company && <span>{company}</span>}

              {location && (
                <span>
                  <MapPin size={12} />
                  {location}
                </span>
              )}

              {postedDate && <span>{postedDate}</span>}
            </div>

            <div className="jp-discovery-salary">{salary}</div>

            {isSearchResult && (
              <small className="jp-discovery-source">
                Adzuna listing · Description may be incomplete
              </small>
            )}

            {!isSearchResult && alreadySaved && (
              <span className="jp-discovery-saved">
                <CheckCircle2 size={12} />
                Saved to your opportunities
              </span>
            )}
          </div>
        </div>

        <div className="jp-discovery-actions">
          <button
            type="button"
            className="jp-secondary-button"
            onClick={() => openJob(id)}
          >
            View details
          </button>

          {isSearchResult && (
            <button
              type="button"
              className="jp-secondary-button"
              disabled={savingJob === id}
              onClick={() => void saveJob(id)}
            >
              {savingJob === id ? (
                <RefreshCw size={14} className="jp-spin" />
              ) : (
                <Bookmark size={14} />
              )}

              {savingJob === id ? "Saving..." : "Save"}
            </button>
          )}

          {sourceUrl && (
            <a
              className="jp-discovery-external"
              href={sourceUrl}
              target="_blank"
              rel="noopener noreferrer"
              aria-label={`Open original posting for ${title}`}
              title="Open original job posting"
            >
              <ExternalLink size={15} />
            </a>
          )}
        </div>
      </article>
    );
  };

  return (
    <div className="jp-page jp-discovery-page">
      <JobPilotPageHeader
        eyebrow="OPPORTUNITIES / DISCOVERY"
        title="Discover jobs."
        description="Search job opportunities and import them directly into your JobPilot inventory."
      />

      {/* SEARCH FILTERS */}

      <section className="jp-discovery-search">
        <div className="jp-discovery-search-grid">
          <label>
            Job title or skills
            <input
              value={filters.query}
              onChange={(event) => updateFilter("query", event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  void searchJobs(1);
                }
              }}
              placeholder="Python FastAPI React Developer"
            />
          </label>

          <label>
            Location
            <input
              value={filters.location}
              onChange={(event) => updateFilter("location", event.target.value)}
              placeholder="Bengaluru, India"
            />
          </label>

          <label>
            Employment type
            <select
              value={filters.employment_type}
              onChange={(event) =>
                updateFilter("employment_type", event.target.value)
              }
            >
              <option value="any">Any type</option>
              <option value="full_time">Full-time</option>
              <option value="part_time">Part-time</option>
              <option value="permanent">Permanent</option>
              <option value="contract">Contract</option>
            </select>
          </label>

          <label>
            Work mode
            <select
              value={filters.work_mode}
              onChange={(event) =>
                updateFilter("work_mode", event.target.value)
              }
            >
              <option value="any">Any mode</option>
              <option value="remote">Remote</option>
              <option value="hybrid">Hybrid</option>
              <option value="onsite">Onsite</option>
            </select>
          </label>

          <label>
            Posted within
            <select
              value={filters.days_old}
              onChange={(event) =>
                updateFilter("days_old", Number(event.target.value))
              }
            >
              <option value={7}>7 days</option>
              <option value={14}>14 days</option>
              <option value={30}>30 days</option>
              <option value={60}>60 days</option>
              <option value={90}>90 days</option>
            </select>
          </label>

          <button
            type="button"
            className="jp-primary-button jp-discovery-search-button"
            disabled={loading}
            onClick={() => void searchJobs(1)}
          >
            {loading ? (
              <RefreshCw size={15} className="jp-spin" />
            ) : (
              <Search size={15} />
            )}

            {loading ? "Searching..." : "Search jobs"}
          </button>
        </div>
      </section>

      {/* FEEDBACK */}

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

      {/* SEARCH RESULTS */}

      {(jobs.length > 0 || loading) && (
        <section className="jp-section">
          <div className="jp-section-title">
            <div>
              <span>LIVE DISCOVERY</span>

              <h2>
                {totalAvailable.toLocaleString("en-IN")} opportunities found
              </h2>
            </div>

            <span className="jp-discovery-result-count">
              {imported} imported · {duplicates} duplicates
            </span>
          </div>

          {loading ? (
            <div className="jp-empty-state">
              <RefreshCw size={22} className="jp-spin" />
              <p>Searching available opportunities...</p>
            </div>
          ) : (
            <div className="jp-discovery-list">
              {jobs.map((job) => renderJobCard(job, true))}
            </div>
          )}

          {!loading && jobs.length > 0 && (
            <div className="jp-discovery-pagination">
              <button
                type="button"
                className="jp-secondary-button"
                disabled={page <= 1}
                onClick={() => void searchJobs(page - 1)}
              >
                Previous
              </button>

              <span>Page {page}</span>

              <button
                type="button"
                className="jp-secondary-button"
                disabled={
                  jobs.length < PAGE_SIZE ||
                  page >= MAX_PAGE ||
                  page * PAGE_SIZE >= totalAvailable
                }
                onClick={() => void searchJobs(page + 1)}
              >
                Next
              </button>
            </div>
          )}

          {!loading && jobs.length === 0 && (
            <div className="jp-empty-state">
              No matching opportunities were returned for this page.
            </div>
          )}
        </section>
      )}

      {/* INVENTORY */}

      <section className="jp-section">
        <div className="jp-section-title">
          <div>
            <span>YOUR INVENTORY</span>
            <h2>Discovered opportunities</h2>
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
            Loading your job inventory...
          </div>
        ) : inventory.length > 0 ? (
          <div className="jp-discovery-list">
            {inventory.map((job) => renderJobCard(job, false))}
          </div>
        ) : (
          <div className="jp-empty-state">
            <Search size={28} />

            <h3>No jobs in your inventory yet</h3>

            <p>
              Search for a role above. Discovered jobs will appear in your
              JobPilot inventory.
            </p>
          </div>
        )}
      </section>

      {/* ATTRIBUTION */}

      <p className="jp-discovery-attribution">
        Job listings provided by Adzuna. Open the original posting to review the
        complete job description and application requirements.
      </p>
    </div>
  );
}
