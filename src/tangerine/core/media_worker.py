from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from tangerine.core import deps
from tangerine.core.jobs import Job, ToolError

AUDIO_CODECS: dict[str, list[str]] = {
    ".mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
    ".m4a": ["-c:a", "aac", "-b:a", "192k"],
    ".aac": ["-c:a", "aac", "-b:a", "192k"],
    ".wav": ["-c:a", "pcm_s16le"],
    ".aiff": ["-c:a", "pcm_s16be"],
    ".flac": ["-c:a", "flac"],
    ".ogg": ["-c:a", "libvorbis", "-q:a", "5"],
    ".opus": ["-c:a", "libopus", "-b:a", "128k"],
}
EVEN_DIMS = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
H264 = ["-c:v", "libx264", "-preset", "medium", "-pix_fmt", "yuv420p"]

VIDEO_PRESETS = {
    # key: (crf, max height or None, audio bitrate)
    "high": (23, None, "160k"),
    "balanced": (28, None, "128k"),
    "small": (32, 720, "96k"),
}
AUDIO_BITRATES = ("192k", "128k", "96k", "64k")


def _ffprobe() -> str:
    sibling = Path(deps.binary("ffmpeg")).with_name("ffprobe")
    return str(sibling) if sibling.exists() else (shutil.which("ffprobe") or "ffprobe")


def probe(src: Path) -> dict:
    try:
        ffprobe = _ffprobe()
    except Exception:
        return {}
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(src)],
            capture_output=True, text=True, timeout=10,
        )
        return json.loads(out.stdout or "{}")
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return {}


def duration_of(src: Path) -> float | None:
    try:
        return float(probe(src).get("format", {}).get("duration"))
    except (TypeError, ValueError):
        return None


def has_stream(src: Path, kind: str) -> bool:
    return any(s.get("codec_type") == kind for s in probe(src).get("streams", []))


