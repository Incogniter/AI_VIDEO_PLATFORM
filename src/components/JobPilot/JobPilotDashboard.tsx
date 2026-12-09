import { useState } from "react";

import JobPilotSidebar from "./JobPilotSidebar";
import "../../pages/JobPilot/JobPilotPage.css";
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
      <JobPilotSidebar
        activeSection={activeSection}
        onNavigate={setActiveSection}
      />

      <main className="jp-main">
        <div className="jp-main-content">{renderPage()}</div>
      </main>
    </div>
  );
}
