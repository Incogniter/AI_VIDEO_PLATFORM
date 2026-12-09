import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";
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

const validSections: JobPilotSection[] = [
  "overview",
  "career",
  "discover",
  "job-details",
  "resume",
  "applications",
  "emails",
  "settings",
];

export default function JobPilotDashboard() {
  const [searchParams, setSearchParams] = useSearchParams();

  const activeSection = useMemo<JobPilotSection>(() => {
    const section = searchParams.get("section");

    if (
      section &&
      validSections.includes(section as JobPilotSection)
    ) {
      return section as JobPilotSection;
    }

    return "overview";
  }, [searchParams]);

  const selectedJobId = searchParams.get("jobId");

  const navigateToSection = useCallback(
    (section: JobPilotSection) => {
      const next = new URLSearchParams(searchParams);

      next.set("section", section);

      if (section !== "job-details") {
        next.delete("jobId");
      }

      setSearchParams(next);
    },
    [searchParams, setSearchParams],
  );

  const openJob = useCallback(
    (jobId: string) => {
      const next = new URLSearchParams(searchParams);

      next.set("section", "job-details");
      next.set("jobId", jobId);

      setSearchParams(next);
    },
    [searchParams, setSearchParams],
  );

  const goBackToDiscover = useCallback(() => {
    navigateToSection("discover");
  }, [navigateToSection]);

  function renderPage() {
    switch (activeSection) {
      case "overview":
        return <OverviewPage navigate={navigateToSection} />;

      case "career":
        return <CareerProfilePage />;

      case "discover":
        return <DiscoverJobsPage openJob={openJob} />;

      case "job-details":
        return (
          <JobDetailsPage
            jobId={selectedJobId}
            goBack={goBackToDiscover}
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
        return <OverviewPage navigate={navigateToSection} />;
    }
  }

  return (
    <div className="jp-dashboard">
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

      <JobPilotNavigation
        activeSection={activeSection}
        onNavigate={navigateToSection}
      />

      <main className="jp-main">
        <div className="jp-main-content">
          {renderPage()}
        </div>
      </main>
    </div>
  );
};