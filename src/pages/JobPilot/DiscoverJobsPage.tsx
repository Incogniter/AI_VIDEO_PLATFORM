import { useCallback, useEffect, useMemo, useState } from "react";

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
  CalendarDays,
  Globe,
  Filter,
  X,
  ArrowUpDown,
} from "lucide-react";

import JobPilotPageHeader from "../../components/JobPilot/JobPilotPageHeader";

import { analyzeJobDescription } from "../../api/jobpilotAI";

import type { ExtractedJob } from "../../api/jobpilotAI";

import {
  getDiscoveredJobs,
  importJob,
  discoverPublicJobs,
  importPublicDiscoveredJob,
} from "../../api/jobpilot";

import type {
  InventoryJob,
  PublicDiscoveredJob,
  JobDiscoveryResponse,
} from "../../api/jobpilot";

import "./JobPilotPage.css";

// =====================================================
// TYPES
// =====================================================

type Props = {
  openJob: (jobId: string) => void;
};

type PersistedDiscoveryState = {
  postedAfter: string;
  postedBefore: string;
  discovery: JobDiscoveryResponse | null;
  importedUrls: string[];
  description: string;
  sourceUrl: string;
  analyzedJob: ExtractedJob | null;
};

type WorkMode = "remote" | "hybrid" | "onsite" | "unspecified";

type DiscoveryFilters = {
  keyword: string;
  location: string;
  source: string;
  dateStatus: "all" | "verified" | "unverified";
  workMode: "all" | WorkMode;
  importStatus: "all" | "imported" | "not-imported";
  sort: "newest" | "oldest" | "title";
};

const STORAGE_KEY = "jobpilot-discovery-state";

// =====================================================
// DATE HELPERS
// =====================================================

function getLocalDate(date: Date): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");

  return `${year}-${month}-${day}`;
}

function getDefaultStartDate(): string {
  const date = new Date();
  date.setDate(date.getDate() - 7);

  return getLocalDate(date);
}

function getDefaultEndDate(): string {
  return getLocalDate(new Date());
}

function parseDate(value: string | null | undefined): number | null {
  if (!value) return null;

  const timestamp = new Date(value).getTime();

  return Number.isNaN(timestamp) ? null : timestamp;
}

