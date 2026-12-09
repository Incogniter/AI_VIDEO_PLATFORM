import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
} from "react";

import {
  ArrowRight,
  BriefcaseBusiness,
  Check,
  CloudUpload,
  FileText,
  Gauge,
  LockKeyhole,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Target,
  Trash2,
  FolderOpen,
} from "lucide-react";

import "./JobPilotPage.css";

const DB_NAME = "jobpilot-db";
const STORE_NAME = "resumes";
const RESUME_KEY = "current-resume";
const MAX_FILE_SIZE = 10 * 1024 * 1024;

type ResumeRecord = {
  id: string;
  name: string;
  size: number;
  type: string;
  blob: Blob;
  updatedAt: string;
};

function openResumeDatabase(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, 1);

    request.onupgradeneeded = () => {
      const database = request.result;

      if (!database.objectStoreNames.contains(STORE_NAME)) {
        database.createObjectStore(STORE_NAME, {
          keyPath: "id",
        });
      }
    };

    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function getSavedResume(): Promise<ResumeRecord | null> {
  const database = await openResumeDatabase();

  return new Promise((resolve, reject) => {
    const transaction = database.transaction(STORE_NAME, "readonly");
    const request = transaction.objectStore(STORE_NAME).get(RESUME_KEY);

    request.onsuccess = () => resolve(request.result ?? null);
    request.onerror = () => reject(request.error);
  });
}

async function saveResume(file: File): Promise<void> {
  const database = await openResumeDatabase();

  const record: ResumeRecord = {
    id: RESUME_KEY,
    name: file.name,
    size: file.size,
    type: file.type || "application/pdf",
    blob: file,
    updatedAt: new Date().toISOString(),
  };

  return new Promise((resolve, reject) => {
    const transaction = database.transaction(STORE_NAME, "readwrite");

    transaction.objectStore(STORE_NAME).put(record);

    transaction.oncomplete = () => resolve();
    transaction.onerror = () => reject(transaction.error);
  });
}

async function deleteSavedResume(): Promise<void> {
  const database = await openResumeDatabase();

  return new Promise((resolve, reject) => {
    const transaction = database.transaction(STORE_NAME, "readwrite");

    transaction.objectStore(STORE_NAME).delete(RESUME_KEY);

    transaction.oncomplete = () => resolve();
    transaction.onerror = () => reject(transaction.error);
  });
}

