import { Mail } from "lucide-react";
import JobPilotPageHeader from "../../components/JobPilot/JobPilotPageHeader";

export default function EmailTrackerPage() {
  return (
    <div className="jp-page">
      <JobPilotPageHeader
        eyebrow="INTEGRATIONS / EMAIL TRACKING"
        title="Email tracker."
        description="Centralize job application communications."
      />

      <div className="jp-empty-state">
        <Mail size={30} />

        <h3>Gmail integration not connected</h3>

        <p>
          This section will classify application confirmations, assessments,
          interview invitations, rejections and offers.
        </p>

        <button type="button" className="jp-primary-button" disabled>
          Connect Gmail
        </button>

        <small className="jp-integration-note">
          Gmail OAuth and message synchronization will be implemented in a
          separate integration phase.
        </small>
      </div>
    </div>
  );
}