function formatDate(value: string | null | undefined): string {
  if (!value) return "Publication date unavailable";

  const parsed = new Date(value);

  if (Number.isNaN(parsed.getTime())) {
    return "Publication date unavailable";
  }

  return parsed.toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

// =====================================================
// STORAGE HELPERS
// =====================================================

function getDefaultDiscoveryState(): PersistedDiscoveryState {
  return {
    postedAfter: getDefaultStartDate(),
    postedBefore: getDefaultEndDate(),
    discovery: null,
    importedUrls: [],
    description: "",
    sourceUrl: "",
    analyzedJob: null,
  };
}

function readPersistedDiscoveryState(): PersistedDiscoveryState {
  const defaults = getDefaultDiscoveryState();

  try {
    const stored = window.sessionStorage.getItem(STORAGE_KEY);

    if (!stored) return defaults;

    const parsed = JSON.parse(stored) as Partial<PersistedDiscoveryState>;

    return {
      postedAfter:
        typeof parsed.postedAfter === "string"
          ? parsed.postedAfter
          : defaults.postedAfter,

      postedBefore:
        typeof parsed.postedBefore === "string"
          ? parsed.postedBefore
          : defaults.postedBefore,

      discovery:
        parsed.discovery &&
        typeof parsed.discovery === "object" &&
        Array.isArray(parsed.discovery.jobs)
          ? parsed.discovery
          : null,

      importedUrls: Array.isArray(parsed.importedUrls)
        ? parsed.importedUrls.filter(
            (url): url is string => typeof url === "string",
          )
        : [],

      description:
        typeof parsed.description === "string" ? parsed.description : "",

      sourceUrl: typeof parsed.sourceUrl === "string" ? parsed.sourceUrl : "",

      analyzedJob:
        parsed.analyzedJob && typeof parsed.analyzedJob === "object"
          ? parsed.analyzedJob
          : null,
    };
  } catch {
    return defaults;
  }
}

function persistDiscoveryState(state: PersistedDiscoveryState): void {
  try {
    window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    // Session storage may be unavailable or full.
  }
}

// =====================================================
// FORMATTING HELPERS
// =====================================================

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

function getErrorMessage(error: unknown): string {
  if (error instanceof Error) {
    return error.message;
  }

  return "Something went wrong. Please try again.";
}

function normalizeText(value: string | null | undefined): string {
  return (value ?? "").trim().toLowerCase();
}

// =====================================================
// WORK MODE DETECTION
// Best-effort inference from unstructured text.
// =====================================================

function detectWorkMode(job: PublicDiscoveredJob): WorkMode {
  const text = normalizeText(`${job.title} ${job.description}`);

  const remotePatterns = [
    /\bremote\b/,
    /\bfully remote\b/,
    /\b100%\s*remote\b/,
    /\bwork from home\b/,
    /\bwfh\b/,
    /\bdistributed team\b/,
    /\bremote-first\b/,
    /\bwork from anywhere\b/,
  ];

  const hybridPatterns = [
    /\bhybrid\b/,
    /\bpartially remote\b/,
    /\bremote and onsite\b/,
    /\bremote\/office\b/,
    /\bwork from office .* days\b/,
    /\b\d+ days? in office\b/,
  ];

  const onsitePatterns = [
    /\bon-site\b/,
    /\bonsite\b/,
    /\bin-office\b/,
    /\bin office\b/,
    /\bwork from office\b/,
    /\boffice-based\b/,
  ];

  if (hybridPatterns.some((pattern) => pattern.test(text))) {
    return "hybrid";
  }

  if (remotePatterns.some((pattern) => pattern.test(text))) {
    return "remote";
  }

  if (onsitePatterns.some((pattern) => pattern.test(text))) {
    return "onsite";
  }

  return "unspecified";
}

function getWorkModeLabel(mode: WorkMode): string {
  switch (mode) {
    case "remote":
      return "Remote";
    case "hybrid":
      return "Hybrid";
    case "onsite":
      return "On-site";
    default:
      return "Not specified";
  }
}

// =====================================================
// FILTER HELPERS
// =====================================================

function getDefaultFilters(): DiscoveryFilters {
  return {
    keyword: "",
    location: "all",
    source: "all",
    dateStatus: "all",
    workMode: "all",
    importStatus: "all",
    sort: "newest",
  };
}

// =====================================================
// PAGE
// =====================================================

export default function DiscoverJobsPage({ openJob }: Props) {
  // =====================================================
  // RESTORE PERSISTED STATE
  // =====================================================

  const [initialState] = useState<PersistedDiscoveryState>(
    readPersistedDiscoveryState,
  );

  // =====================================================
  // MANUAL IMPORT STATE
  // =====================================================

  const [description, setDescription] = useState(initialState.description);

  const [sourceUrl, setSourceUrl] = useState(initialState.sourceUrl);

  const [analyzedJob, setAnalyzedJob] = useState<ExtractedJob | null>(
    initialState.analyzedJob,
  );

  const [analyzing, setAnalyzing] = useState(false);
  const [importing, setImporting] = useState(false);

  // =====================================================
  // PUBLIC DISCOVERY STATE
  // =====================================================

  const [postedAfter, setPostedAfter] = useState(initialState.postedAfter);

  const [postedBefore, setPostedBefore] = useState(initialState.postedBefore);

  const [discovery, setDiscovery] = useState<JobDiscoveryResponse | null>(
    initialState.discovery,
  );

  const [discovering, setDiscovering] = useState(false);

  const [importingUrls, setImportingUrls] = useState<string[]>([]);

  const [importedUrls, setImportedUrls] = useState<string[]>(
    initialState.importedUrls,
  );

  // =====================================================
  // FRONTEND FILTER STATE
  // =====================================================

  const [filters, setFilters] = useState<DiscoveryFilters>(getDefaultFilters);

  const updateFilter = <K extends keyof DiscoveryFilters>(
    key: K,
    value: DiscoveryFilters[K],
  ) => {
    setFilters((current) => ({
      ...current,
      [key]: value,
    }));
  };

  const clearFilters = () => {
    setFilters(getDefaultFilters());
  };

  // =====================================================
  // INVENTORY STATE
  // =====================================================

  const [inventory, setInventory] = useState<InventoryJob[]>([]);

  const [loadingInventory, setLoadingInventory] = useState(true);

  // =====================================================
  // FEEDBACK
  // =====================================================

  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  // =====================================================
  // PERSIST PAGE STATE
  // =====================================================

  useEffect(() => {
    persistDiscoveryState({
      postedAfter,
      postedBefore,
      discovery,
      importedUrls,
      description,
      sourceUrl,
      analyzedJob,
    });
  }, [
    postedAfter,
    postedBefore,
    discovery,
    importedUrls,
    description,
    sourceUrl,
    analyzedJob,
  ]);

  // =====================================================
  // LOAD INVENTORY
  // =====================================================

  const loadInventory = useCallback(async () => {
    setLoadingInventory(true);

    try {
      const response = await getDiscoveredJobs(100, 0);

      setInventory(response.jobs ?? []);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoadingInventory(false);
    }
  }, []);

  useEffect(() => {
    void loadInventory();
  }, [loadInventory]);

  // =====================================================
  // PUBLIC JOB DISCOVERY
  // =====================================================

  const handleDiscoverJobs = async (forceRefresh = false) => {
    setError("");
    setMessage("");

    if (!postedAfter || !postedBefore) {
      setError("Select both start and end dates.");
      return;
    }

    if (postedAfter > postedBefore) {
      setError("Start date cannot be after end date.");
      return;
    }

    if (postedBefore > getLocalDate(new Date())) {
      setError("End date cannot be in the future.");
      return;
    }

    setDiscovering(true);

    try {
      const result = await discoverPublicJobs(
        postedAfter,
        postedBefore,
        forceRefresh,
      );

      setDiscovery(result);

      // New discovery results should start with clean filters.
      clearFilters();

      if (result.total > 0) {
        setMessage(
          result.cached
            ? `Loaded ${result.total} saved results from your previous search.`
            : `Fresh search completed. Found ${result.total} matching jobs.`,
        );
      } else {
        setMessage(
          result.cached
            ? "Loaded cached results. No matching jobs were found."
            : "Fresh search completed. No matching jobs were found.",
        );
      }
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setDiscovering(false);
    }
  };

  // =====================================================
  // IMPORT PUBLIC JOB
  // =====================================================

  const handleImportPublicJob = async (job: PublicDiscoveredJob) => {
    setError("");
    setMessage("");

    if (importedUrls.includes(job.url)) return;

    setImportingUrls((current) => [...current, job.url]);

    try {
      const response = await importPublicDiscoveredJob(job);

      setImportedUrls((current) =>
        current.includes(job.url) ? current : [...current, job.url],
      );

      setMessage(
        response.duplicate
          ? "This job already exists in your inventory."
          : "Job successfully imported into JobPilot.",
      );

      await loadInventory();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setImportingUrls((current) => current.filter((url) => url !== job.url));
    }
  };

  // =====================================================
  // MANUAL JOB ANALYSIS
  // =====================================================

  const analyzeManualJob = async () => {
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
      setError(getErrorMessage(err));
    } finally {
      setAnalyzing(false);
    }
  };

  // =====================================================
  // MANUAL JOB IMPORT
  // =====================================================

  const handleManualImport = async () => {
    if (!analyzedJob) return;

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
      setError(getErrorMessage(err));
    } finally {
      setImporting(false);
    }
  };

  // =====================================================
  // DYNAMIC FILTER OPTIONS
  // =====================================================

  const availableLocations = useMemo(() => {
    if (!discovery) return [];

    return Array.from(
      new Set(
        discovery.jobs
          .map((job) => job.location?.trim())
          .filter((location): location is string => Boolean(location)),
      ),
    ).sort((a, b) => a.localeCompare(b));
  }, [discovery]);

  const availableSources = useMemo(() => {
    if (!discovery) return [];

    return Array.from(
      new Set(
        discovery.jobs
          .map((job) => job.source?.trim())
          .filter((source): source is string => Boolean(source)),
      ),
    ).sort((a, b) => a.localeCompare(b));
  }, [discovery]);

  // =====================================================
  // FILTERED AND SORTED RESULTS
  // =====================================================

  const filteredJobs = useMemo(() => {
    if (!discovery) return [];

    const keyword = normalizeText(filters.keyword);

    const filtered = discovery.jobs.filter((job) => {
      // Keyword search
      if (keyword) {
        const searchableText = normalizeText(
          [
            job.title,
            job.company,
            job.location,
            job.source,
            job.description,
          ].join(" "),
        );

        if (!searchableText.includes(keyword)) {
          return false;
        }
      }

      // Location
      if (filters.location !== "all" && job.location !== filters.location) {
        return false;
      }

      // Source
      if (filters.source !== "all" && job.source !== filters.source) {
        return false;
      }

      // Publication date verification
      if (
        filters.dateStatus !== "all" &&
        job.date_status !== filters.dateStatus
      ) {
        return false;
      }

      // Work mode
      if (filters.workMode !== "all") {
        const detectedMode = detectWorkMode(job);

        if (detectedMode !== filters.workMode) {
          return false;
        }
      }

      // Import status
      const isImported = importedUrls.includes(job.url);

      if (filters.importStatus === "imported" && !isImported) {
        return false;
      }

      if (filters.importStatus === "not-imported" && isImported) {
        return false;
      }

      return true;
    });

    // Sorting
    filtered.sort((a, b) => {
      if (filters.sort === "title") {
        return a.title.localeCompare(b.title);
      }

      const dateA = parseDate(a.posted_at);
      const dateB = parseDate(b.posted_at);

      // Keep jobs with unavailable dates at the bottom.
      if (dateA === null && dateB === null) return 0;
      if (dateA === null) return 1;
      if (dateB === null) return -1;

      return filters.sort === "newest" ? dateB - dateA : dateA - dateB;
    });

    return filtered;
  }, [discovery, filters, importedUrls]);

  const activeFilterCount = [
    filters.keyword.trim() !== "",
    filters.location !== "all",
    filters.source !== "all",
    filters.dateStatus !== "all",
    filters.workMode !== "all",
    filters.importStatus !== "all",
  ].filter(Boolean).length;

  // =====================================================
  // INVENTORY JOB CARD
  // =====================================================

  const renderInventoryCard = (job: InventoryJob) => {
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

              <span>{postedDate}</span>
            </div>

            <div className="jp-discovery-salary">
              {formatSalary(job.salary_min, job.salary_max, job.currency)}
            </div>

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
            >
              <ExternalLink size={15} />
            </a>
          )}
        </div>
      </article>
    );
  };

  // =====================================================
  // PUBLIC DISCOVERY JOB CARD
  // =====================================================

  const renderPublicJobCard = (job: PublicDiscoveredJob) => {
    const isImported = importedUrls.includes(job.url);
    const isImporting = importingUrls.includes(job.url);
    const workMode = detectWorkMode(job);

    return (
      <article className="jp-discovery-card" key={job.url}>
        <div className="jp-discovery-card-main">
          <div className="jp-discovery-company-icon">
            <Globe size={19} />
          </div>

          <div className="jp-discovery-job-info">
            <h3>{job.title}</h3>

            <div
              className={`jp-date-status ${
                job.date_status === "verified" ? "verified" : "unverified"
              }`}
            >
              <CalendarDays size={12} />

              {job.date_status === "verified"
                ? "Verified publication date"
                : "Publication date unavailable"}
            </div>

            <div className="jp-discovery-meta">
              {job.company && <span>{job.company}</span>}

              {job.location && (
                <span>
                  <MapPin size={12} />
                  {job.location}
                </span>
              )}

              <span>
                <CalendarDays size={12} />
                {formatDate(job.posted_at)}
              </span>
            </div>

            <div className="jp-public-job-tags">
              <span className={`jp-work-mode-tag ${workMode}`}>
                {getWorkModeLabel(workMode)}
                {workMode !== "unspecified" && " · inferred"}
              </span>

              <span className="jp-source-tag">
                {job.source || "Unknown source"}
              </span>
            </div>

            {job.description && (
              <p className="jp-public-job-description">{job.description}</p>
            )}
          </div>
        </div>

        <div className="jp-discovery-actions">
          <button
            type="button"
            className="jp-primary-button"
            onClick={() => void handleImportPublicJob(job)}
            disabled={isImported || isImporting}
          >
            {isImporting ? (
              <RefreshCw size={14} className="jp-spin" />
            ) : isImported ? (
              <CheckCircle2 size={14} />
            ) : (
              <Plus size={14} />
            )}

            {isImporting
              ? "Importing..."
              : isImported
                ? "Imported"
                : "Import job"}
          </button>

          <a
            className="jp-discovery-external"
            href={job.url}
            target="_blank"
            rel="noopener noreferrer"
            aria-label={`Open original posting for ${job.title}`}
            title="Open original posting"
          >
            <ExternalLink size={15} />
          </a>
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
        description="Find relevant public job postings using your saved Career Profile and import opportunities into JobPilot."
      />

      {/* PUBLIC JOB DISCOVERY */}

      <section className="jp-discovery-search">
        <div className="jp-section-title">
          <div>
            <span>PUBLIC JOB SEARCH</span>
            <h2>Discover opportunities</h2>
          </div>

          <Globe size={20} />
        </div>

        <div className="jp-discovery-search-grid">
          <label>
            Posted after
            <input
              type="date"
              value={postedAfter}
              max={postedBefore || getLocalDate(new Date())}
              onChange={(event) => setPostedAfter(event.target.value)}
              disabled={discovering}
            />
          </label>

          <label>
            Posted before
            <input
              type="date"
              value={postedBefore}
              min={postedAfter}
              max={getLocalDate(new Date())}
              onChange={(event) => setPostedBefore(event.target.value)}
              disabled={discovering}
            />
          </label>
        </div>

        <div className="jp-discovery-import-actions">
          <button
            type="button"
            className="jp-primary-button jp-discovery-search-button"
            onClick={() => void handleDiscoverJobs()}
            disabled={discovering}
          >
            {discovering ? (
              <RefreshCw size={15} className="jp-spin" />
            ) : (
              <Search size={15} />
            )}

            {discovering ? "Searching jobs..." : "Discover jobs"}
          </button>

          {discovery && (
            <button
              type="button"
              className="jp-secondary-button"
              onClick={() => void handleDiscoverJobs(true)}
              disabled={discovering}
            >
              <RefreshCw size={14} />
              Force refresh
            </button>
          )}
        </div>

        <small className="jp-discovery-help">
          Search queries are generated from your saved Career Profile. Jobs with
          verified publication dates are filtered using your selected range.
          Results without a verifiable date are also shown, but are clearly
          marked as unverified.
        </small>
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

      {/* DISCOVERY DIAGNOSTICS */}

      {discovery?.diagnostics && (
        <section className="jp-discovery-diagnostics">
          <div>
            <span>Queries attempted</span>
            <strong>{discovery.diagnostics.queries_attempted ?? 0}</strong>
          </div>

          <div>
            <span>Queries succeeded</span>
            <strong>{discovery.diagnostics.queries_succeeded ?? 0}</strong>
          </div>

          <div>
            <span>Verified date matches</span>
            <strong>{discovery.diagnostics.verified_date_matches ?? 0}</strong>
          </div>

          <div>
            <span>Dates unavailable</span>
            <strong>
              {discovery.diagnostics.unverified_date_results ??
                discovery.diagnostics.missing_publication_dates ??
                0}
            </strong>
          </div>

          <div>
            <span>Outside date range</span>
            <strong>{discovery.diagnostics.outside_date_range ?? 0}</strong>
          </div>

          <div>
            <span>Queries failed</span>
            <strong>{discovery.diagnostics.queries_failed ?? 0}</strong>
          </div>
        </section>
      )}

      {discovery?.warnings?.map((warning, index) => (
        <div className="jp-discovery-alert warning" key={`${index}-${warning}`}>
          <AlertCircle size={15} />
          <span>{warning}</span>
        </div>
      ))}

      {/* PUBLIC DISCOVERY RESULTS */}

      {discovery && (
        <section className="jp-section">
          <div className="jp-section-title">
            <div>
              <span>PUBLIC SEARCH RESULTS</span>
              <h2>Matching jobs</h2>
            </div>

            <span className="jp-discovery-result-count">
              Showing {filteredJobs.length} of {discovery.jobs.length} jobs
            </span>
          </div>

          {/* FILTER PANEL */}

          {discovery.jobs.length > 0 && (
            <div className="jp-discovery-filters">
              <div className="jp-discovery-filter-heading">
                <div>
                  <Filter size={16} />
                  <strong>Filter results</strong>

                  {activeFilterCount > 0 && (
                    <span className="jp-filter-count">
                      {activeFilterCount} active
                    </span>
                  )}
                </div>

                <button
                  type="button"
                  className="jp-clear-filters"
                  onClick={clearFilters}
                  disabled={
                    activeFilterCount === 0 && filters.sort === "newest"
                  }
                >
                  <X size={13} />
                  Clear filters
                </button>
              </div>

              {/* KEYWORD */}

              <div className="jp-filter-keyword">
                <Search size={16} />

                <input
                  type="search"
                  placeholder="Search title, company, location, skills or description..."
                  value={filters.keyword}
                  onChange={(event) =>
                    updateFilter("keyword", event.target.value)
                  }
                />

                {filters.keyword && (
                  <button
                    type="button"
                    onClick={() => updateFilter("keyword", "")}
                    aria-label="Clear keyword search"
                  >
                    <X size={14} />
                  </button>
                )}
              </div>

              {/* SELECT FILTERS */}

              <div className="jp-filter-grid">
                <label>
                  Location
                  <select
                    value={filters.location}
                    onChange={(event) =>
                      updateFilter("location", event.target.value)
                    }
                  >
                    <option value="all">All locations</option>

                    {availableLocations.map((location) => (
                      <option key={location} value={location}>
                        {location}
                      </option>
                    ))}
                  </select>
                </label>

                <label>
                  Source
                  <select
                    value={filters.source}
                    onChange={(event) =>
                      updateFilter("source", event.target.value)
                    }
                  >
                    <option value="all">All sources</option>

                    {availableSources.map((source) => (
                      <option key={source} value={source}>
                        {source}
                      </option>
                    ))}
                  </select>
                </label>

                <label>
                  Publication date
                  <select
                    value={filters.dateStatus}
                    onChange={(event) =>
                      updateFilter(
                        "dateStatus",
                        event.target.value as DiscoveryFilters["dateStatus"],
                      )
                    }
                  >
                    <option value="all">All dates</option>
                    <option value="verified">Verified dates</option>
                    <option value="unverified">Unverified dates</option>
                  </select>
                </label>

                <label>
                  Work mode
                  <select
                    value={filters.workMode}
                    onChange={(event) =>
                      updateFilter(
                        "workMode",
                        event.target.value as DiscoveryFilters["workMode"],
                      )
                    }
                  >
                    <option value="all">All work modes</option>
                    <option value="remote">Remote</option>
                    <option value="hybrid">Hybrid</option>
                    <option value="onsite">On-site</option>
                    <option value="unspecified">Not specified</option>
                  </select>
                </label>

                <label>
                  Import status
                  <select
                    value={filters.importStatus}
                    onChange={(event) =>
                      updateFilter(
                        "importStatus",
                        event.target.value as DiscoveryFilters["importStatus"],
                      )
                    }
                  >
                    <option value="all">All jobs</option>
                    <option value="imported">Imported</option>
                    <option value="not-imported">Not imported</option>
                  </select>
                </label>

                <label>
                  <span className="jp-sort-label">
                    <ArrowUpDown size={12} />
                    Sort by
                  </span>

                  <select
                    value={filters.sort}
                    onChange={(event) =>
                      updateFilter(
                        "sort",
                        event.target.value as DiscoveryFilters["sort"],
                      )
                    }
                  >
                    <option value="newest">Newest first</option>
                    <option value="oldest">Oldest first</option>
                    <option value="title">Job title A–Z</option>
                  </select>
                </label>
              </div>

              <div className="jp-filter-footer">
                <span>
                  {filteredJobs.length} matching{" "}
                  {filteredJobs.length === 1 ? "opportunity" : "opportunities"}
                </span>

                <span>
                  {availableLocations.length} locations ·{" "}
                  {availableSources.length} sources
                </span>
              </div>
            </div>
          )}

          {/* FILTERED RESULTS */}

          {filteredJobs.length > 0 ? (
            <div className="jp-discovery-list">
              {filteredJobs.map(renderPublicJobCard)}
            </div>
          ) : discovery.jobs.length > 0 ? (
            <div className="jp-empty-state jp-filter-empty">
              <Filter size={28} />
              <h3>No jobs match these filters</h3>
              <p>Try changing your search terms or clearing some filters.</p>

              <button
                type="button"
                className="jp-secondary-button"
                onClick={clearFilters}
              >
                <X size={14} />
                Clear filters
              </button>
            </div>
          ) : (
            <div className="jp-empty-state">
              <Search size={28} />
              <h3>No matching jobs found</h3>
              <p>
                Try a wider date range or review your target roles and preferred
                locations in Career Profile.
              </p>
            </div>
          )}

          {discovery.cached !== undefined && (
            <small className="jp-discovery-cache-note">
              {discovery.cached
                ? `Cached results · Expires ${
                    discovery.cache_expires_at
                      ? new Date(discovery.cache_expires_at).toLocaleString(
                          "en-IN",
                        )
                      : "within 6 hours"
                  }`
                : "Fresh search results"}
            </small>
          )}
        </section>
      )}

      {/* MANUAL JOB IMPORT */}

      <section className="jp-discovery-search jp-manual-import-section">
        <div className="jp-section-title">
          <div>
            <span>MANUAL JOB IMPORT</span>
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
              onClick={() => void analyzeManualJob()}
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

      {/* ANALYZED JOB PREVIEW */}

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

          <div className="jp-discovery-import-actions">
            <button
              type="button"
              className="jp-primary-button"
              onClick={() => void handleManualImport()}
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

      {/* JOB INVENTORY */}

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
            {inventory.map(renderInventoryCard)}
          </div>
        ) : (
          <div className="jp-empty-state">
            <Search size={28} />
            <h3>No imported jobs yet</h3>
            <p>
              Discover a public job or paste a job description above to import
              your first opportunity.
            </p>
          </div>
        )}
      </section>

      <p className="jp-discovery-attribution">
        JobPilot discovers publicly indexed job postings. Search results may be
        incomplete, and publication dates are shown only when available from the
        search provider. Work modes are inferred from job text and should be
        verified against the original posting.
      </p>
    </div>
  );
}