function formatFileSize(bytes: number) {
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(0)} KB`;
  }

  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function JobPilotPage() {
  const inputRef = useRef<HTMLInputElement>(null);

  const [resume, setResume] = useState<ResumeRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState("");
  const [showDashboard, setShowDashboard] = useState(false);

  // Restore the current resume when JobPilot opens.
  useEffect(() => {
    let active = true;

    async function loadResume() {
      try {
        const saved = await getSavedResume();

        if (active && saved) {
          setResume(saved);
        }
      } catch {
        if (active) {
          setError("Unable to load your saved resume.");
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }

    loadResume();

    return () => {
      active = false;
    };
  }, []);

  function validateFile(file: File): string | null {
    const isPdf =
      file.type === "application/pdf" ||
      file.name.toLowerCase().endsWith(".pdf");

    if (!isPdf) {
      return "Only PDF resumes are supported.";
    }

    if (file.size === 0) {
      return "The selected file is empty.";
    }

    if (file.size > MAX_FILE_SIZE) {
      return "Resume size must be 10 MB or smaller.";
    }

    return null;
  }

  async function handleFile(file?: File) {
    if (!file) return;

    setError("");
    setUploading(true);

    const validationError = validateFile(file);

    if (validationError) {
      setError(validationError);
      setUploading(false);
      return;
    }

    try {
      await saveResume(file);

      const saved = await getSavedResume();

      setResume(saved);
      setShowDashboard(false);
    } catch {
      setError("Unable to save the resume. Please try again.");
    } finally {
      setUploading(false);
    }
  }

  function handleInputChange(event: ChangeEvent<HTMLInputElement>) {
    void handleFile(event.target.files?.[0]);
    event.target.value = "";
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);

    void handleFile(event.dataTransfer.files?.[0]);
  }

  async function removeResume() {
    try {
      await deleteSavedResume();
      setResume(null);
      setShowDashboard(false);
      setError("");
    } catch {
      setError("Unable to remove the saved resume.");
    }
  }

  // Loading state while checking for an existing resume.
  if (loading) {
    return (
      <div className="jobpilot-loading">
        <div className="jobpilot-loader" />
        <span>Checking your current resume...</span>
      </div>
    );
  }

  // Resume gate: no dashboard access without a saved PDF.
  if (!resume || !showDashboard) {
    return (
      <section className="jobpilot-setup">
        <header className="jobpilot-setup-topline">
          <div className="jobpilot-brand-lockup">
            <span className="jobpilot-brand-icon">
              <BriefcaseBusiness size={19} />
            </span>

            <span>
              JOBPILOT
              <small>BY STREAMLINE</small>
            </span>
          </div>

          <span className="jobpilot-admin-pill">
            <ShieldCheck size={13} />
            ADMIN WORKSPACE
          </span>
        </header>

        <div className="jobpilot-setup-content">
          <div className="jobpilot-step-label">
            <span>01</span>
            YOUR CAREER BASELINE
          </div>

          <h1>
            Start with your
            <br />
            <span>current resume.</span>
          </h1>

          <p className="jobpilot-setup-description">
            Your current resume is the foundation of JobPilot. Upload your PDF
            to unlock job discovery, AI-powered matching, resume tailoring and
            application tracking.
          </p>

          <div className="jobpilot-upload-card">
            {!resume ? (
              <div
                className={`jobpilot-dropzone ${dragging ? "is-dragging" : ""}`}
                onDragOver={(event) => {
                  event.preventDefault();
                  setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={handleDrop}
                onClick={() => inputRef.current?.click()}
                role="button"
                tabIndex={0}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    inputRef.current?.click();
                  }
                }}
              >
                <input
                  ref={inputRef}
                  type="file"
                  accept=".pdf,application/pdf"
                  onChange={handleInputChange}
                  hidden
                />

                <div className="jobpilot-upload-icon">
                  <CloudUpload size={27} />
                </div>

                <strong>
                  {uploading
                    ? "Saving your resume..."
                    : "Drop your resume here"}
                </strong>

                <span>
                  or{" "}
                  <button
                    type="button"
                    onClick={(event) => {
                      event.stopPropagation();
                      inputRef.current?.click();
                    }}
                  >
                    browse files
                  </button>
                </span>

                <small>PDF only · Maximum file size 10 MB</small>
              </div>
            ) : (
              <div className="jobpilot-resume-selected">
                <div className="jobpilot-pdf-icon">
                  <FileText size={25} />
                </div>

                <div className="jobpilot-resume-meta">
                  <strong>{resume.name}</strong>

                  <span>{formatFileSize(resume.size)} · PDF document</span>

                  <em>
                    <Check size={12} />
                    Current resume available
                  </em>
                </div>

                <button
                  type="button"
                  className="jobpilot-icon-action"
                  onClick={() => void removeResume()}
                  aria-label="Remove resume"
                >
                  <Trash2 size={17} />
                </button>
              </div>
            )}

            {error && (
              <div className="jobpilot-upload-error" role="alert">
                {error}
              </div>
            )}

            {resume && (
              <div className="jobpilot-resume-actions">
                <button
                  type="button"
                  className="jobpilot-secondary-button"
                  onClick={() => inputRef.current?.click()}
                >
                  <RefreshCw size={15} />
                  Replace PDF
                </button>

                <input
                  ref={inputRef}
                  type="file"
                  accept=".pdf,application/pdf"
                  onChange={handleInputChange}
                  hidden
                />

                <button
                  type="button"
                  className="jobpilot-primary-button"
                  onClick={() => setShowDashboard(true)}
                >
                  Continue to JobPilot
                  <ArrowRight size={16} />
                </button>
              </div>
            )}
          </div>

          <div className="jobpilot-setup-assurance">
            <div>
              <LockKeyhole size={15} />
              <span>Private browser storage</span>
            </div>

            <div>
              <FileText size={15} />
              <span>Original PDF remains unchanged</span>
            </div>

            <div>
              <Sparkles size={15} />
              <span>Ready for AI-powered analysis</span>
            </div>
          </div>

          <div className="jobpilot-setup-footnote">
            <ShieldCheck size={14} />
            <span>
              A current PDF resume is required before entering JobPilot.
            </span>
          </div>
        </div>
      </section>
    );
  }

  // JobPilot dashboard.
  return (
    <section className="jobpilot-page">
      <header className="jobpilot-header">
        <div>
          <div className="jobpilot-eyebrow">CAREER OPERATIONS / ADMIN</div>

          <h1>
            Your job search, <span>in one place.</span>
          </h1>

          <p>
            Discover relevant roles, understand your fit and prepare stronger
            applications.
          </p>
        </div>

        <button
          type="button"
          className="jobpilot-resume-chip"
          onClick={() => setShowDashboard(false)}
        >
          <span className="jobpilot-chip-file">
            <FileText size={17} />
          </span>

          <span>
            <strong>Current resume</strong>
            <small>{resume.name}</small>
          </span>
        </button>
      </header>

      <div className="jobpilot-welcome-banner">
        <div className="jobpilot-welcome-mark">
          <Sparkles size={21} />
        </div>

        <div>
          <strong>Your career baseline is ready.</strong>
          <span>{resume.name} is available as your current resume.</span>
        </div>

        <span className="jobpilot-ready-tag">
          <Check size={13} />
          RESUME READY
        </span>
      </div>

      <div className="jobpilot-section-heading">
        <div>
          <span>WORKSPACE</span>
          <h2>Overview</h2>
        </div>

        <span className="jobpilot-coming-soon">FOUNDATION SETUP</span>
      </div>

      <div className="jobpilot-stat-grid">
        <article className="jobpilot-stat-card">
          <span className="jobpilot-stat-icon">
            <Target size={18} />
          </span>
          <small>Matched jobs</small>
          <strong>—</strong>
          <em>Waiting for job sources</em>
        </article>

        <article className="jobpilot-stat-card">
          <span className="jobpilot-stat-icon">
            <Gauge size={18} />
          </span>
          <small>Average fit score</small>
          <strong>—</strong>
          <em>Available after matching</em>
        </article>

        <article className="jobpilot-stat-card">
          <span className="jobpilot-stat-icon">
            <FolderOpen size={18} />
          </span>
          <small>Applications tracked</small>
          <strong>0</strong>
          <em>Nothing tracked yet</em>
        </article>
      </div>

      <div className="jobpilot-next-grid">
        <article className="jobpilot-next-card">
          <div className="jobpilot-card-icon">
            <Target size={20} />
          </div>

          <span className="jobpilot-card-kicker">NEXT STEP 01</span>

          <h3>Career profile</h3>

          <p>
            Define target roles, locations, experience and compensation
            preferences.
          </p>

          <span className="jobpilot-card-status">COMING NEXT</span>
        </article>

        <article className="jobpilot-next-card">
          <div className="jobpilot-card-icon">
            <BriefcaseBusiness size={20} />
          </div>

          <span className="jobpilot-card-kicker">NEXT STEP 02</span>

          <h3>Discover jobs</h3>

          <p>
            Bring in opportunities from supported job sources, alerts and saved
            links.
          </p>

          <span className="jobpilot-card-status">COMING NEXT</span>
        </article>

        <article className="jobpilot-next-card">
          <div className="jobpilot-card-icon">
            <FileText size={20} />
          </div>

          <span className="jobpilot-card-kicker">NEXT STEP 03</span>

          <h3>Resume Studio</h3>

          <p>
            Create tailored resume versions while preserving your original PDF.
          </p>

          <span className="jobpilot-card-status">COMING NEXT</span>
        </article>
      </div>

      <div className="jobpilot-session-note">
        <ShieldCheck size={15} />

        <span>
          Your current resume is saved in this browser. Cloud storage and
          cross-device resume access will be connected in the next integration
          step.
        </span>
      </div>
    </section>
  );
}
