import { useEffect, useState } from "react";
import { MessageCircle, X } from "lucide-react";
import { useNavigate } from "react-router-dom";

import "./ChatToast.css";

type ChatToastData = {
  conversationId: string;
  senderId: string;
  senderName: string;
  senderAvatar: string | null;
  content: string;
};

export default function ChatToast() {
  const [toast, setToast] = useState<ChatToastData | null>(null);
  const navigate = useNavigate();

  useEffect(() => {
    let timer: number | undefined;

    function handleToast(event: Event) {
      const customEvent = event as CustomEvent<ChatToastData>;

      if (!customEvent.detail?.conversationId) return;

      setToast(customEvent.detail);

      if (timer) {
        window.clearTimeout(timer);
      }

      timer = window.setTimeout(() => {
        setToast(null);
      }, 5000);
    }

    window.addEventListener("synapse:chat-toast", handleToast);

    return () => {
      window.removeEventListener("synapse:chat-toast", handleToast);

      if (timer) {
        window.clearTimeout(timer);
      }
    };
  }, []);

  if (!toast) return null;

  function openConversation() {
    navigate(
      `/inbox?conversation=${encodeURIComponent(toast!.conversationId)}`,
    );

    setToast(null);
  }

  return (
    <div className="chat-toast" role="status">
      <button
        type="button"
        className="chat-toast-main"
        onClick={openConversation}
      >
        <div className="chat-toast-icon">
          {toast.senderAvatar ? (
            <img src={toast.senderAvatar} alt="" />
          ) : (
            <MessageCircle size={19} />
          )}
        </div>

        <div className="chat-toast-content">
          <strong>{toast.senderName}</strong>
          <span>{toast.content}</span>
          <small>New message · Open conversation</small>
        </div>
      </button>

      <button
        type="button"
        className="chat-toast-close"
        aria-label="Dismiss notification"
        onClick={() => setToast(null)}
      >
        <X size={15} />
      </button>
    </div>
  );
}
