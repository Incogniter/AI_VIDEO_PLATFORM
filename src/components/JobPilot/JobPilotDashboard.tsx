import { useState } from "react";
import { BriefcaseBusiness, Sparkles } from "lucide-react";

import JobPilotNavigation from "./JobPilotNavigation";
import "../../pages/JobPilot/JobPilotPage.css";
import "./JobPilotDashboard.css";
import AISettingsPage from "../../pages/JobPilot/AISettingsPage";
import ApplicationsPage from "../../pages/JobPilot/ApplicationsPage";
import CareerProfilePage from "../../pages/JobPilot/CareerProfilePage";
import DiscoverJobsPage from "../../pages/JobPilot/DiscoverJobsPage";
import EmailTrackerPage from "../../pages/JobPilot/EmailTrackerPage";
import JobDetailsPage from "../../pages/JobPilot/JobDetailsPage";
import OverviewPage from "../../pages/JobPilot/OverviewPage";
import ResumeStudioPage from "../../pages/JobPilot/ResumeStudioPage";

export type JobPilotSection =
  | "overview"
  | "career"
  | "discover"
  | "job-details"
  | "resume"
  | "applications"
  | "emails"
  | "settings";

export default function JobPilotDashboard() {
  const [activeSection, setActiveSection] =
    useState<JobPilotSection>("overview");

  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);

  function openJob(jobId: string) {
    setSelectedJobId(jobId);
    setActiveSection("job-details");
  }

  function renderPage() {
    switch (activeSection) {
      case "overview":
        return <OverviewPage navigate={setActiveSection} />;

      case "career":
        return <CareerProfilePage />;

      case "discover":
        return <DiscoverJobsPage openJob={openJob} />;

      case "job-details":
        return (
          <JobDetailsPage
            jobId={selectedJobId}
            goBack={() => setActiveSection("discover")}
          />
        );

      case "resume":
        return <ResumeStudioPage />;

      case "applications":
        return <ApplicationsPage />;

      case "emails":
        return <EmailTrackerPage />;

      case "settings":
        return <AISettingsPage />;

      default:
        return <OverviewPage navigate={setActiveSection} />;
    }
  }

  return (
    <div className="jp-dashboard">
      {/* JobPilot workspace header */}
      <header className="jp-workspace-header">
        <div className="jp-workspace-brand">
          <div className="jp-workspace-logo">
            <BriefcaseBusiness size={19} />
          </div>

          <div>
            <div className="jp-workspace-title">
              JobPilot
              <span className="jp-workspace-version">AI</span>
            </div>

            <p>Your career intelligence workspace</p>
          </div>
        </div>

        <div className="jp-workspace-status">
          <span className="jp-status-indicator" />
          <Sparkles size={14} />
          AI WORKSPACE
        </div>
      </header>

      {/* Horizontal section navigation */}
      <JobPilotNavigation
        activeSection={activeSection}
        onNavigate={setActiveSection}
      />

      {/* Active section */}
      <main className="jp-main">
        <div className="jp-main-content">{renderPage()}</div>
      </main>
    </div>
  );
}
