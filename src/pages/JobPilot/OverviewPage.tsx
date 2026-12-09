import {
  ArrowRight,
  BriefcaseBusiness,
  FileText,
  Gauge,
  Target,
  UserRound,
  Sparkles,
} from "lucide-react";
import type { JobPilotSection } from "../../components/JobPilot/JobPilotDashboard";
import JobPilotPageHeader from "../../components/JobPilot/JobPilotPageHeader";

type Props = {
  navigate: (section: JobPilotSection) => void;
};

export default function OverviewPage({ navigate }: Props) {
  return (
    <div className="jp-page">
      <JobPilotPageHeader
        eyebrow="CAREER OPERATIONS / OVERVIEW"
        title="Your career command center."
        description="Discover opportunities, evaluate your fit and manage your applications."
      />

      <section className="jp-welcome-card">
        <div className="jp-welcome-icon">
          <Sparkles size={22} />
        </div>

        <div>
          <strong>Your JobPilot workspace is ready.</strong>

          <p>
            Start by completing your career profile. Your preferences will help
            rank opportunities and generate relevant matches.
          </p>
        </div>

        <button type="button" onClick={() => navigate("career")}>
          Complete profile
          <ArrowRight size={15} />
        </button>
      </section>

      <section className="jp-section">
        <div className="jp-section-title">
          <div>
            <span>YOUR PROGRESS</span>
            <h2>Job search overview</h2>
          </div>
        </div>

        <div className="jp-stat-grid">
          <article className="jp-stat-card">
            <Target />
            <span>Matched jobs</span>
            <strong>—</strong>
            <small>Awaiting job discovery</small>
          </article>

          <article className="jp-stat-card">
            <Gauge />
            <span>Average fit score</span>
            <strong>—</strong>
            <small>Awaiting AI analysis</small>
          </article>

          <article className="jp-stat-card">
            <BriefcaseBusiness />
            <span>Applications</span>
            <strong>0</strong>
            <small>No applications tracked</small>
          </article>

          <article className="jp-stat-card">
            <FileText />
            <span>Resume versions</span>
            <strong>0</strong>
            <small>Original resume available</small>
          </article>
        </div>
      </section>

      <section className="jp-section">
        <div className="jp-section-title">
          <div>
            <span>GET STARTED</span>
            <h2>Your next steps</h2>
          </div>
        </div>

        <div className="jp-action-grid">
          <button
            type="button"
            className="jp-action-card"
            onClick={() => navigate("career")}
          >
            <div className="jp-action-icon">
              <UserRound />
            </div>

            <span>STEP 01</span>

            <strong>Build your career profile</strong>

            <p>
              Set your target roles, preferred locations, salary expectations
              and skills.
            </p>

            <ArrowRight />
          </button>

          <button
            type="button"
            className="jp-action-card"
            onClick={() => navigate("discover")}
          >
            <div className="jp-action-icon">
              <BriefcaseBusiness />
            </div>

            <span>STEP 02</span>

            <strong>Discover opportunities</strong>

            <p>
              Collect relevant jobs and evaluate them against your career
              profile.
            </p>

            <ArrowRight />
          </button>

          <button
            type="button"
            className="jp-action-card"
            onClick={() => navigate("resume")}
          >
            <div className="jp-action-icon">
              <FileText />
            </div>

            <span>STEP 03</span>

            <strong>Open Resume Studio</strong>

            <p>Manage your original resume and create job-specific versions.</p>

            <ArrowRight />
          </button>
        </div>
      </section>
    </div>
  );
}
