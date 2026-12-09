import {
  LayoutDashboard,
  UserRound,
  Search,
  FileText,
  BriefcaseBusiness,
  Mail,
  Settings,
} from "lucide-react";

import type { JobPilotSection } from "./JobPilotDashboard";

type Props = {
  activeSection: JobPilotSection;
  onNavigate: (section: JobPilotSection) => void;
};

const navigation = [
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
  {
    id: "settings",
    label: "AI Settings",
    icon: Settings,
  },
] satisfies {
  id: JobPilotSection;
  label: string;
  icon: typeof LayoutDashboard;
}[];

export default function JobPilotNavigation({
  activeSection,
  onNavigate,
}: Props) {
  const currentSection =
    activeSection === "job-details" ? "discover" : activeSection;

  return (
    <nav className="jp-horizontal-nav" aria-label="JobPilot sections">
      <div className="jp-horizontal-nav-inner">
        {navigation.map((item) => {
          const Icon = item.icon;
          const isActive = currentSection === item.id;

          return (
            <button
              key={item.id}
              type="button"
              aria-current={isActive ? "page" : undefined}
              className={`jp-horizontal-nav-item ${isActive ? "active" : ""}`}
              onClick={() => onNavigate(item.id)}
            >
              <Icon size={16} />

              <span>{item.label}</span>
            </button>
          );
        })}
      </div>
    </nav>
  );
}
