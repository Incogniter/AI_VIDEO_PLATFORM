import logging
import subprocess

from pathlib import Path


logger = logging.getLogger(__name__)


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

HLS_SEGMENT_SECONDS = 6

HLS_PROCESSING_TIMEOUT_SECONDS = 1800

# Target resolution and encoding configuration.
#
# We only generate resolutions supported by the source.
# We never upscale a video.

HLS_PROFILES = [
    {
        "height": 240,
        "video_bitrate": "400k",
        "maxrate": "500k",
        "bufsize": "800k",
        "audio_bitrate": "64k",
        "bandwidth": 500000,
    },
    {
        "height": 360,
        "video_bitrate": "800k",
        "maxrate": "1000k",
        "bufsize": "1600k",
        "audio_bitrate": "96k",
        "bandwidth": 1000000,
    },
    {
        "height": 480,
        "video_bitrate": "1400k",
        "maxrate": "1750k",
        "bufsize": "2800k",
        "audio_bitrate": "128k",
        "bandwidth": 1800000,
    },
    {
        "height": 720,
        "video_bitrate": "2800k",
        "maxrate": "3500k",
        "bufsize": "5600k",
        "audio_bitrate": "128k",
        "bandwidth": 3600000,
    },
    {
        "height": 1080,
        "video_bitrate": "5000k",
        "maxrate": "6250k",
        "bufsize": "10000k",
        "audio_bitrate": "192k",
        "bandwidth": 6500000,
    },
]


# ---------------------------------------------------------
# COMMAND EXECUTION
# ---------------------------------------------------------

def run_command(
    command: list[str],
    timeout: int,
) -> subprocess.CompletedProcess:

    logger.info(
        "Executing media command: %s",
        " ".join(command[:8]),
    )

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=timeout,
    )

    if result.returncode != 0:

        logger.error(
            "Media command failed: %s",
            result.stderr[-4000:],
        )

        raise RuntimeError(
            "Video transcoding failed. "
            f"FFmpeg exit code: {result.returncode}"
        )

    return result


# ---------------------------------------------------------
# SOURCE VIDEO INFORMATION
# ---------------------------------------------------------

def get_video_dimensions(
    input_path: Path,
) -> tuple[int, int]:

    result = run_command(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "csv=s=x:p=0",
            str(input_path),
        ],
        timeout=30,
    )

    dimensions = result.stdout.strip()

    try:
        width, height = map(
            int,
            dimensions.split("x"),
        )
    except (ValueError, TypeError) as exc:
        raise RuntimeError(
            "Could not determine source video dimensions."
        ) from exc

    if width <= 0 or height <= 0:
        raise RuntimeError(
            "Invalid source video dimensions."
        )

    return width, height


# ---------------------------------------------------------
# PROFILE SELECTION
# ---------------------------------------------------------

def get_supported_profiles(
    source_height: int,
) -> list[dict]:

    profiles = [
        profile
        for profile in HLS_PROFILES
        if profile["height"] <= source_height
    ]

    if not profiles:
        raise ValueError(
            "Source video resolution is too low "
            "for the configured HLS profiles."
        )

    return profiles


# ---------------------------------------------------------
# HLS VARIANT GENERATION
# ---------------------------------------------------------

