import { useState } from "react";
import { Sparkles } from "lucide-react";
import JobPilotPageHeader from "../../components/JobPilot/JobPilotPageHeader";

export default function AISettingsPage() {
  const [provider, setProvider] = useState("gemini");

  return (
    <div className="jp-page">
      <JobPilotPageHeader
        eyebrow="CONFIGURATION / AI"
        title="AI settings."
        description="Configure the intelligence layer behind JobPilot."
      />

      <div className="jp-form-card">
        <div className="jp-settings-heading">
          <Sparkles size={20} />

          <div>
            <h2>AI provider</h2>
            <p>Choose the model provider for career analysis.</p>
          </div>
        </div>

        <label>
          Provider
          <select
            value={provider}
            onChange={(e) => setProvider(e.target.value)}
          >
            <option value="gemini">Google Gemini</option>
          </select>
        </label>

        <label>
          API key
          <input
            type="password"
            placeholder="Configure securely through backend settings"
            disabled
          />
        </label>

        <button type="button" className="jp-primary-button" disabled>
          Save AI configuration
        </button>

        <small className="jp-integration-note">
          API keys must be stored on the backend, never in frontend environment
          variables or browser storage.
        </small>
      </div>
    </div>
  );
}
