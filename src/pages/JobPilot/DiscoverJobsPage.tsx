import { useState } from "react";
import { Search, Plus } from "lucide-react";

import JobPilotPageHeader from "../../components/JobPilot/JobPilotPageHeader";
type Props = {
  openJob: (jobId: string) => void;
};

export default function DiscoverJobsPage({ openJob }: Props) {
  const [search, setSearch] = useState("");

  return (
    <div className="jp-page">
      <JobPilotPageHeader
        eyebrow="OPPORTUNITIES / DISCOVERY"
        title="Discover jobs."
        description="Find opportunities and evaluate how well they match your profile."
      />

      <div className="jp-search-panel">
        <Search size={18} />

        <input
          placeholder="Search job title, company or skill..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />

        <button type="button" disabled>
          Search
        </button>
      </div>

      <div className="jp-section-title">
        <div>
          <span>JOB INVENTORY</span>
          <h2>Available opportunities</h2>
        </div>

        <button type="button" className="jp-secondary-button" disabled>
          <Plus size={15} />
          Add job URL
        </button>
      </div>

      <div className="jp-empty-state">
        <Search size={28} />

        <h3>No jobs discovered yet</h3>

        <p>
          Job discovery will connect to supported job sources, public ATS
          listings and manually submitted job links.
        </p>
      </div>

      {/* Job detail navigation will be activated once job records exist. */}
      <button type="button" hidden onClick={() => openJob("placeholder")}>
        Open job
      </button>
    </div>
  );
}
