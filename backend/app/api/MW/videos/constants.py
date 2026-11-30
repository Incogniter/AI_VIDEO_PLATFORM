VIDEO_STORAGE_BUCKET = "synapse-media"
MAX_VIDEO_UPLOAD_BYTES = 50 * 1024 * 1024
SIGNED_UPLOAD_TTL_SECONDS = 2 * 60 * 60
TUS_CHUNK_SIZE_BYTES = 6 * 1024 * 1024

VIDEO_MIME_TYPES_BY_EXTENSION = {
    ".mp4": "video/mp4",
    ".m4v": "video/x-m4v",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
}
