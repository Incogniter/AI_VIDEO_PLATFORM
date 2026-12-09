import JobPilotPageHeader from "../../components/JobPilot/JobPilotPageHeader";

type Props = {
  jobId: string | null;
  goBack: () => void;
};

export default function JobDetailsPage({ jobId, goBack }: Props) {
  return (
    <div className="jp-page">
      <JobPilotPageHeader
        eyebrow="OPPORTUNITIES / JOB DETAILS"
        title="Job details"
        description="Review the role, requirements and AI-generated fit analysis."
      />

      <div className="jp-empty-state">
        <h3>Job details unavailable</h3>

        <p>
          {jobId
            ? "This job has not been loaded from the job database yet."
            : "Select a job from Discover Jobs to view its details."}
        </p>

        <button className="jp-primary-button" onClick={goBack}>
          Back to Discover Jobs
        </button>
      </div>
    </div>
  );
}