class MediaWorker:
    @staticmethod
    def convert(src: Path, dst: Path, job: Job | None = None) -> Path:
        job = job or Job()
        dst_ext = dst.suffix.lower()
        dur = duration_of(src)
        detail = f"{src.name} → {dst_ext[1:].upper()}"
        inp = ["-i", str(src)]

        if dst_ext == ".gif":
            vf = ("fps=15,scale='min(640,iw)':-2:flags=lanczos,split[a][b];"
                  "[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=sierra2_4a")
            args = [*inp, "-filter_complex", vf, "-loop", "0"]
        elif dst_ext in AUDIO_CODECS:
            args = [*inp, "-vn", "-map_metadata", "0", *AUDIO_CODECS[dst_ext]]
        elif dst_ext in (".mp4", ".mov", ".m4v"):
            args = [*inp, "-vf", EVEN_DIMS, *H264, "-crf", "21", "-c:a", "aac", "-b:a", "160k",
                    "-movflags", "+faststart"]
        elif dst_ext == ".webm":
            args = [*inp, "-c:v", "libvpx-vp9", "-crf", "33", "-b:v", "0", "-row-mt", "1",
                    "-deadline", "good", "-cpu-used", "4", "-c:a", "libopus", "-b:a", "128k"]
        elif dst_ext == ".mkv":
            # Matroska holds almost any codec: remux without re-encoding first.
            try:
                job.run_ffmpeg([*inp, "-map", "0", "-c", "copy", str(dst)], dur, detail)
                return dst
            except ToolError:
                job.check()
                args = [*inp, *H264, "-crf", "21", "-c:a", "aac", "-b:a", "160k"]
        else:
            args = [*inp]
        job.run_ffmpeg([*args, str(dst)], dur, detail)
        return dst

    @staticmethod
    def compress_video(src: Path, dst: Path, job: Job | None = None, preset: str = "balanced") -> Path:
        job = job or Job()
        crf, max_h, abr = VIDEO_PRESETS.get(preset, VIDEO_PRESETS["balanced"])
        vf = f"scale=-2:'min({max_h},ih)'" if max_h else EVEN_DIMS
        if max_h:
            vf += ",scale=trunc(iw/2)*2:trunc(ih/2)*2"
        job.run_ffmpeg(
            ["-i", str(src), "-vf", vf, *H264, "-crf", str(crf), "-c:a", "aac", "-b:a", abr,
             "-movflags", "+faststart", str(dst)],
            duration_of(src), f"Compressing {src.name}",
        )
        return dst

    @staticmethod
    def compress_audio(src: Path, dst: Path, job: Job | None = None, bitrate: str = "128k") -> Path:
        job = job or Job()
        codec = {".mp3": "libmp3lame", ".m4a": "aac", ".aac": "aac", ".ogg": "libvorbis",
                 ".opus": "libopus"}.get(dst.suffix.lower(), "libmp3lame")
        job.run_ffmpeg(
            ["-i", str(src), "-vn", "-map_metadata", "0", "-c:a", codec, "-b:a", bitrate, str(dst)],
            duration_of(src), f"Compressing {src.name}",
        )
        return dst

    # Kept for backwards compatibility with older callers.
    @staticmethod
    def compress_media(src: Path, dst: Path, job: Job | None = None) -> Path:
        if src.suffix.lower() in AUDIO_CODECS:
            return MediaWorker.compress_audio(src, dst, job)
        return MediaWorker.compress_video(src, dst, job)

    @staticmethod
    def trim(src: Path, dst: Path, start: float, end: float, job: Job | None = None,
             precise: bool = True) -> Path:
        job = job or Job()
        length = max(0.05, end - start)
        is_video = has_stream(src, "video")
        if precise and is_video:
            codec = (["-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-c:a", "libopus"]
                     if dst.suffix.lower() == ".webm"
                     else [*H264, "-crf", "20", "-c:a", "aac", "-b:a", "192k"])
            args = ["-ss", f"{start:.3f}", "-i", str(src), "-t", f"{length:.3f}", *codec]
        elif is_video:
            args = ["-ss", f"{start:.3f}", "-i", str(src), "-t", f"{length:.3f}", "-c", "copy",
                    "-avoid_negative_ts", "make_zero"]
        else:
            codec = AUDIO_CODECS.get(dst.suffix.lower(), ["-c:a", "copy"])
            args = ["-ss", f"{start:.3f}", "-i", str(src), "-t", f"{length:.3f}", "-vn", *codec]
        job.run_ffmpeg([*args, str(dst)], length, f"Trimming {src.name}")
        return dst

    @staticmethod
    def trim_media(src: Path, dst: Path, start_sec: str = "00:00:00", duration_sec: str = "00:00:15",
                   job: Job | None = None) -> Path:
        """Legacy HH:MM:SS API."""
        def secs(t: str) -> float:
            parts = [float(x) for x in t.split(":")]
            while len(parts) < 3:
                parts.insert(0, 0.0)
            return parts[0] * 3600 + parts[1] * 60 + parts[2]
        start = secs(start_sec)
        return MediaWorker.trim(src, dst, start, start + secs(duration_sec), job)

    @staticmethod
    def extract_audio(src: Path, dst: Path, job: Job | None = None) -> Path:
        job = job or Job()
        if not has_stream(src, "audio"):
            raise ToolError("this video has no audio track")
        job.run_ffmpeg(["-i", str(src), "-vn", *AUDIO_CODECS[".mp3"], str(dst)],
                       duration_of(src), f"Extracting audio from {src.name}")
        return dst

    @staticmethod
    def mute(src: Path, dst: Path, job: Job | None = None) -> Path:
        job = job or Job()
        job.run_ffmpeg(["-i", str(src), "-map", "0:v", "-c", "copy", "-an", str(dst)],
                       duration_of(src), f"Removing audio from {src.name}")
        return dst

    @staticmethod
    def normalize(src: Path, dst: Path, job: Job | None = None) -> Path:
        job = job or Job()
        codec = AUDIO_CODECS.get(dst.suffix.lower(), AUDIO_CODECS[".mp3"])
        job.run_ffmpeg(["-i", str(src), "-vn", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                        "-ar", "48000", *codec, str(dst)],
                       duration_of(src), f"Normalizing {src.name}")
        return dst

    # ---- previews for the trim dialog ----------------------------------
    @staticmethod
    def filmstrip(src: Path, out_png: Path, duration: float, frames: int = 10, height: int = 56) -> Path | None:
        try:
            ffmpeg = deps.binary("ffmpeg")
            fps = frames / max(duration, 0.1)
            subprocess.run(
                [ffmpeg, "-v", "error", "-y", "-i", str(src), "-frames:v", "1",
                 "-vf", f"fps={fps:.5f},scale=-2:{height},tile={frames}x1", str(out_png)],
                capture_output=True, timeout=30, check=True,
            )
            return out_png if out_png.exists() else None
        except Exception:
            return None

    @staticmethod
    def waveform(src: Path, out_png: Path, width: int = 640, height: int = 56,
                 color: str = "0xFF7E14") -> Path | None:
        try:
            ffmpeg = deps.binary("ffmpeg")
            subprocess.run(
                [ffmpeg, "-v", "error", "-y", "-i", str(src), "-filter_complex",
                 f"aformat=channel_layouts=mono,showwavespic=s={width}x{height}:colors={color}",
                 "-frames:v", "1", str(out_png)],
                capture_output=True, timeout=30, check=True,
            )
            return out_png if out_png.exists() else None
        except Exception:
            return None