def generate_variant(
    input_path: Path,
    output_dir: Path,
    profile: dict,
) -> Path:

    height = profile["height"]

    variant_dir = output_dir / f"{height}p"

    variant_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    playlist_path = variant_dir / "index.m3u8"

    segment_pattern = (
        variant_dir / "segment_%05d.ts"
    )

    command = [
        "ffmpeg",

        "-hide_banner",
        "-loglevel",
        "error",

        "-y",

        "-i",
        str(input_path),

        # Select the first video and optional audio stream.
        "-map",
        "0:v:0",

        "-map",
        "0:a:0?",

        # Video encoding.
        "-c:v",
        "libx264",

        "-preset",
        "veryfast",

        "-profile:v",
        "high",

        "-pix_fmt",
        "yuv420p",

        "-vf",
        f"scale=-2:{height}",

        "-b:v",
        profile["video_bitrate"],

        "-maxrate",
        profile["maxrate"],

        "-bufsize",
        profile["bufsize"],

        # Consistent segment boundaries.
        "-force_key_frames",
        f"expr:gte(t,n_forced*{HLS_SEGMENT_SECONDS})",

        "-sc_threshold",
        "0",

        # Audio encoding.
        "-c:a",
        "aac",

        "-b:a",
        profile["audio_bitrate"],

        "-ac",
        "2",

        # HLS configuration.
        "-f",
        "hls",

        "-hls_time",
        str(HLS_SEGMENT_SECONDS),

        "-hls_playlist_type",
        "vod",

        "-hls_flags",
        "independent_segments",

        "-hls_segment_filename",
        str(segment_pattern),

        str(playlist_path),
    ]

    run_command(
        command,
        timeout=HLS_PROCESSING_TIMEOUT_SECONDS,
    )

    if (
        not playlist_path.exists()
        or playlist_path.stat().st_size == 0
    ):
        raise RuntimeError(
            f"HLS playlist generation failed for {height}p."
        )

    segments = list(
        variant_dir.glob("segment_*.ts")
    )

    if not segments:
        raise RuntimeError(
            f"No HLS segments generated for {height}p."
        )

    logger.info(
        "Generated %s HLS segments for %sp.",
        len(segments),
        height,
    )

    return playlist_path


# ---------------------------------------------------------
# MASTER PLAYLIST GENERATION
# ---------------------------------------------------------

def generate_master_playlist(
    output_dir: Path,
    profiles: list[dict],
    source_width: int,
    source_height: int,
) -> Path:

    master_path = output_dir / "master.m3u8"

    lines = [
        "#EXTM3U",
        "#EXT-X-VERSION:3",
    ]

    for profile in profiles:

        height = profile["height"]

        scaled_width = round(
            source_width * height / source_height
        )

        # H.264 requires even dimensions.
        scaled_width -= scaled_width % 2

        bandwidth = profile["bandwidth"]

        lines.append(
            (
                f"#EXT-X-STREAM-INF:"
                f"BANDWIDTH={bandwidth},"
                f"RESOLUTION={scaled_width}x{height},"
                f"NAME=\"{height}p\""
            )
        )

        lines.append(
            f"{height}p/index.m3u8"
        )

    master_path.write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )

    return master_path


# ---------------------------------------------------------
# MAIN HLS GENERATION FUNCTION
# ---------------------------------------------------------

def generate_hls(
    input_path: Path,
    output_dir: Path,
) -> dict:

    input_path = Path(input_path)
    output_dir = Path(output_dir)

    if not input_path.exists():
        raise FileNotFoundError(
            f"Input video not found: {input_path}"
        )

    if input_path.stat().st_size == 0:
        raise ValueError(
            "Input video is empty."
        )

    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    logger.info(
        "Starting HLS transcoding: %s",
        input_path.name,
    )

    source_width, source_height = get_video_dimensions(
        input_path
    )

    profiles = get_supported_profiles(
        source_height
    )

    generated_playlists = []

    for profile in profiles:

        playlist = generate_variant(
            input_path=input_path,
            output_dir=output_dir,
            profile=profile,
        )

        generated_playlists.append(
            playlist
        )

    master_playlist = generate_master_playlist(
        output_dir=output_dir,
        profiles=profiles,
        source_width=source_width,
        source_height=source_height,
    )

    segments = list(
        output_dir.rglob("*.ts")
    )

    total_size = sum(
        file.stat().st_size
        for file in output_dir.rglob("*")
        if file.is_file()
    )

    result = {
        "master_playlist": master_playlist,
        "variants": generated_playlists,
        "resolutions": [
            profile["height"]
            for profile in profiles
        ],
        "segment_count": len(segments),
        "total_size_bytes": total_size,
        "source_width": source_width,
        "source_height": source_height,
    }

    logger.info(
        "HLS generation completed: %s",
        result,
    )

    return result
