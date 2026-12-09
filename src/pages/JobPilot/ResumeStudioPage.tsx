import { FileText, ShieldCheck } from "lucide-react";
import JobPilotPageHeader from "../../components/JobPilot/JobPilotPageHeader";

export default function ResumeStudioPage() {
  return (
    <div className="jp-page">
      <JobPilotPageHeader
        eyebrow="RESOURCES / RESUME STUDIO"
        title="Resume Studio."
        description="Manage your original resume and job-specific versions."
      />

      <div className="jp-welcome-card">
        <ShieldCheck size={22} />

        <div>
          <strong>Your original resume is protected.</strong>

          <p>
            The original PDF remains separate from AI-generated tailored
            versions.
          </p>
        </div>
      </div>

      <div className="jp-empty-state">
        <FileText size={28} />

        <h3>Resume version management</h3>

        <p>
          Your existing original resume upload is available in the JobPilot
          setup screen. Tailored resume generation and version history will be
          connected here.
        </p>
      </div>
    </div>
  );
}
