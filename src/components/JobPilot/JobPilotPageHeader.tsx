import { Bell, Sparkles } from "lucide-react";

type Props = {
  eyebrow: string;
  title: string;
  description: string;
};

export default function JobPilotPageHeader({
  eyebrow,
  title,
  description,
}: Props) {
  return (
    <header className="jp-page-header">
      <div>
        <div className="jp-eyebrow">{eyebrow}</div>

        <h1>{title}</h1>

        <p>{description}</p>
      </div>

      <div className="jp-header-actions">
        <span className="jp-ai-status">
          <Sparkles size={14} />
          AI WORKSPACE
        </span>

        <button
          type="button"
          className="jp-notification-button"
          aria-label="Notifications"
        >
          <Bell size={17} />
        </button>
      </div>
    </header>
  );
}
