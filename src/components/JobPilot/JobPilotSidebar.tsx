import {
  LayoutDashboard,
  UserRound,
  Search,
  FileText,
  BriefcaseBusiness,
  Mail,
  Settings,
  ChevronLeft,
} from "lucide-react";

import type { JobPilotSection } from "./JobPilotDashboard";

type Props = {
  activeSection: JobPilotSection;
  onNavigate: (section: JobPilotSection) => void;
};

const navigation = [
  {
    label: "Workspace",
    items: [
      {
        id: "overview",
        label: "Overview",
        icon: LayoutDashboard,
      },
      {
        id: "career",
        label: "Career Profile",
        icon: UserRound,
      },
    ],
  },
  {
    label: "Job Search",
    items: [
      {
        id: "discover",
        label: "Discover Jobs",
        icon: Search,
      },
      {
        id: "applications",
        label: "Applications",
        icon: BriefcaseBusiness,
      },
    ],
  },
  {
    label: "Resources",
    items: [
      {
        id: "resume",
        label: "Resume Studio",
        icon: FileText,
      },
      {
        id: "emails",
        label: "Email Tracker",
        icon: Mail,
      },
    ],
  },
  {
    label: "Configuration",
    items: [
      {
        id: "settings",
        label: "AI Settings",
        icon: Settings,
      },
    ],
  },
] satisfies {
  label: string;
  items: {
    id: JobPilotSection;
    label: string;
    icon: typeof LayoutDashboard;
  }[];
}[];

export default function JobPilotSidebar({ activeSection, onNavigate }: Props) {
  return (
    <aside className="jp-sidebar">
      <div className="jp-sidebar-brand">
        <div className="jp-brand-icon">
          <BriefcaseBusiness size={19} />
        </div>

        <div>
          <strong>JOBPILOT</strong>
          <span>BY STREAMLINE</span>
        </div>
      </div>

      <div className="jp-sidebar-label">ADMIN WORKSPACE</div>

      <nav className="jp-navigation">
        {navigation.map((group) => (
          <div className="jp-nav-group" key={group.label}>
            <div className="jp-nav-heading">{group.label}</div>

            {group.items.map((item) => {
              const Icon = item.icon;

              return (
                <button
                  key={item.id}
                  type="button"
                  className={`jp-nav-item ${
                    activeSection === item.id ? "active" : ""
                  }`}
                  onClick={() => onNavigate(item.id)}
                >
                  <Icon size={17} />

                  <span>{item.label}</span>

                  {activeSection === item.id && (
                    <span className="jp-nav-indicator" />
                  )}
                </button>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="jp-sidebar-footer">
        <div className="jp-sidebar-footer-icon">
          <ChevronLeft size={15} />
        </div>

        <div>
          <strong>Streamline</strong>
          <span>Career workspace</span>
        </div>
      </div>
    </aside>
  );
}
