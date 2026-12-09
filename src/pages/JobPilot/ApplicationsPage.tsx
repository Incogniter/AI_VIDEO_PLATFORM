import { BriefcaseBusiness } from "lucide-react";

import JobPilotPageHeader from "../../components/JobPilot/JobPilotPageHeader";
export default function ApplicationsPage() {
  return (
    <div className="jp-page">
      <JobPilotPageHeader
        eyebrow="JOB SEARCH / APPLICATION PIPELINE"
        title="Applications."
        description="Track every application from submission to final outcome."
      />

      <div className="jp-stat-grid">
        {["Saved", "Applied", "Assessment", "Interview"].map((status) => (
          <article className="jp-stat-card" key={status}>
            <BriefcaseBusiness />
            <span>{status}</span>
            <strong>0</strong>
            <small>No records yet</small>
          </article>
        ))}
      </div>

      <div className="jp-empty-state">
        <h3>Your application pipeline is empty</h3>

        <p>
          Jobs saved or marked as applied will appear here once application
          tracking is implemented.
        </p>
      </div>
    </div>
  );
}
