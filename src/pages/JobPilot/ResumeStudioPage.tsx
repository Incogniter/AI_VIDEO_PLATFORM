import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ChangeEvent } from "react";

import {
  AlertCircle,
  ArrowDownToLine,
  CheckCircle2,
  Clock3,
  FileText,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Trash2,
  UploadCloud,
} from "lucide-react";

import JobPilotPageHeader from "../../components/JobPilot/JobPilotPageHeader";

import {
  deleteOriginalResume,
  deleteTailoredResume,
  getOriginalResume,
  getTailoredResumes,
  uploadOriginalResume,
  uploadTailoredResume,
} from "../../api/jobpilot";

import "./ResumeStudioPage.css";

const MAX_FILE_SIZE = 10 * 1024 * 1024;

const RESUME_QUERY_KEY = ["jobpilot", "original-resume"];
const TAILORED_QUERY_KEY = ["jobpilot", "tailored-resumes"];

function formatFileSize(bytes: number) {
  return bytes < 1024 * 1024
    ? `${(bytes / 1024).toFixed(1)} KB`
    : `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatDate(date: string) {
  return new Date(date).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

export default function ResumeStudioPage() {
  const queryClient = useQueryClient();

  const fileInputRef = useRef<HTMLInputElement>(null);
  const tailoredFileInputRef = useRef<HTMLInputElement>(null);

  const [uploadProgress, setUploadProgress] = useState(0);
  const [localError, setLocalError] = useState("");
  const [selectedFileName, setSelectedFileName] = useState("");

  const [companyName, setCompanyName] = useState("");
  const [jobId, setJobId] = useState("");

  const resumeQuery = useQuery({
    queryKey: RESUME_QUERY_KEY,
    queryFn: getOriginalResume,
    retry: false,
    staleTime: 30_000,
  });

  const tailoredQuery = useQuery({
    queryKey: TAILORED_QUERY_KEY,
    queryFn: getTailoredResumes,
    retry: false,
    staleTime: 30_000,
  });

  const resume = resumeQuery.data ?? null;
  const tailoredResumes = tailoredQuery.data ?? [];

  const uploadMutation = useMutation({
    mutationFn: (file: File) => uploadOriginalResume(file, setUploadProgress),

    onSuccess: async () => {
      setLocalError("");
      setSelectedFileName("");

      await queryClient.invalidateQueries({
        queryKey: RESUME_QUERY_KEY,
      });
    },

    onError: (error: Error) => {
      setLocalError(error.message);
    },

    onSettled: () => {
      setTimeout(() => setUploadProgress(0), 800);
    },
  });

  const deleteMutation = useMutation({
    mutationFn: deleteOriginalResume,

    onSuccess: async () => {
      setLocalError("");

      await queryClient.invalidateQueries({
        queryKey: RESUME_QUERY_KEY,
      });
    },

    onError: (error: Error) => {
      setLocalError(error.message);
    },
  });

  const tailoredUploadMutation = useMutation({
    mutationFn: (file: File) =>
      uploadTailoredResume(file, companyName.trim(), jobId.trim()),

    onSuccess: async () => {
      setLocalError("");
      setCompanyName("");
      setJobId("");

      await queryClient.invalidateQueries({
        queryKey: TAILORED_QUERY_KEY,
      });
    },

    onError: (error: Error) => {
      setLocalError(error.message);
    },
  });

  const tailoredDeleteMutation = useMutation({
    mutationFn: deleteTailoredResume,

    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: TAILORED_QUERY_KEY,
      });
    },

    onError: (error: Error) => {
      setLocalError(error.message);
    },
  });

  const isUploading = uploadMutation.isPending;
  const isDeleting = deleteMutation.isPending;

  function validatePdf(file?: File): string | null {
    if (!file) return "Select a PDF file.";
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      return "Only PDF files are supported.";
    }
    if (file.size === 0) return "The selected file is empty.";
    if (file.size > MAX_FILE_SIZE) {
      return "Resume must be 10 MB or smaller.";
    }
    return null;
  }

  function handleFileSelection(file?: File) {
    if (!file) return;

    setLocalError("");

    const error = validatePdf(file);

    if (error) {
      setLocalError(error);
      return;
    }

    setSelectedFileName(file.name);
    uploadMutation.mutate(file);
  }

  function handleInputChange(event: ChangeEvent<HTMLInputElement>) {
    handleFileSelection(event.target.files?.[0]);
    event.target.value = "";
  }

  function handleTailoredInputChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";

    if (!file) return;

    setLocalError("");

    const error = validatePdf(file);

    if (error) {
      setLocalError(error);
      return;
    }

    if (!companyName.trim() || !jobId.trim()) {
      setLocalError("Enter the company name and job ID first.");
      return;
    }

    tailoredUploadMutation.mutate(file);
  }

  function handleDelete() {
    if (!resume) return;

    if (
      !window.confirm("Delete your original resume? This cannot be undone.")
    ) {
      return;
    }

    deleteMutation.mutate();
  }

  function handleTailoredDelete(id: string) {
    if (!window.confirm("Delete this tailored resume?")) return;

    tailoredDeleteMutation.mutate(id);
  }

  return (
    <div className="jp-page jp-resume-page">
      <JobPilotPageHeader
        eyebrow="RESOURCES / RESUME STUDIO"
        title="Resume Studio."
        description="Manage your master resume and job-specific versions."
      />

      <div className="jp-resume-security">
        <div className="jp-resume-security-icon">
          <ShieldCheck size={20} />
        </div>

        <div>
          <strong>Your master resume stays protected.</strong>
          <p>
            AI-generated versions are stored separately. Your original document
            is never modified during tailoring.
          </p>
        </div>

        <span className="jp-resume-private-badge">PRIVATE STORAGE</span>
      </div>

      {(localError || resumeQuery.isError || tailoredQuery.isError) && (
        <div className="jp-resume-error">
          <AlertCircle size={17} />

          <span>
            {localError ||
              (resumeQuery.error instanceof Error
                ? resumeQuery.error.message
                : tailoredQuery.error instanceof Error
                  ? tailoredQuery.error.message
                  : "Could not load resume data.")}
          </span>

          <button
            type="button"
            onClick={() => {
              setLocalError("");
              resumeQuery.refetch();
              tailoredQuery.refetch();
            }}
          >
            Retry
          </button>
        </div>
      )}

      {/* MASTER RESUME */}

      <section className="jp-resume-section">
        <div className="jp-resume-section-heading">
          <div>
            <span>01 / MASTER DOCUMENT</span>
            <h2>Original Resume</h2>
            <p>Your primary resume used as the source for AI tailoring.</p>
          </div>

          {resume && (
            <span className="jp-resume-status">
              <CheckCircle2 size={13} />
              UPLOADED
            </span>
          )}
        </div>

        {resumeQuery.isLoading ? (
          <div className="jp-resume-loading">
            <RefreshCw size={19} className="jp-resume-spin" />
            Loading resume...
          </div>
        ) : !resume ? (
          <div className="jp-resume-upload-box">
            <div className="jp-resume-upload-icon">
              <UploadCloud size={27} />
            </div>

            <h3>Upload your master resume</h3>

            <p>
              Upload your existing resume. JobPilot will use it as the
              foundation for tailored applications.
            </p>

            <button
              type="button"
              className="jp-primary-button"
              disabled={isUploading}
              onClick={() => fileInputRef.current?.click()}
            >
              <UploadCloud size={15} />
              Select Resume
            </button>

            <span className="jp-resume-file-hint">
              PDF only · Maximum 10 MB
            </span>

            {selectedFileName && (
              <span className="jp-resume-file-name">{selectedFileName}</span>
            )}

            {isUploading && (
              <div className="jp-resume-progress">
                <div>
                  <span>Uploading resume...</span>
                  <strong>{uploadProgress}%</strong>
                </div>

                <div className="jp-resume-progress-track">
                  <span style={{ width: `${uploadProgress}%` }} />
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="jp-resume-file-card">
            <div className="jp-resume-file-icon">
              <FileText size={25} />
            </div>

            <div className="jp-resume-file-details">
              <strong>{resume.original_filename}</strong>

              <div className="jp-resume-file-meta">
                <span>{formatFileSize(resume.size_bytes)}</span>
                <span className="jp-resume-meta-dot" />
                <span>Updated {formatDate(resume.updated_at)}</span>
              </div>

              <span className="jp-resume-file-location">
                <ShieldCheck size={12} />
                Private Supabase Storage
              </span>
            </div>

            <div className="jp-resume-file-actions">
              <a
                className="jp-secondary-button"
                href={resume.signed_url || undefined}
                target="_blank"
                rel="noopener noreferrer"
                aria-disabled={!resume.signed_url}
                onClick={(event) => {
                  if (!resume.signed_url) event.preventDefault();
                }}
              >
                <ArrowDownToLine size={14} />
                Download
              </a>

              <button
                type="button"
                className="jp-secondary-button"
                disabled={isUploading || isDeleting}
                onClick={() => fileInputRef.current?.click()}
              >
                <RefreshCw size={14} />
                Replace
              </button>

              <button
                type="button"
                className="jp-resume-delete-button"
                disabled={isUploading || isDeleting}
                onClick={handleDelete}
                title="Delete resume"
              >
                {isDeleting ? (
                  <RefreshCw size={15} className="jp-resume-spin" />
                ) : (
                  <Trash2 size={15} />
                )}
              </button>
            </div>
          </div>
        )}

        {isUploading && resume && (
          <div className="jp-resume-progress jp-resume-replace-progress">
            <div>
              <span>Replacing original resume...</span>
              <strong>{uploadProgress}%</strong>
            </div>

            <div className="jp-resume-progress-track">
              <span style={{ width: `${uploadProgress}%` }} />
            </div>
          </div>
        )}

        <input
          ref={fileInputRef}
          type="file"
          accept=".pdf,application/pdf"
          hidden
          onChange={handleInputChange}
        />

        <span className="jp-resume-helper">
          <Clock3 size={12} />
          Your original resume is independent of all tailored versions.
        </span>
      </section>

      {/* ORIGINAL PDF VIEWER */}

      {resume && (
        <section className="jp-resume-section jp-resume-viewer-section">
          <div className="jp-resume-section-heading">
            <div>
              <span>02 / DOCUMENT PREVIEW</span>
              <h2>Resume Viewer</h2>
              <p>View your uploaded master resume directly inside JobPilot.</p>
            </div>

            <span className="jp-resume-viewer-label">
              <FileText size={13} />
              PDF DOCUMENT
            </span>
          </div>

          {resume.signed_url ? (
            <div className="jp-resume-viewer">
              <div className="jp-resume-viewer-toolbar">
                <div>
                  <FileText size={15} />
                  <span>{resume.original_filename}</span>
                </div>

                <a
                  href={resume.signed_url}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  Open separately
                </a>
              </div>

              <iframe
                key={resume.signed_url}
                title="Original resume PDF viewer"
                src={resume.signed_url}
                className="jp-resume-pdf-frame"
              />
            </div>
          ) : (
            <div className="jp-resume-viewer-unavailable">
              <AlertCircle size={20} />
              <p>PDF preview is temporarily unavailable.</p>
              <button
                type="button"
                className="jp-secondary-button"
                onClick={() => resumeQuery.refetch()}
              >
                Refresh preview
              </button>
            </div>
          )}
        </section>
      )}

      {/* TAILORED RESUME MANAGEMENT */}

      <section className="jp-resume-section">
        <div className="jp-resume-section-heading">
          <div>
            <span>03 / VERSION MANAGEMENT</span>
            <h2>Tailored Resume Versions</h2>
            <p>
              Maintain separate resumes for each company and job application.
            </p>
          </div>

          <span className="jp-resume-count">
            {tailoredResumes.length} VERSIONS
          </span>
        </div>

        {!resume && (
          <div className="jp-resume-locked-label">
            Upload your master resume before creating tailored versions.
          </div>
        )}

        {resume && (
          <div className="jp-tailored-upload-panel">
            <div className="jp-tailored-upload-heading">
              <Sparkles size={17} />
              <strong>Add a tailored PDF version</strong>
            </div>

            <div className="jp-tailored-upload-fields">
              <input
                type="text"
                placeholder="Company name"
                value={companyName}
                onChange={(event) => setCompanyName(event.target.value)}
                maxLength={120}
              />

              <input
                type="text"
                placeholder="Job ID"
                value={jobId}
                onChange={(event) => setJobId(event.target.value)}
                maxLength={120}
              />

              <button
                type="button"
                className="jp-primary-button"
                disabled={
                  tailoredUploadMutation.isPending ||
                  !companyName.trim() ||
                  !jobId.trim()
                }
                onClick={() => tailoredFileInputRef.current?.click()}
              >
                {tailoredUploadMutation.isPending ? (
                  <RefreshCw size={14} className="jp-resume-spin" />
                ) : (
                  <UploadCloud size={14} />
                )}
                Upload Version
              </button>

              <input
                ref={tailoredFileInputRef}
                type="file"
                accept=".pdf,application/pdf"
                hidden
                onChange={handleTailoredInputChange}
              />
            </div>

            <span className="jp-resume-file-hint">
              PDF only · Maximum 10 MB · Company and job ID are required.
            </span>
          </div>
        )}

        {tailoredQuery.isLoading ? (
          <div className="jp-resume-loading">
            <RefreshCw size={17} className="jp-resume-spin" />
            Loading tailored resumes...
          </div>
        ) : tailoredResumes.length === 0 ? (
          <div className="jp-resume-tailored-empty">
            <div className="jp-resume-tailored-icon">
              <Sparkles size={22} />
            </div>

            <div>
              <strong>No tailored resumes yet</strong>
              <p>Your company-specific resume versions will appear here.</p>
            </div>
          </div>
        ) : (
          <div className="jp-tailored-resume-list">
            {tailoredResumes.map((item) => (
              <article className="jp-tailored-resume-card" key={item.id}>
                <div className="jp-resume-file-icon">
                  <FileText size={22} />
                </div>

                <div className="jp-resume-file-details">
                  <strong>{item.company_name}</strong>

                  <div className="jp-resume-file-meta">
                    <span>Job ID: {item.job_id}</span>
                    <span className="jp-resume-meta-dot" />
                    <span>{formatFileSize(item.size_bytes)}</span>
                    <span className="jp-resume-meta-dot" />
                    <span>{formatDate(item.created_at)}</span>
                  </div>

                  <span className="jp-resume-file-location">
                    {item.original_filename}
                  </span>
                </div>

                <div className="jp-resume-file-actions">
                  <a
                    className="jp-secondary-button"
                    href={item.signed_url || undefined}
                    target="_blank"
                    rel="noopener noreferrer"
                    aria-disabled={!item.signed_url}
                    onClick={(event) => {
                      if (!item.signed_url) event.preventDefault();
                    }}
                  >
                    <ArrowDownToLine size={14} />
                    PDF
                  </a>

                  <button
                    type="button"
                    className="jp-resume-delete-button"
                    disabled={tailoredDeleteMutation.isPending}
                    onClick={() => handleTailoredDelete(item.id)}
                    title="Delete tailored resume"
                  >
                    <Trash2 size={15} />
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
