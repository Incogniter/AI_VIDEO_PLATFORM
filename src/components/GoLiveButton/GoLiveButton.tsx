import { useNavigate } from "react-router-dom";
import { Video } from "lucide-react";
import { useAuth } from "../../auth/AuthProvider";
import { useAuthDialog } from "../../auth/AuthDialogProvider";
import "./GoLiveButton.css";

interface GoLiveButtonProps {
  mobile?: boolean;
}

export default function GoLiveButton({
  mobile = false,
}: GoLiveButtonProps) {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { requestAuth } = useAuthDialog();

  function handleGoLive() {
    if (!user) {
      requestAuth("/live/studio");
      return;
    }

    navigate("/live/studio");
  }

  return (
    <button
      type="button"
      className={`go-live-button ${mobile ? "go-live-mobile" : ""}`}
      onClick={handleGoLive}
      aria-label="Go Live"
      title="Start a live stream"
    >
      <Video size={18} />
      <span>Go Live</span>
    </button>
  );
}
