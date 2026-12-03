import { useEffect, useState } from "react";
import { Pencil, X } from "lucide-react";
import "./WatchMetadataEditor.css"
import { useUpdateVideoMetadata } from "../../hooks/useWatch";

type Props = {
  videoId: string;
  title: string;
  description: string;
};

export default function WatchMetadataEditor({
  videoId,
  title,
  description,
}: Props) {
  const [open, setOpen] = useState(false);
  const [newTitle, setNewTitle] = useState(title);
  const [newDescription, setNewDescription] = useState(description);

  const updateMetadata = useUpdateVideoMetadata(videoId);

  useEffect(() => {
    setNewTitle(title);
    setNewDescription(description);
  }, [title, description]);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (!newTitle.trim()) return;

    try {
      await updateMetadata.mutateAsync({
        title: newTitle.trim(),
        description: newDescription.trim(),
      });

      setOpen(false);
    } catch (error) {
      console.error("Metadata update failed:", error);
    }
  }

  return (
    <>
      <button
        type="button"
        className="watch-edit-metadata-button"
        onClick={() => setOpen(true)}
      >
        <Pencil size={14} />
        Edit video
      </button>

      {open && (
        <div className="watch-metadata-overlay">
          <form className="watch-metadata-dialog" onSubmit={handleSubmit}>
            <div className="watch-metadata-header">
              <h2>Edit video details</h2>

              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close"
              >
                <X size={18} />
              </button>
            </div>

            <label>
              Video title
              <input
                value={newTitle}
                onChange={(event) => setNewTitle(event.target.value)}
                maxLength={120}
                required
              />
            </label>

            <label>
              Description
              <textarea
                value={newDescription}
                onChange={(event) => setNewDescription(event.target.value)}
                maxLength={2000}
                rows={6}
              />
            </label>

            {updateMetadata.isError && (
              <p role="alert">
                Could not update video details. Check that you own this video.
              </p>
            )}

            <button
              type="submit"
              disabled={updateMetadata.isPending || !newTitle.trim()}
            >
              {updateMetadata.isPending ? "Saving..." : "Save changes"}
            </button>
          </form>
        </div>
      )}
    </>
  );
}
