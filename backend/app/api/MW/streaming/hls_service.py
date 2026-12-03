import logging
import subprocess
import json
from pathlib import Path


logger = logging.getLogger(__name__)


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

HLS_SEGMENT_SECONDS = 6

HLS_PROCESSING_TIMEOUT_SECONDS = 1800

# Standard encoding profiles.
# Only profiles supported by the source resolution are used.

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

    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(input_path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )

    if result.returncode != 0:
        logger.error(
            "FFprobe failed: file=%s stderr=%s",
            input_path,
            result.stderr[-4000:],
        )

        raise RuntimeError(
            "Could not inspect source video."
        )

    try:
        probe_data = json.loads(result.stdout)

        video_streams = [
            stream
            for stream in probe_data.get("streams", [])
            if stream.get("codec_type") == "video"
        ]

        if not video_streams:
            logger.error(
                "No video stream found: file=%s size=%s "
                "format=%s streams=%s",
                input_path,
                input_path.stat().st_size,
                probe_data.get("format"),
                probe_data.get("streams"),
            )

            raise RuntimeError(
                "Uploaded file contains no video stream."
            )

        video_stream = video_streams[0]

        width = int(video_stream.get("width", 0))
        height = int(video_stream.get("height", 0))

        if width < 2 or height < 2:
            raise RuntimeError(
                f"Invalid video dimensions: {width}x{height}"
            )

        logger.info(
            "Source video dimensions: %sx%s codec=%s",
            width,
            height,
            video_stream.get("codec_name"),
        )

        return width, height

    except (ValueError, TypeError, KeyError) as exc:
        logger.exception(
            "Could not parse video metadata: file=%s",
            input_path,
        )

        raise RuntimeError(
            "Could not determine source video dimensions."
        ) from exc
# ---------------------------------------------------------
# PROFILE SELECTION
# ---------------------------------------------------------

def create_native_profile(
    source_height: int,
) -> dict:
    """
    Create a profile for videos smaller than 240p.

    The source is never upscaled.
    The output height is rounded down to an even number.
    """

    height = source_height - (source_height % 2)

    if height < 2:
        raise ValueError(
            "Source video is too small to encode."
        )

    # Scale bitrate proportionally for low-resolution videos.
    video_bitrate = max(
        100,
        round(height * 1.5),
    )

    maxrate = round(
        video_bitrate * 1.25
    )

    bufsize = video_bitrate * 2

    audio_bitrate = 64

    bandwidth = (
        maxrate + audio_bitrate * 1000
    )

    return {
        "height": height,
        "video_bitrate": f"{video_bitrate}k",
        "maxrate": f"{maxrate}k",
        "bufsize": f"{bufsize}k",
        "audio_bitrate": f"{audio_bitrate}k",
        "bandwidth": bandwidth,
    }


def get_supported_profiles(
    source_height: int,
) -> list[dict]:
    """
    Return all standard profiles supported by the source.

    For videos below 240p, generate one native-resolution
    profile instead of rejecting the video.
    """

    profiles = [
        profile.copy()
        for profile in HLS_PROFILES
        if profile["height"] <= source_height
    ]

    if profiles:
        return profiles

    native_profile = create_native_profile(
        source_height
    )

    logger.info(
        "Using native-resolution HLS profile: %sp",
        native_profile["height"],
    )

    return [native_profile]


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

        # Select the first video stream.
        "-map",
        "0:v:0",

        # Audio is optional.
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

        # Preserve aspect ratio.
        # -2 ensures the calculated width is even.
        "-vf",
        f"scale=-2:{height}:flags=lanczos",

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

        # Calculate width while preserving aspect ratio.
        scaled_width = round(
            source_width * height / source_height
        )

        # H.264 requires even dimensions.
        scaled_width = max(
            2,
            scaled_width - (scaled_width % 2),
        )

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

    if not input_path.exists() or not input_path.is_file():
        raise FileNotFoundError(
            f"Input video not found: {input_path}"
        )

    if input_path.stat().st_size == 0:
        raise ValueError("Input video is empty.")

    output_dir.mkdir(parents=True, exist_ok=True)

    started_at = __import__("time").monotonic()

    source_width, source_height = get_video_dimensions(
        input_path
    )

    profiles = get_supported_profiles(source_height)

    filter_parts = []
    output_maps = []

    split_outputs = "".join(
        f"[source{index}]"
        for index in range(len(profiles))
    )

    filter_parts.append(
        f"[0:v:0]split={len(profiles)}{split_outputs}"
    )

    for index, profile in enumerate(profiles):

        height = profile["height"]

        variant_dir = output_dir / f"{height}p"
        variant_dir.mkdir(parents=True, exist_ok=True)

        filter_parts.append(
            f"[source{index}]"
            f"scale=-2:{height}:flags=lanczos"
            f"[video{index}]"
        )

        output_maps.append({
            "profile": profile,
            "directory": variant_dir,
            "playlist": variant_dir / "index.m3u8",
            "segment_pattern": (
                variant_dir / "segment_%05d.ts"
            ),
            "filter": f"[video{index}]",
        })

    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel", "error",
        "-y",
        "-i", str(input_path),
        "-filter_complex", ";".join(filter_parts),
    ]

    for index, output in enumerate(output_maps):

        profile = output["profile"]

        command.extend([
            "-map", output["filter"],
            "-map", "0:a:0?",

            "-c:v", "libx264",
            "-preset", "veryfast",
            "-profile:v", "high",
            "-pix_fmt", "yuv420p",

            "-b:v", profile["video_bitrate"],
            "-maxrate", profile["maxrate"],
            "-bufsize", profile["bufsize"],

            "-force_key_frames",
            f"expr:gte(t,n_forced*{HLS_SEGMENT_SECONDS})",

            "-sc_threshold", "0",

            "-c:a", "aac",
            "-b:a", profile["audio_bitrate"],
            "-ac", "2",

            "-f", "hls",
            "-hls_time", str(HLS_SEGMENT_SECONDS),
            "-hls_playlist_type", "vod",
            "-hls_flags", "independent_segments",

            "-hls_segment_filename",
            str(output["segment_pattern"]),

            str(output["playlist"]),
        ])

    run_command(
        command,
        timeout=HLS_PROCESSING_TIMEOUT_SECONDS,
    )

    generated_playlists = []

    for output in output_maps:

        playlist = output["playlist"]
        height = output["profile"]["height"]

        if not playlist.exists() or playlist.stat().st_size == 0:
            raise RuntimeError(
                f"HLS playlist generation failed for {height}p."
            )

        segments = list(
            output["directory"].glob("segment_*.ts")
        )

        if not segments:
            raise RuntimeError(
                f"No HLS segments generated for {height}p."
            )

        generated_playlists.append(playlist)

        logger.info(
            "Generated HLS rendition: resolution=%sp segments=%s",
            height,
            len(segments),
        )

    master_playlist = generate_master_playlist(
        output_dir=output_dir,
        profiles=profiles,
        source_width=source_width,
        source_height=source_height,
    )

    segments = list(output_dir.rglob("*.ts"))

    total_size = sum(
        file.stat().st_size
        for file in output_dir.rglob("*")
        if file.is_file()
    )

    elapsed = __import__("time").monotonic() - started_at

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
        "processing_seconds": round(elapsed, 2),
    }

    logger.info(
        "HLS generation completed: video=%s resolution=%sx%s "
        "profiles=%s segments=%s size_mb=%.2f duration=%.2fs",
        input_path.name,
        source_width,
        source_height,
        len(profiles),
        len(segments),
        total_size / (1024 * 1024),
        elapsed,
    )

    return result