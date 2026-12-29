#!/usr/bin/env python3
"""本地启动、成片下载与歌词对轨助手；基础功能使用标准库，对轨可选 WhisperX。"""

from __future__ import annotations

import argparse
import copy
from difflib import SequenceMatcher
import importlib.util
import inspect
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
import webbrowser

ROOT = Path(__file__).resolve().parent
PROJECTS = (ROOT / "projects").resolve()
ALLOWED_DOWNLOAD_SUFFIXES = (
    ".volces.com",
    ".volcengine.com",
    ".volcengineapi.com",
    ".volcescdn.com",
)
ASSET_FOLDERS = {
    "image": "images",
    "video": "videos",
    "audio": "audio",
    "script": "scripts",
}
ASSET_EXTENSIONS = {
    "image": {".png", ".jpg", ".jpeg", ".webp", ".gif"},
    "video": {".mp4", ".webm", ".mov", ".m4v"},
    "audio": {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"},
    "script": {".lrc", ".txt", ".md", ".srt", ".vtt", ".json"},
}


# === 对轨音频选择：优先使用“当前歌曲”同目录下的人声 stem，找不到就用原音频 ===
# 注意：不再全局写死某个文件，否则换一首歌也会拿错 stem 去对齐。
def _song_key(name: str) -> str:
    """去掉“人声 / 伴奏 / 原声 / Demucs”等标记，得到用于判断同曲的名字。"""
    lowered = str(name or "").casefold()
    for tag in ("vocals", "vocal", "demucs", "instrumental", "人声", "伴奏", "原声", "分离音频"):
        lowered = lowered.replace(tag.casefold(), "")
    return re.sub(r"[\s_\-·.()（）]+", "", lowered)


def alignment_audio_path(audio_path: Path) -> Path:
    """同目录存在与当前歌曲同名的人声 stem 时优先用它，否则返回原音频。"""
    audio_path = Path(audio_path)
    directory = audio_path.parent
    if directory.name != "audio" or not directory.is_dir():
        return audio_path
    song_key = _song_key(audio_path.stem)
    if len(song_key) < 2:
        return audio_path
    exact, prefix = [], []
    for candidate in sorted(directory.glob("*.wav")):
        if not candidate.is_file() or candidate == audio_path:
            continue
        lowered = candidate.stem.casefold()
        if not any(tag in lowered for tag in ("人声", "vocals", "vocal")):
            continue
        candidate_key = _song_key(candidate.stem)
        if not candidate_key:
            continue
        if candidate_key == song_key:
            exact.append(candidate)
        elif min(len(candidate_key), len(song_key)) >= 4 and (
            candidate_key.startswith(song_key) or song_key.startswith(candidate_key)
        ):
            prefix.append(candidate)
    if exact:
        return exact[0]
    if prefix:
        return prefix[0]
    return audio_path


def extract_lead_vocals_for_single_retry(audio_path: Path, section: dict, workspace: Path) -> Path:
    """只分离当前 Section 及余量，再把主唱 stem 放回完整歌曲时间轴。"""
    separator = ROOT / ".venv-separation/bin/audio-separator"
    model_directory = ROOT / "models/audio-separator"
    model_path = model_directory / "UVR_MDXNET_KARA_2.onnx"
    if not separator.is_file() or not model_path.is_file():
        raise RuntimeError("缺少独立 audio-separator 环境或 Karaoke 2 模型")
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise RuntimeError("主唱分离需要 FFmpeg / FFprobe")
    workspace.mkdir(parents=True, exist_ok=True)
    probe = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(audio_path)],
        capture_output=True, text=True, timeout=30, check=False,
    )
    duration = float((probe.stdout or "").strip())
    padding = 4.0
    clip_start = max(0.0, float(section["start"]) - padding)
    clip_end = min(duration, float(section["end"]) + padding)
    clip_path = workspace / "section_mix.wav"
    commands = [[
        ffmpeg, "-y", "-v", "error", "-ss", str(clip_start), "-t", str(clip_end - clip_start),
        "-i", str(audio_path), "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(clip_path),
    ]]
    for command in commands:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
        if completed.returncode != 0:
            raise RuntimeError(f"Section 音频切片失败：{completed.stderr[-800:]}")
    environment = os.environ.copy()
    environment.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
    with VOCALS_SEPARATION_LOCK:
        completed = subprocess.run([
            str(separator), str(clip_path), "-m", model_path.name,
            "--model_file_dir", str(model_directory), "--output_dir", str(workspace),
            "--output_format", "WAV", "--use_soundfile",
        ], capture_output=True, text=True, timeout=600, check=False, env=environment)
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "未知错误").strip()[-1200:]
        raise RuntimeError(f"Section 主唱分离失败：{detail}")
    leads = [path for path in workspace.glob("*.wav") if "(Vocals)" in path.name]
    if len(leads) != 1:
        raise RuntimeError("Section 主唱分离没有生成唯一 Vocals stem")
    timeline_path = workspace / "section_lead_timeline.wav"
    delay_ms = round(clip_start * 1000)
    completed = subprocess.run([
        ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i",
        f"anullsrc=r=44100:cl=stereo:d={duration}", "-i", str(leads[0]),
        "-filter_complex", f"[1:a]adelay={delay_ms}:all=1[lead];[0:a][lead]amix=inputs=2:duration=first:normalize=0[out]",
        "-map", "[out]", "-c:a", "pcm_s16le", str(timeline_path),
    ], capture_output=True, text=True, timeout=120, check=False)
    if completed.returncode != 0 or not timeline_path.is_file():
        raise RuntimeError(f"主唱时间轴恢复失败：{completed.stderr[-800:]}")
    return timeline_path


ALLINONE_MLX_PATH = ROOT / ".venv-allinone" / "bin" / "allin1-mlx"

ALIGNMENT_LOCK = threading.Lock()
# All-in-One 同时跑两个进程会争抢 Metal 命令队列并互相卡死，必须串行执行。
STRUCTURE_LOCK = threading.Lock()
SCENE_ANALYSIS_LOCK = threading.Lock()
VOCALS_SEPARATION_LOCK = threading.Lock()
ALIGNMENT_MODELS = {}
MODEL_ENDPOINT_CONFIGURED = False
ALIGNMENT_INSTALL_HINT = (
    "请在软件目录运行以下命令修复对轨环境："
    "uv pip install --python .venv/bin/python --only-binary=:all: --no-binary docopt "
    "--overrides requirements-alignment-override.txt -r requirements-alignment.txt"
)


def configure_model_download_endpoint():
    """HuggingFace 不可达时自动改用镜像，避免首次对轨下载模型时长时间超时。"""
    global MODEL_ENDPOINT_CONFIGURED
    if MODEL_ENDPOINT_CONFIGURED:
        return
    MODEL_ENDPOINT_CONFIGURED = True
    if os.environ.get("HF_ENDPOINT"):
        return
    mirror = os.environ.get("BC_HF_ENDPOINT", "https://hf-mirror.com")
    if not mirror:
        return
    try:
        with urlopen(Request("https://huggingface.co", method="HEAD"), timeout=4):
            pass
    except Exception:
        os.environ["HF_ENDPOINT"] = mirror
        sys.stdout.write(f"[本地助手] HuggingFace 不可达，模型下载改用 {mirror}\n")
        sys.stdout.flush()


def install_faster_whisper_compat():
    """WhisperX 3.2.0 未传 faster-whisper 1.1+ 新增的 TranscriptionOptions 字段，补默认值。"""
    try:
        import faster_whisper.transcribe as faster_whisper_transcribe
    except ImportError:
        return
    options = faster_whisper_transcribe.TranscriptionOptions
    if getattr(options, "_bc_compat", False):
        return
    try:
        parameters = inspect.signature(options.__init__).parameters
    except (TypeError, ValueError):
        return
    if "multilingual" not in parameters and "hotwords" not in parameters:
        return

    class CompatTranscriptionOptions(options):
        _bc_compat = True

        def __init__(self, *args, **kwargs):
            kwargs.setdefault("multilingual", False)
            kwargs.setdefault("hotwords", None)
            super().__init__(*args, **kwargs)

    faster_whisper_transcribe.TranscriptionOptions = CompatTranscriptionOptions


def alignment_environment_issue() -> str:
    """提前检查 WhisperX 3.2.0 不兼容的新版 torchaudio / numpy / pyannote。"""
    missing = [name for name in ("whisperx", "matplotlib") if importlib.util.find_spec(name) is None]
    if missing:
        return f"缺少对轨组件：{', '.join(missing)}。{ALIGNMENT_INSTALL_HINT}"
    try:
        import numpy
        import torchaudio
    except ImportError as error:
        return f"对轨组件导入失败：{error}。{ALIGNMENT_INSTALL_HINT}"
    if not hasattr(torchaudio, "set_audio_backend") or not hasattr(torchaudio, "info"):
        return f"torchaudio {getattr(torchaudio, '__version__', '未知版本')} 已移除 pyannote-audio 3.1.1 需要的接口。{ALIGNMENT_INSTALL_HINT}"
    if not hasattr(numpy, "NaN"):
        return f"numpy {getattr(numpy, '__version__', '未知版本')} 与 pyannote-audio 3.1.1 不兼容。{ALIGNMENT_INSTALL_HINT}"
    return ""


def alignment_text(value: str) -> str:
    return "".join(re.findall(r"[\w㐀-鿿]+", value.casefold(), flags=re.UNICODE))


def rough_lyric_segments(lines: list[str], speech_segments: list[dict]) -> tuple[list[dict], list[float]]:
    """用 ASR 仅提供粗分段，正式时间由已有文本的强制对齐重新计算。"""
    if not speech_segments:
        raise WorkspaceError(422, "音频中未检测到可用于对轨的人声", "AlignmentError")
    rough = []
    similarities = []
    position = 0
    for line in lines:
        target = alignment_text(line)
        best = None
        first = max(0, position - 1)
        last = min(len(speech_segments), position + 4)
        for start_index in range(first, last):
            combined = ""
            for end_index in range(start_index, min(len(speech_segments), start_index + 5)):
                combined += speech_segments[end_index].get("text", "")
                candidate = alignment_text(combined)
                if not target or not candidate:
                    continue
                score = SequenceMatcher(None, target, candidate).ratio()
                if best is None or score > best[0]:
                    best = (score, start_index, end_index)
        if best is None:
            best = (0.0, min(position, len(speech_segments) - 1), min(position, len(speech_segments) - 1))
        score, start_index, end_index = best
        start = float(speech_segments[start_index]["start"])
        end = max(start + 0.05, float(speech_segments[end_index]["end"]))
        rough.append({"text": line, "start": start, "end": end})
        similarities.append(score)
        position = max(position, end_index)
    return rough, similarities


def global_ctc_lyric_alignment(words: list[dict], lines: list[str]) -> list[dict] | None:
    """把整段歌词与 CTC 字序列做全局顺序匹配，再按匹配结果分行。"""
    if not words:
        return None
    expected = "".join(alignment_text(line) for line in lines)
    actual_chars = []
    for word_index, word in enumerate(words):
        actual_chars.extend((char, word_index) for char in word["normalized"])
    actual = "".join(char for char, _ in actual_chars)
    n, m = len(expected), len(actual_chars)
    if not n or not m or n * m > 2_000_000:
        return None

    dp = [[float("inf")] * (m + 1) for _ in range(n + 1)]
    back = {}
    dp[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            current = dp[i][j]
            if current == float("inf"):
                continue
            if i < n and j < m:
                cost = 0.0 if expected[i] == actual[j] else 1.2
                if current + cost < dp[i + 1][j + 1]:
                    dp[i + 1][j + 1] = current + cost
                    back[(i + 1, j + 1)] = ("diag", i, j)
            if i < n and current + 0.65 < dp[i + 1][j]:
                dp[i + 1][j] = current + 0.65
                back[(i + 1, j)] = ("delete", i, j)
            if j < m and current + 0.65 < dp[i][j + 1]:
                dp[i][j + 1] = current + 0.65
                back[(i, j + 1)] = ("insert", i, j)
    matches = {}
    i, j = n, m
    while i or j:
        step = back.get((i, j))
        if step is None:
            return None
        direction, previous_i, previous_j = step
        if direction == "diag":
            matches[i - 1] = j - 1
        i, j = previous_i, previous_j
    exact = sum(1 for index, actual_index in matches.items() if expected[index] == actual[actual_index])
    if exact / n < 0.5:
        return None

    rows = []
    expected_offset = 0
    for line in lines:
        line_text = alignment_text(line)
        line_end_offset = expected_offset + len(line_text)
        picked_indices = []
        for expected_index in range(expected_offset, line_end_offset):
            actual_index = matches.get(expected_index)
            if actual_index is not None:
                picked_indices.append(actual_chars[actual_index][1])
        picked_indices = sorted(set(picked_indices))
        picked = [words[index] for index in picked_indices]
        scores = [word["score"] for word in picked if word["score"] > 0]
        confidence = sum(scores) / len(scores) if scores else 0.0
        start = min((word["start"] for word in picked), default=rows[-1]["end"] if rows else 0.0)
        end = max(start + 0.05, max((word["end"] for word in picked), default=start + 0.05))
        rows.append({
            "text": line, "start": start, "end": end,
            "confidence": round(max(0.0, min(1.0, confidence)), 4),
            "needsReview": len(picked_indices) < len(line_text) or confidence < 0.75,
            "attempt": "ctc_global" if picked else "ctc_global_unmatched",
            "matchRatio": round(len(picked_indices) / max(1, len(line_text)), 4),
            "words": [{"text": word["text"], "start": word["start"], "end": word["end"], "score": word["score"]} for word in picked],
        })
        expected_offset = line_end_offset

    for index in range(1, len(rows)):
        previous, current = rows[index - 1], rows[index]
        boundary = max(float(previous["start"]) + 0.05, float(current["start"]))
        if boundary < max(word["end"] for word in previous["words"] or [{"end": boundary}]):
            previous["needsReview"] = current["needsReview"] = True
        previous["end"] = boundary
        current["start"] = boundary
        current["end"] = max(current["start"] + 0.05, current["end"])
    return rows


def forced_align_lyrics(whisperx, audio, lines: list[str], align_model, metadata, device: str) -> list[dict] | None:
    """把已知歌词作为一整段交给强制对齐模型，再按字符数切回每句。

    不再依赖 ASR 文本质量；只要音频里确实按顺序唱了这些歌词，就能得到
    逐句时间。返回 None 时调用方回退到旧的 ASR 粗分段流程。
    """
    duration = len(audio) / 16000.0
    if duration <= 0:
        return None
    combined = " ".join(lines)
    segments = [{"text": combined, "start": 0.0, "end": duration}]
    aligned = whisperx.align(segments, align_model, metadata, audio, device, return_char_alignments=False)
    words = []
    for segment in aligned.get("segments", []):
        for word in segment.get("words", []):
            if "start" not in word or "end" not in word:
                continue
            normalized = alignment_text(str(word.get("word", "")))
            if not normalized:
                continue
            words.append({
                "text": str(word.get("word", "")).strip(),
                "normalized": normalized,
                "start": float(word["start"]),
                "end": float(word["end"]),
                "score": float(word.get("score", 0) or 0),
            })
    total_chars = sum(len(alignment_text(line)) for line in lines)
    # 必须比较“对齐上的字符数”，不能比较词数：英文一个词有多个字母，
    # 用词数判断会让英文强制对齐永远被误判为失败并回退 ASR。
    aligned_chars = sum(len(word["normalized"]) for word in words)
    if not words or aligned_chars < total_chars * 0.5:
        return None
    # 主路径：整段歌词与 CTC 字序列做全局顺序匹配。
    # 缺字就地删除，不会把字数差额全部堆到最后一句；匹配失败才退回按字数切。
    global_rows = global_ctc_lyric_alignment(words, lines)
    if global_rows is not None:
        return global_rows
    output = []
    index = 0
    for line in lines:
        needed = len(alignment_text(line))
        picked = []
        while index < len(words) and needed > 0:
            picked.append(words[index])
            needed -= len(words[index]["normalized"])
            index += 1
        if not picked:
            return global_ctc_lyric_alignment(words, lines)
        start = min(word["start"] for word in picked)
        end = max(word["end"] for word in picked)
        if end <= start:
            return global_ctc_lyric_alignment(words, lines)
        scores = [word["score"] for word in picked if word["score"] > 0]
        score = sum(scores) / len(scores) if scores else 0.0
        output.append({
            "text": line,
            "start": start,
            "end": end,
            "confidence": round(max(0.0, min(1.0, score)), 4),
            "needsReview": score < 0.75,
            "words": [{"text": word["text"], "start": word["start"], "end": word["end"], "score": word["score"]} for word in picked],
        })
    if index < len(words) * 0.8:
        return global_ctc_lyric_alignment(words, lines)
    starts = [item["start"] for item in output]
    if any(starts[position] > starts[position + 1] + 0.2 for position in range(len(starts) - 1)):
        return global_ctc_lyric_alignment(words, lines)
    return output


def local_align_model_name(language: str) -> str | None:
    """优先使用项目本地对轨模型，避免首次运行时从 HuggingFace 慢速下载。"""
    if language != "zh":
        return None
    candidate = ROOT / "models" / "wav2vec2-large-xlsr-53-chinese-zh-cn"
    weight = candidate / "pytorch_model.bin"
    if (candidate / "config.json").is_file() and weight.is_file() and weight.stat().st_size > 1_000_000_000:
        return str(candidate)
    return None


def offset_alignment(lines: list[dict], offset: float) -> list[dict]:
    """把切片内的相对时间整体平移回整条音频的时间轴。"""
    if not offset:
        return lines
    for item in lines:
        item["start"] = float(item.get("start", 0)) + offset
        item["end"] = float(item.get("end", 0)) + offset
        for word in item.get("words", []) or []:
            if "start" in word:
                word["start"] = float(word["start"]) + offset
            if "end" in word:
                word["end"] = float(word["end"]) + offset
    return lines


ENGLISH_TOKEN_PATTERN = re.compile(r"[a-z0-9]+(?:['’][a-z]+)?")


def english_text_tokens(text: str) -> list[str]:
    return ENGLISH_TOKEN_PATTERN.findall(str(text or "").lower())


def match_english_lyrics_to_asr(lines: list[str], asr_words: list[dict]) -> dict | None:
    """把 ASR 英文词序列与已知歌词做全序匹配，允许插入词、漏词和少量错词。

    与“整段 forced”不同，这里先利用 ASR 找到每句实际唱在哪里，句级时间
    直接取匹配单词的并集；Yeah 等歌词外插入词会被跳过。
    """
    lyric_tokens = []
    spans = []
    for line in lines:
        tokens = english_text_tokens(line)
        spans.append((len(lyric_tokens), len(lyric_tokens) + len(tokens)))
        lyric_tokens.extend(tokens)
    asr_tokens = [english_text_tokens(word.get("text", "")) for word in asr_words]
    asr_tokens = [tokens[0] if tokens else "" for tokens in asr_tokens]
    n, m = len(lyric_tokens), len(asr_tokens)
    if not n or not m or n * m > 2_000_000:
        return None

    # Needleman–Wunsch 全序对齐：插入 ASR 词的代价较低，漏掉歌词的代价较高。
    dp = [[float("-inf")] * (m + 1) for _ in range(n + 1)]
    back = [[None] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            current = dp[i][j]
            if current == float("-inf"):
                continue
            if i < n and current - 0.65 > dp[i + 1][j]:
                dp[i + 1][j] = current - 0.65
                back[i + 1][j] = ("up", False)
            if j < m and current - 0.12 > dp[i][j + 1]:
                dp[i][j + 1] = current - 0.12
                back[i][j + 1] = ("left", False)
            if i < n and j < m:
                first, second = lyric_tokens[i], asr_tokens[j]
                exact = bool(first and first == second)
                similar = False
                if first and second and not exact and min(len(first), len(second)) >= 4:
                    similar = SequenceMatcher(None, first, second).ratio() >= 0.78
                delta = 1.0 if exact else 0.55 if similar else -0.75
                if current + delta > dp[i + 1][j + 1]:
                    dp[i + 1][j + 1] = current + delta
                    back[i + 1][j + 1] = ("diag", exact or similar)

    matches = {}
    i, j = n, m
    while i or j:
        step = back[i][j]
        if step is None:
            return None
        direction, matched = step
        if direction == "diag":
            if matched:
                matches[i - 1] = j - 1
            i -= 1
            j -= 1
        elif direction == "up":
            i -= 1
        else:
            j -= 1
    match_ratio = len(matches) / n
    if match_ratio < 0.45:
        return None

    rows = []
    for line_index, ((token_start, token_end), text) in enumerate(zip(spans, lines)):
        picked = [(token_index, matches[token_index]) for token_index in range(token_start, token_end) if token_index in matches]
        if picked:
            words = [asr_words[asr_index] for _, asr_index in picked]
            ratio = len(picked) / max(1, token_end - token_start)
            scores = [float(word.get("score") or 0) for word in words]
            confidence = (sum(scores) / len(scores) if scores else 0.0) * ratio
            rows.append({
                "text": text,
                "start": min(float(word["start"]) for word in words),
                "end": max(float(word["end"]) for word in words),
                "confidence": round(max(0.0, min(1.0, confidence)), 4),
                "needsReview": confidence < 0.75 or ratio < 0.8,
                "words": [{"text": word["text"], "start": word["start"], "end": word["end"], "score": word.get("score", 0)} for word in words],
                "matched": True,
            })
        else:
            rows.append({"text": text, "start": None, "end": None, "confidence": 0.0, "needsReview": True, "words": [], "matched": False})

    # 个别完全没匹配上的句子，只在相邻已匹配句之间顺序补位，不影响其他句。
    duration = max((float(word["end"]) for word in asr_words), default=0.0)
    index = 0
    while index < len(rows):
        if rows[index]["matched"]:
            index += 1
            continue
        group_start = index
        while index < len(rows) and not rows[index]["matched"]:
            index += 1
        previous_end = next((rows[k]["end"] for k in range(group_start - 1, -1, -1) if rows[k]["matched"]), 0.0)
        following_start = next((rows[k]["start"] for k in range(index, len(rows)) if rows[k]["matched"]), duration)
        following_start = max(previous_end + 0.05, following_start)
        count = index - group_start
        for offset_index, row_index in enumerate(range(group_start, index)):
            row_start = previous_end + (following_start - previous_end) * offset_index / count
            row_end = following_start if offset_index == count - 1 else previous_end + (following_start - previous_end) * (offset_index + 1) / count
            rows[row_index]["start"] = row_start
            rows[row_index]["end"] = max(row_start + 0.05, row_end)
    for row in rows:
        row.pop("matched", None)
    return {"lines": enforce_lyric_order(rows), "matchRatio": round(match_ratio, 4)}


def english_asr_word_alignment(whisperx, audio, lines: list[str], model_name: str, device: str) -> dict | None:
    model_key = f"transcribe:{model_name}:{device}"
    if model_key not in ALIGNMENT_MODELS:
        ALIGNMENT_MODELS[model_key] = whisperx.load_model(model_name, device=device, compute_type="int8" if device == "cpu" else "float16")
    pipeline = ALIGNMENT_MODELS[model_key]
    # 直接调用 faster-whisper，绕过对歌曲演唱过于保守的 VAD 分段。
    segments, _ = pipeline.model.transcribe(audio, language="en", beam_size=5, word_timestamps=True)
    words = []
    for segment in segments:
        for word in segment.words or []:
            if word.start is None or word.end is None or not english_text_tokens(word.word):
                continue
            words.append({"text": word.word.strip(), "start": float(word.start), "end": float(word.end), "score": float(word.probability or 0)})
    return match_english_lyrics_to_asr(lines, words)


def lyric_text_metrics(row: dict) -> tuple[float, float, float]:
    """返回 (precision, recall, f1)：串字率与缺字率独立于声学 conf。"""
    expected = alignment_text(str(row.get("text") or ""))
    actual = "".join(alignment_text(str(word.get("text") or "")) for word in (row.get("words") or []))
    if not expected:
        return (1.0 if not actual else 0.0), 1.0, 0.0
    if not actual:
        return 0.0, 0.0, 0.0
    matcher = SequenceMatcher(None, expected, actual, autojunk=False)
    matched = sum(block.size for block in matcher.get_matching_blocks())
    precision = matched / len(actual)
    recall = matched / len(expected)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


LYRIC_EARLY_MISSING_WEIGHT = 0.6
TAIL_HOLD_MIN_SECONDS = 0.6
TAIL_HOLD_RATIO = 2.5
FIRST_START_UNRELIABLE_SECONDS = 0.6


def lyric_missing_analysis(row: dict) -> dict:
    """检测对齐结果相对歌词的缺字，并按字符位置加权。

    位置权重 = (句长 - 下标) / 句长：句首为 1.0，句尾约为 1/句长。
    缺字越靠前，权重越大；句首附近的缺字会让首字/句首边界不可信。
    """
    expected = alignment_text(str(row.get("text") or ""))
    actual = "".join(alignment_text(str(word.get("text") or "")) for word in (row.get("words") or []))
    empty = {
        "missingText": "", "missingChars": [], "missingRuns": [], "missingCount": 0,
        "missingWeight": 0.0, "missingWeightRatio": 0.0,
        "firstMissingIndex": None, "firstMissingWeight": 0.0,
        "headMissing": False, "headMissingCount": 0, "earlyMissing": False, "firstWordSuspicious": False,
        "firstWordTrust": 1.0,
        "extraText": "", "extraCount": 0,
    }
    if not expected:
        return empty
    matcher = SequenceMatcher(None, expected, actual, autojunk=False)
    missing_indices = []
    extra_chars = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("delete", "replace"):
            missing_indices.extend(range(i1, i2))
        if tag in ("insert", "replace"):
            extra_chars.append(actual[j1:j2])
    if not missing_indices:
        return {**empty, "extraText": "".join(extra_chars), "extraCount": sum(len(text) for text in extra_chars)}

    length = len(expected)
    weights = {index: (length - index) / length for index in missing_indices}
    total_weight = sum((length - index) / length for index in range(length))
    missing_weight = sum(weights.values())
    # 句首 25%（至少 2 字）内缺字，首字/句首边界直接判为可疑。
    head_chars = max(2, (length + 3) // 4)
    missing_chars = [
        {"char": expected[index], "index": index, "weight": round(weights[index], 6)}
        for index in missing_indices
    ]
    runs = []
    for index in missing_indices:
        if runs and index == runs[-1]["endIndex"] + 1:
            runs[-1]["endIndex"] = index
            runs[-1]["text"] += expected[index]
            runs[-1]["weight"] += weights[index]
        else:
            runs.append({"text": expected[index], "startIndex": index, "endIndex": index, "weight": weights[index]})
    for run in runs:
        run["length"] = run["endIndex"] - run["startIndex"] + 1
        run["weight"] = round(run["weight"], 6)
    first_index = missing_indices[0]
    first_weight = weights[first_index]
    # 句首区缺字：包含从句首区开始的整段连续缺字（如预 force 前缀「花踌躇」里的 踌躇）。
    head_missing_indices = []
    for index in missing_indices:
        if index < head_chars or (head_missing_indices and index == head_missing_indices[-1] + 1):
            head_missing_indices.append(index)
        elif head_missing_indices:
            break
    head_missing = bool(head_missing_indices)
    return {
        "missingText": "".join(expected[index] for index in missing_indices),
        "missingChars": missing_chars,
        "missingRuns": runs,
        "missingCount": len(missing_indices),
        "missingWeight": round(missing_weight, 6),
        "missingWeightRatio": round(missing_weight / total_weight, 6) if total_weight else 0.0,
        "firstMissingIndex": first_index,
        "firstMissingWeight": round(first_weight, 6),
        "headMissing": head_missing,
        "headMissingCount": len(head_missing_indices),
        "earlyMissing": first_weight >= LYRIC_EARLY_MISSING_WEIGHT,
        "firstWordSuspicious": head_missing,
        "firstWordTrust": round(1 - first_weight, 6) if head_missing else 1.0,
        "extraText": "".join(extra_chars),
        "extraCount": sum(len(text) for text in extra_chars),
    }


def lyric_word_median_duration(row: dict) -> float:
    """本句高置信 word 的时长中位数，用来判断边界处是否被拖长音占据。"""
    durations = sorted(
        float(word.get("end", 0)) - float(word.get("start", 0))
        for word in (row.get("words") or [])
        if float(word.get("score") or 0) >= BOUNDARY_HIGH_CONFIDENCE
        and float(word.get("end", 0)) > float(word.get("start", 0))
    )
    if not durations:
        return 0.0
    middle = len(durations) // 2
    return durations[middle] if len(durations) % 2 else (durations[middle - 1] + durations[middle]) / 2


def lyric_tail_hold_analysis(previous_row: dict, boundary_words: list[dict]) -> dict:
    """检测边界处是否被上句拖长音/长尾占据。

    boundary_words: 预 force 结果中，本句尾部（从最后一个高置信字起）和下句首字的 word。
    如果其中某个 word 的时长明显超过本句正常字长，说明切点附近是拖长音，
    下句首字的 start 很可能被这段长音带偏。
    """
    median = lyric_word_median_duration(previous_row)
    candidates = [word for word in boundary_words if float(word.get("end", 0)) > float(word.get("start", 0))]
    if not candidates:
        return {"holdWord": "", "holdDuration": 0.0, "holdRatio": 0.0, "prevTailHold": False, "medianDuration": round(median, 6)}
    hold = max(candidates, key=lambda word: float(word.get("end", 0)) - float(word.get("start", 0)))
    duration = float(hold.get("end", 0)) - float(hold.get("start", 0))
    ratio = duration / median if median > 0 else 0.0
    return {
        "holdWord": str(hold.get("text") or ""),
        "holdDuration": round(duration, 6),
        "holdRatio": round(ratio, 3),
        "prevTailHold": bool(duration >= TAIL_HOLD_MIN_SECONDS and ratio >= TAIL_HOLD_RATIO),
        "medianDuration": round(median, 6),
    }


def normalized_anchors(values) -> list[dict]:
    """把前端传来的 onsets 统一成 [{time, strength}]，按时间排序。"""
    anchors = []
    for item in values or []:
        if isinstance(item, dict):
            time = item.get("time")
            strength = item.get("strength", 0)
        else:
            time = item
            strength = 0
        try:
            time = float(time)
            strength = float(strength or 0)
        except (TypeError, ValueError):
            continue
        if time >= 0:
            anchors.append({"time": time, "strength": strength})
    anchors.sort(key=lambda item: item["time"])
    return anchors


def nearest_anchor(target: float, anchors: list[dict], tolerance: float) -> dict | None:
    best = None
    for anchor in anchors:
        distance = abs(anchor["time"] - target)
        if distance <= tolerance and (best is None or distance < best["distance"]):
            best = {"time": anchor["time"], "strength": anchor["strength"], "distance": distance}
    return best


def frame_snap(time: float) -> float:
    return round(max(0.0, float(time)) * 30) / 30


def lyric_long_first_word_correction(
    first_word: dict,
    anchors: list[dict],
    line_median: float,
    force: bool = False,
) -> dict | None:
    """上句拖长音把下句首字 start 拉早时，用首字 end 反推真实起点。

    触发：首字时长 >= max(0.75s, 2.3 × 本句字长中位数)。
    首字 end（下一字起点）通常比 start 稳定；按正常首字约 1.6 倍中位字长，
    从 end 反推目标起点，再吸附到最近的 onset。
    """
    start = float(first_word.get("start", 0) or 0)
    end = float(first_word.get("end", 0) or 0)
    duration = end - start
    if duration <= 0:
        return None
    if not force and duration < max(0.75, 2.3 * (line_median or 0)):
        return None
    normal_first_duration = 1.6 * (line_median or 0.3)
    target = end - normal_first_duration
    # 允许修正后的句首早于首字当前 start（上句拖长音时首字本身就被推晚了）。
    target = max(0.0, min(end - 0.05, target))
    snapped = nearest_anchor(target, anchors, 0.12)
    corrected = snapped["time"] if snapped else target
    corrected = frame_snap(corrected)
    corrected = max(0.0, min(end - 0.05, corrected))
    return {
        "start": round(corrected, 6),
        "target": round(target, 6),
        "duration": round(duration, 6),
        "source": "onset" if snapped else "duration",
        "onset": round(snapped["time"], 6) if snapped else None,
        "snapDistance": round(snapped["distance"], 6) if snapped else None,
    }


def language_from_lyrics(lines: list[str]) -> str:
    """按用户输入的歌词文本判定语言，不再依赖音频自动检测。"""
    text = "".join(lines)
    # 含中日韩表意文字即按对齐中文模型处理，否则按拉丁/英文处理。
    if re.search(r"[㐀-䶿一-鿿぀-ヿ]", text):
        return "zh"
    return "en"


def align_lyrics_with_whisperx(audio_path: Path, lyrics: str, language: str = "zh", start_time: float = 0.0, end_time: float | None = None) -> dict:
    # 如果当前歌曲旁边有人声 stem（Demucs 等），优先用它对齐。
    audio_path = alignment_audio_path(audio_path)
    issue = alignment_environment_issue()
    if issue:
        raise WorkspaceError(503, issue, "AlignmentUnavailable")
    configure_model_download_endpoint()
    install_faster_whisper_compat()
    import whisperx

    lines = [re.sub(r"(?:\[\d+:[0-5]?\d(?:\.\d+)?\])", "", raw).strip() for raw in lyrics.splitlines()]
    lines = [line for line in lines if line]
    if not lines:
        raise WorkspaceError(400, "请提供原始歌词文本", "AlignmentError")
    if len(lines) > 1000:
        raise WorkspaceError(413, "单次最多处理 1000 行歌词", "AlignmentError")

    device = os.environ.get("BC_ALIGN_DEVICE", "cpu")
    model_name = os.environ.get("BC_WHISPER_MODEL", "small")
    # 语言写死为按歌词文本判定，避免短窗口音频把中文误判成其他语言。
    requested_language = language_from_lyrics(lines)
    detected_language = requested_language
    transcription = None

    def load_align(language_code: str):
        model_name_align = os.environ.get("BC_ALIGN_MODEL") or local_align_model_name(language_code)
        key = f"align:{language_code}:{device}:{model_name_align or 'default'}"
        if key not in ALIGNMENT_MODELS:
            ALIGNMENT_MODELS[key] = whisperx.load_align_model(
                language_code=language_code, device=device, model_name=model_name_align
            )
        return ALIGNMENT_MODELS[key], model_name_align

    def transcribe_audio(model_language):
        nonlocal transcription, detected_language
        model_key = f"transcribe:{model_name}:{device}"
        if model_key not in ALIGNMENT_MODELS:
            ALIGNMENT_MODELS[model_key] = whisperx.load_model(model_name, device=device, compute_type="int8" if device == "cpu" else "float16")
        transcription = ALIGNMENT_MODELS[model_key].transcribe(audio, batch_size=1, language=model_language)
        detected_language = transcription.get("language") or model_language or "zh"

    with ALIGNMENT_LOCK:
        audio = whisperx.load_audio(str(audio_path))
        total_duration = len(audio) / 16000.0
        slice_start = max(0.0, min(total_duration, float(start_time or 0.0)))
        slice_end = total_duration if end_time is None else max(slice_start, min(total_duration, float(end_time)))
        offset = slice_start
        if slice_start > 0 or slice_end < total_duration:
            audio = audio[int(slice_start * 16000):int(slice_end * 16000)]
        if detected_language is None:
            transcribe_audio(None)
        align_language = detected_language or "zh"
        if align_language == "en":
            try:
                english = english_asr_word_alignment(whisperx, audio, lines, model_name, device)
            except Exception as error:
                print(f"[对轨] 英文 ASR 词级对齐失败，回退 forced：{error}")
                english = None
            if english is not None:
                return {
                    "engine": "whisper-asr-words", "model": model_name, "language": "en",
                    "matchRatio": english["matchRatio"], "lines": offset_alignment(english["lines"], offset),
                }
        (align_model, metadata), align_model_name = load_align(align_language)
        try:
            forced = forced_align_lyrics(whisperx, audio, lines, align_model, metadata, device)
        except Exception as error:
            print(f"[对轨] 整段强制对齐失败，回退到 ASR 分段：{error}")
            forced = None
        if forced is not None:
            return {"engine": "whisperx-forced", "model": align_model_name or "wav2vec2", "language": align_language, "lines": offset_alignment(forced, offset)}
        if transcription is None:
            transcribe_audio(requested_language)
        if detected_language != align_language:
            align_language = detected_language
            (align_model, metadata), align_model_name = load_align(align_language)
        rough, similarities = rough_lyric_segments(lines, transcription.get("segments", []))
        aligned = whisperx.align(rough, align_model, metadata, audio, device, return_char_alignments=False)

    aligned_segments = aligned.get("segments", [])
    output = []
    for index, line in enumerate(lines):
        segment = aligned_segments[index] if index < len(aligned_segments) else rough[index]
        words = []
        for word in segment.get("words", []):
            if "start" not in word or "end" not in word:
                continue
            words.append({"text": word.get("word", ""), "start": float(word["start"]), "end": float(word["end"]), "score": float(word.get("score", 0))})
        word_scores = [word["score"] for word in words if word["score"] > 0]
        alignment_score = sum(word_scores) / len(word_scores) if word_scores else similarities[index]
        confidence = max(0, min(1, similarities[index] * 0.35 + alignment_score * 0.65))
        start = float(segment.get("start", rough[index]["start"]))
        end = max(start + 0.05, float(segment.get("end", rough[index]["end"])))
        output.append({"text": line, "start": start, "end": end, "confidence": round(confidence, 4), "needsReview": confidence < 0.75, "words": words})
    return {"engine": "whisperx", "model": model_name, "language": detected_language, "lines": offset_alignment(output, offset)}


HYBRID_ORDER_TOLERANCE = 0.2
HYBRID_OVERLAP_TOLERANCE = 0.35
CTC_SHORT_MAX_SECONDS = 0.35
CTC_TAIL_GAP_RETRY_SECONDS = 2.0
# 边界裁决中，字级 score ≥ 0.8 才视为高 conf；其余按低 conf 处理。
BOUNDARY_HIGH_CONFIDENCE = 0.8


def ctc_global_sequence_issues(rows: list[dict], section_start: float | None = None, section_end: float | None = None) -> list[str]:
    """只由两项质量条件触发逐句重跑：文本时长比例、尾句与 Section 末尾间隙。"""
    if not rows or not all(str(row.get("attempt") or "").startswith("ctc_global") for row in rows):
        return []
    issues = []
    for index, row in enumerate(rows):
        text = str(row.get("text") or "")
        text_length = len(alignment_text(text))
        start = float(row.get("start", 0) or 0)
        end = float(row.get("end", start) or start)
        # 与工程最终显示一致：首句起点锁定段首，尾句终点锁定段尾。
        if index == 0 and section_start is not None:
            start = float(section_start)
        if index == len(rows) - 1 and section_end is not None:
            end = float(section_end)
        duration = max(0.0, end - start)
        minimum = collapsed_line_minimum_duration(text)
        if text_length >= 2 and duration + 0.02 < minimum:
            issues.append(f"第 {index + 1} 句 {text_length} 字仅分配 {duration:.2f}s，时长与字数明显不符")
        maximum = max(10.0, text_length * 1.2)
        if text_length and duration > maximum:
            issues.append(f"第 {index + 1} 句 {text_length} 字却分配 {duration:.2f}s，存在异常长歌词窗口")
    if section_end is not None:
        # 尾部触发必须读取原始 CTC 尾句；最终显示端点约束后，该间隙恒为 0。
        tail_end = float(rows[-1].get("end", 0) or 0)
        tail_gap = float(section_end) - tail_end
        if tail_gap >= CTC_TAIL_GAP_RETRY_SECONDS:
            issues.append(f"尾句结束距 Section 末尾还有 {tail_gap:.2f}s，达到 2s 重跑阈值")
    return issues


def ctc_window_is_reliable(row: dict) -> bool:
    """文本覆盖不足不等于时间窗口错误；逐句重跑时只丢弃真正异常的时间窗口。"""
    if not row:
        return False
    text = str(row.get("text") or "")
    text_length = len(alignment_text(text))
    start = float(row.get("start", 0) or 0)
    end = float(row.get("end", start) or start)
    duration = max(0.0, end - start)
    if duration <= 0 or float(row.get("confidence") or 0.0) < 0.75:
        return False
    minimum = collapsed_line_minimum_duration(text)
    if text_length >= 2 and duration + 0.02 < minimum:
        return False
    if text_length >= 3 and duration < CTC_SHORT_MAX_SECONDS:
        return False
    if text_length and duration > max(10.0, text_length * 1.2):
        return False
    words = row.get("words") or []
    word_starts = [float(word["start"]) for word in words if word.get("start") is not None]
    word_ends = [float(word["end"]) for word in words if word.get("end") is not None]
    if word_starts and word_ends:
        word_span = max(0.0, max(word_ends) - min(word_starts))
        if duration - word_span > 3.0 and duration > max(6.0, word_span * 4.0):
            return False
        if word_span - duration > 0.75 and duration < word_span * 0.6:
            return False
    return True


def single_alignment_result_valid(rows: list[dict]) -> bool:
    if len(rows) != 1 or not (rows[0].get("words") or []):
        return False
    try:
        return float(rows[0]["end"]) > float(rows[0]["start"])
    except (KeyError, TypeError, ValueError):
        return False


def hybrid_structure_issues(rows: list[dict]) -> list[str]:
    """硬结构错误：歌词时间顺序回退、相邻句明显重叠。

    短句、低置信句只影响评分，不在此拦截，避免个别坏句拖垮整段。
    """
    issues = []
    previous_start = None
    previous_end = None
    for index, row in enumerate(rows):
        start = float(row.get("start", 0) or 0)
        end = float(row.get("end", 0) or 0)
        if previous_start is not None and start < previous_start - HYBRID_ORDER_TOLERANCE:
            issues.append(f"第 {index + 1} 句时间回退（{start:.2f} < {previous_start:.2f}）")
        if previous_end is not None and start < previous_end - HYBRID_OVERLAP_TOLERANCE:
            issues.append(f"第 {index + 1} 句与上一句重叠 {previous_end - start:.2f}s")
        previous_start = start
        previous_end = end
    return issues


def enforce_lyric_order(rows: list[dict]) -> list[dict]:
    """按用户给出的歌词顺序约束时间：start 不回退，相邻句只允许首尾相接。"""
    for index in range(len(rows) - 1):
        current, following = rows[index], rows[index + 1]
        if following["start"] < current["start"]:
            following["start"] = current["start"]
            following["end"] = max(following["start"] + 0.05, following["end"])
        if current["end"] > following["start"]:
            current["end"] = max(current["start"] + 0.05, following["start"])
    return rows


def boundary_word_positions(row: dict) -> tuple[str, dict]:
    """把词级字映射回歌词文本位置，处理模型漏字，不能直接用 words 下标。"""
    expected = alignment_text(str(row.get("text") or ""))
    positions = {}
    cursor = 0
    for word in row.get("words") or []:
        normalized = alignment_text(str(word.get("text") or ""))
        if not normalized:
            continue
        index = expected.find(normalized, cursor)
        if index >= 0:
            positions[id(word)] = (index, index + len(normalized) - 1)
            cursor = index + len(normalized)
    return expected, positions


def weighted_boundary_center(previous: dict, current: dict, inner_start: float, inner_end: float) -> tuple[float, int, int]:
    """按 A 尾缺字数与 B 首缺字数确定先验切点。"""
    previous_text, previous_positions = boundary_word_positions(previous)
    current_text, current_positions = boundary_word_positions(current)
    previous_reliable = [word for word in (previous.get("words") or []) if float(word.get("score") or 0) >= BOUNDARY_HIGH_CONFIDENCE]
    current_reliable = [word for word in (current.get("words") or []) if float(word.get("score") or 0) >= BOUNDARY_HIGH_CONFIDENCE]
    missing_previous = 0
    missing_current = 0
    if previous_reliable and previous_text:
        position = previous_positions.get(id(previous_reliable[-1]))
        if position:
            missing_previous = max(0, len(previous_text) - 1 - position[1])
    if current_reliable and current_text:
        position = current_positions.get(id(current_reliable[0]))
        if position:
            missing_current = max(0, position[0])
    total_missing = missing_previous + missing_current
    if total_missing > 0 and inner_end > inner_start:
        center = inner_start + (inner_end - inner_start) * missing_previous / total_missing
    else:
        center = (inner_start + inner_end) / 2
    return center, missing_previous, missing_current


def find_tail_swallow(previous: dict, current: dict):
    """前一句尾部吞入下一句文本时，返回前一句中首个下一句字的 start。

    允许下一句开头有漏字，例如「眼清笑」可匹配「眼清澈笑容无邪」的开头；
    至少匹配两个字，且第一个字必须是下一句首字，避免常见字误切。
    """
    previous_text = alignment_text(str(previous.get("text") or ""))
    current_text = alignment_text(str(current.get("text") or ""))
    if not previous_text or not current_text or previous_text == current_text:
        return None
    if not re.search(r"[㐀-鿿]", previous_text + current_text):
        return None
    entries = []
    for word in previous.get("words") or []:
        for char in alignment_text(str(word.get("text") or "")):
            entries.append((char, word))
    prefix = current_text[:6]
    if not entries or not prefix:
        return None
    # 单字吞并：A 末尾的高置信字其实是 B 的首字，且不属于 A 文本结尾。
    # B 首字本身低 conf 时才采用，避免把正常的重复字/高置信起句误切。
    last_char, last_word = entries[-1]
    if (
        last_char == prefix[0]
        and previous_text[-1:] != last_char
        and float(last_word.get("score") or 0) >= BOUNDARY_HIGH_CONFIDENCE
        and float(last_word.get("end", 0)) - float(last_word.get("start", 0)) >= 0.04
    ):
        return {"cut": float(last_word["start"]), "text": last_char, "count": 1}
    if len(entries) < 2 or len(prefix) < 2:
        return None
    for start in range(max(0, len(entries) - 6), len(entries) - 1):
        candidate = entries[start:]
        if len(candidate) < 2 or candidate[0][0] != prefix[0]:
            continue
        cursor = 0
        for char, _ in candidate:
            index = prefix.find(char, cursor)
            if index < 0:
                break
            cursor = index + 1
        else:
            return {
                "cut": float(candidate[0][1]["start"]),
                "text": "".join(char for char, _ in candidate),
                "count": len(candidate),
            }
    return None


def resolve_lyric_boundary(previous: dict, current: dict, warnings: list[str], total_end: float):
    """按顺序裁决一对相邻句的切点，并立即写回 previous.end / current.start。"""
    previous_words = previous.get("words") or []
    current_words = current.get("words") or []
    swallow = find_tail_swallow(previous, current) if previous_words and current_words else None
    if not previous_words or not current_words:
        cut = previous["end"]
    elif swallow:
        cut = swallow["cut"]
        previous["needsReview"] = True
        current["needsReview"] = True
        warnings.append(
            f"「{previous['text']}」尾部吞入「{current['text']}」的「{swallow['text']}」，"
            f"切到吞入首字 start={cut:.3f}"
        )
    else:
        tail = previous_words[-1]
        head = current_words[0]
        tail_score = float(tail.get("score") or 0)
        head_score = float(head.get("score") or 0)
        previous_text, previous_positions = boundary_word_positions(previous)
        current_text, current_positions = boundary_word_positions(current)
        tail_position = previous_positions.get(id(tail))
        head_position = current_positions.get(id(head))
        tail_is_text_end = bool(tail_position and tail_position[1] == len(previous_text) - 1)
        head_is_text_start = bool(head_position and head_position[0] == 0)
        reliable_previous = [word for word in previous_words if float(word.get("score") or 0) >= BOUNDARY_HIGH_CONFIDENCE]
        reliable_current = [word for word in current_words if float(word.get("score") or 0) >= BOUNDARY_HIGH_CONFIDENCE]
        inner_start = float(reliable_previous[-1]["end"]) if reliable_previous else previous["start"]
        inner_end = float(reliable_current[0]["start"]) if reliable_current else current["end"]
        center, missing_previous, missing_current = weighted_boundary_center(previous, current, inner_start, inner_end)
        if missing_current > 0 and reliable_current and inner_end > inner_start:
            median_duration = None
            durations = sorted(
                float(word["end"]) - float(word["start"])
                for word in reliable_current
                if float(word["end"]) > float(word["start"])
            )
            if durations:
                middle = len(durations) // 2
                median_duration = durations[middle] if len(durations) % 2 else (durations[middle - 1] + durations[middle]) / 2
                cut = float(reliable_current[0]["start"]) - missing_current * median_duration
                cut = max(inner_start, min(inner_end, cut))
            else:
                cut = center
            previous["needsReview"] = True
            current["needsReview"] = True
            if median_duration is not None:
                warnings.append(
                    f"「{previous['text']}」/「{current['text']}」首缺{missing_current}字，"
                    f"按句内中位字长 {median_duration:.3f}s 估算，切点 {cut:.3f}"
                )
        elif head_score >= BOUNDARY_HIGH_CONFIDENCE and head_is_text_start and current.get("attempt") != "exact":
            cut = float(head["start"])
        elif tail_score >= BOUNDARY_HIGH_CONFIDENCE and head_score >= BOUNDARY_HIGH_CONFIDENCE and tail_is_text_end and head_is_text_start:
            cut = previous["end"]
        elif head_score >= BOUNDARY_HIGH_CONFIDENCE and head_is_text_start:
            cut = float(head["start"])
        elif tail_score >= BOUNDARY_HIGH_CONFIDENCE and tail_is_text_end:
            cut = float(tail["end"])
        else:
            cut = center if inner_end > inner_start else (previous["start"] + current["end"]) / 2
            previous["needsReview"] = True
            current["needsReview"] = True
            warnings.append(
                f"「{previous['text']}」/「{current['text']}」边界缺字或低conf，"
                f"尾缺{missing_previous}字/首缺{missing_current}字，"
                f"内侧锚点 {inner_start:.3f}–{inner_end:.3f}，加权切点 {cut:.3f}"
            )
    cut = max(previous["start"] + 0.05, min(total_end, cut))
    previous["end"] = round(cut, 4)
    current["start"] = previous["end"]
    current["end"] = max(current["start"] + 0.05, current["end"])
    return previous["end"]


COLLAPSED_LOCAL_START_PADDING = 1.0
COLLAPSED_LOCAL_END_PADDING = 1.5
COLLAPSED_LOCAL_MIN_WINDOWS = {1: 4.0, 2: 7.0, 3: 10.0}


def collapsed_line_minimum_duration(text: str) -> float:
    """拒绝把一整句压进明显不可能完成的时长，同时给极快演唱留余量。"""
    return min(0.8, max(0.2, len(alignment_text(text)) * 0.06))


def collapsed_local_window(section: dict, estimates: list[tuple[float, float]], first: int, size: int) -> tuple[float, float]:
    """两句窗口通常约 7–9 秒；只扩大当前组，绝不退回整个 Section。"""
    section_start, section_end = float(section["start"]), float(section["end"])
    start = max(section_start, estimates[first][0] - COLLAPSED_LOCAL_START_PADDING)
    end = min(section_end, estimates[first + size - 1][1] + COLLAPSED_LOCAL_END_PADDING)
    minimum = COLLAPSED_LOCAL_MIN_WINDOWS.get(size, 2.5 + size * 3.5)
    if end - start < minimum:
        end = min(section_end, start + minimum)
    if end - start < minimum:
        start = max(section_start, end - minimum)
    return start, max(start + 0.05, end)


def collapsed_local_rows_valid(rows: list[dict], expected_group: list[tuple[int, str]], window_start: float, window_end: float) -> bool:
    if len(rows) != len(expected_group):
        return False
    previous_start = previous_end = None
    for row, (_, text) in zip(rows, expected_group):
        words = row.get("words") or []
        try:
            start, end = float(row.get("start")), float(row.get("end"))
        except (TypeError, ValueError):
            return False
        if not words or end <= start:
            return False
        if start < window_start - 0.05 or end > window_end + 0.05:
            return False
        if end - start < collapsed_line_minimum_duration(text):
            return False
        _, recall, _ = lyric_text_metrics(row)
        if recall < 0.5:
            return False
        if previous_start is not None and (start <= previous_start + 0.02 or end <= previous_end):
            return False
        previous_start, previous_end = start, end
    return True


def align_collapsed_section_local(section: dict, group: list[tuple[int, str]], initial_rows: list[dict], safe_force, warnings: list[str]) -> list[dict]:
    """塌缩段用首尾锚点插值定位，两句独立对轨，失败时三句重试。

    每组窗口由本组估算位置决定，不继承上一组的错误 end，避免误差把段尾挤没。
    """
    section_start, section_end = float(section["start"]), float(section["end"])
    content_start = section_start
    if initial_rows:
        first_words = initial_rows[0].get("words") or []
        if first_words:
            first = first_words[0]
            expected = alignment_text(group[0][1])[:1]
            actual = alignment_text(str(first.get("text") or ""))[:1]
            if expected and actual == expected and float(first.get("score") or 0) >= BOUNDARY_HIGH_CONFIDENCE:
                content_start = float(first.get("start") or section_start)
    content_end = section_end
    if len(initial_rows) >= len(group):
        last = initial_rows[len(group) - 1]
        try:
            last_start, last_end = float(last.get("start")), float(last.get("end"))
        except (TypeError, ValueError):
            last_start, last_end = 0.0, 0.0
        if last.get("words") and last_end > last_start:
            content_end = last_end
    content_start = max(section_start, min(section_end, content_start))
    content_end = max(section_start, min(section_end, content_end))
    minimum_content = sum(collapsed_line_minimum_duration(text) for _, text in group)
    if content_end - content_start < minimum_content:
        content_start, content_end = section_start, section_end

    weights = [max(1, len(alignment_text(text))) for _, text in group]
    total_weight = sum(weights)
    estimates = []
    cursor = content_start
    for index, weight in enumerate(weights):
        end = content_end if index == len(weights) - 1 else cursor + (content_end - content_start) * weight / total_weight
        estimates.append((cursor, end))
        cursor = end

    rows = []
    position = 0
    while position < len(group):
        size = min(2, len(group) - position)
        accepted = False
        attempt_sizes = [size]
        if size == 2 and len(group) - position >= 3:
            attempt_sizes.append(3)
        for attempt_size in attempt_sizes:
            expected_group = group[position:position + attempt_size]
            window_start, window_end = collapsed_local_window(section, estimates, position, attempt_size)
            text = "\n".join(line for _, line in expected_group)
            result = safe_force(text, window_start, window_end)
            candidates = copy.deepcopy((result.get("lines") or [])[:attempt_size])
            valid = collapsed_local_rows_valid(candidates, expected_group, window_start, window_end)
            if not valid:
                continue
            for row in candidates:
                row["attempt"] = f"collapsed_{attempt_size}_line"
                row["needsReview"] = bool(row.get("needsReview"))
            rows.extend(candidates)
            position += attempt_size
            accepted = True
            break
        if accepted:
            continue

        # 当前组失败只回退当前两句；后续组仍按自己的插值窗口独立对轨。
        expected_group = group[position:position + size]
        for offset, (line_number, text) in enumerate(expected_group):
            start, end = estimates[position + offset]
            rows.append({
                "text": text, "start": start, "end": end, "confidence": 0.0,
                "needsReview": True, "attempt": "collapsed_estimated", "words": [],
            })
        warnings.append(
            f"「{section['title']}」第 {expected_group[0][0]}–{expected_group[-1][0]} 句局部对轨失败，"
            "已按首尾锚点估算并标记待核对"
        )
        position += size

    for index in range(1, len(rows)):
        resolve_lyric_boundary(rows[index - 1], rows[index], warnings, section_end)
    for row, (_, text) in zip(rows, group):
        if float(row["end"]) - float(row["start"]) < collapsed_line_minimum_duration(text):
            row["needsReview"] = True
    return rows


def align_lyrics_hybrid(
    audio_path: Path,
    lyrics: str,
    sections: list[dict],
    language: str = "zh",
    onsets=None,
) -> dict:
    """按歌词顺序逐句修复：固定上一句修好的 start，再修当前句 end。"""
    onset_anchors = normalized_anchors(onsets)
    lines = [re.sub(r"(?:\[\d+:[0-5]?\d(?:\.\d+)?\])", "", raw).strip() for raw in lyrics.splitlines()]
    lines = [line for line in lines if line]
    if not lines:
        raise WorkspaceError(400, "请提供原始歌词文本", "AlignmentError")
    if not isinstance(sections, list) or not sections:
        raise WorkspaceError(400, "缺少段落划分", "AlignmentError")

    normalized = []
    for index, section in enumerate(sections):
        if not isinstance(section, dict):
            continue
        try:
            start = float(section.get("start"))
            end = float(section.get("end"))
        except (TypeError, ValueError):
            continue
        if end <= start:
            continue
        line_start = int(section.get("lineStart") or 0)
        line_end = int(section.get("lineEnd") or 0)
        if not (0 < line_start <= line_end <= len(lines)):
            line_start = line_end = 0
        normalized.append({
            "index": index,
            "type": str(section.get("type") or "vocal"),
            "title": str(section.get("title") or "").strip(),
            "start": round(start, 4), "end": round(end, 4),
            "lineStart": line_start, "lineEnd": line_end,
        })
    normalized.sort(key=lambda item: item["start"])
    if not normalized:
        raise WorkspaceError(400, "段落划分无效", "AlignmentError")
    assigned = []
    for section in normalized:
        if section["lineStart"] > 0:
            assigned.extend(range(section["lineStart"], section["lineEnd"] + 1))
    if assigned != list(range(1, len(lines) + 1)):
        raise WorkspaceError(400, "段落歌词行号不完整或顺序不正确", "AlignmentError")

    # 每个 Section 独立处理，避免过大的初始窗口导致整段对轨塌缩。
    output = []
    warnings = []
    single_vocals_workspace = None
    single_vocals_paths = {}
    single_vocals_errors = {}

    def single_retry_audio(section: dict) -> Path:
        nonlocal single_vocals_workspace
        key = int(section["index"])
        if key in single_vocals_paths:
            return single_vocals_paths[key]
        if key in single_vocals_errors:
            raise single_vocals_errors[key]
        if single_vocals_workspace is None:
            single_vocals_workspace = tempfile.TemporaryDirectory(prefix="bc-section-leads-")
        section_workspace = Path(single_vocals_workspace.name) / f"section_{key}"
        try:
            path = extract_lead_vocals_for_single_retry(Path(audio_path), section, section_workspace)
            single_vocals_paths[key] = path
            return path
        except Exception as error:
            single_vocals_errors[key] = error
            shutil.rmtree(section_workspace, ignore_errors=True)
            raise

    def safe_force(text: str, start: float, end: float, source_audio=None) -> dict:
        try:
            return align_lyrics_with_whisperx(source_audio or audio_path, text, language, start, end)
        except Exception as error:
            warnings.append(f"「{text}」对轨失败：{error}")
            return {"lines": [{"text": text, "start": start, "end": end,
                               "confidence": 0.0, "needsReview": True,
                               "attempt": "force_failed", "words": []}]}

    for section in normalized:
        line_start, line_end = section["lineStart"], section["lineEnd"]
        if line_start <= 0 or line_end < line_start:
            continue
        group = list(enumerate(lines[line_start - 1:line_end], start=line_start))
        # 先取得每句的初始行窗口，后续 force 只在该句自己的窗口内进行。
        section_text = "\n".join(line for _, line in group)
        initial_result = safe_force(section_text, section["start"], section["end"])
        initial_rows = initial_result.get("lines") or []
        initial_windows = {}
        for index, initial_row in enumerate(initial_rows):
            if index < len(group):
                initial_windows[group[index][0]] = initial_row

        ctc_review_issues = ctc_global_sequence_issues(
            initial_rows, float(section["start"]), float(section["end"])
        )
        if (
            len(initial_rows) == len(group)
            and all(row.get("attempt") == "ctc_global" for row in initial_rows)
            and not hybrid_structure_issues(initial_rows)
            and not ctc_review_issues
        ):
            output.extend(initial_rows)
            continue
        single_audio = audio_path
        if ctc_review_issues:
            warnings.append(
                f"「{section['title']}」整段 CTC 未通过质量检查，改为逐句对轨："
                + "；".join(ctc_review_issues[:3])
            )
            try:
                single_audio = single_retry_audio(section)
                warnings.append(f"「{section['title']}」单句重跑使用本段 Karaoke 主唱 stem")
                print(f"[对轨] {section['title']} 单句重跑使用 Section 主唱：{single_audio}")
            except Exception as error:
                warnings.append(f"「{section['title']}」人声分离失败，单句重跑回退原音频：{error}")
            # 原声 CTC 只负责触发；重新用单句音轨建立候选窗口，异常时开放到 Section.end。
            retry_ctc_result = safe_force(
                section_text, section["start"], section["end"], single_audio
            )
            retry_ctc_rows = retry_ctc_result.get("lines") or []
            retry_ctc_order_reliable = (
                len(retry_ctc_rows) == len(group)
                and all(row.get("attempt") == "ctc_global" for row in retry_ctc_rows)
                and not hybrid_structure_issues(retry_ctc_rows)
            )
            reliable_windows = 0
            for index, (line_number, _) in enumerate(group):
                retry_row = retry_ctc_rows[index] if index < len(retry_ctc_rows) else None
                if retry_ctc_order_reliable and ctc_window_is_reliable(retry_row):
                    retry_end = float(retry_row.get("end") or section["end"])
                    retry_duration = max(0.0, retry_end - float(retry_row.get("start") or section["start"]))
                    initial_windows[line_number] = {
                        "start": float(retry_row.get("start") or section["start"]),
                        "end": min(float(section["end"]), retry_end + max(0.6, retry_duration * 0.5)),
                    }
                    reliable_windows += 1
                else:
                    initial_windows[line_number] = {
                        "start": section["start"], "end": float(section["end"]),
                    }
            warnings.append(
                f"「{section['title']}」主唱 CTC 候选窗口 {reliable_windows}/{len(group)} 句可用，"
                "其余单句搜索到 Section 末尾"
            )

        # 检测初始整段窗口是否塌缩：大量句子的 start 或 end 挤在一起。
        # 塌缩后改用局部组窗口；不能逐句看到 section.end，否则误差会累积到段尾。
        def section_windows_collapsed(rows: list) -> bool:
            valid = [row for row in rows if row.get("words")]
            if len(valid) < 3:
                return bool(rows) and len(valid) < len(rows)
            starts = sorted(float(row["start"]) for row in valid)
            ends = sorted(float(row["end"]) for row in valid)
            span = float(section["end"]) - float(section["start"])
            start_cluster = sum(1 for value in starts if abs(value - starts[0]) <= max(0.5, span * 0.05))
            end_cluster = sum(1 for value in ends if abs(value - ends[-1]) <= max(0.5, span * 0.05))
            return start_cluster >= max(3, len(valid) * 0.5) or end_cluster >= max(3, len(valid) * 0.5)

        collapsed = section_windows_collapsed(initial_rows)
        # 已判定不可信的 CTC 必须逐句重做，不能落入两句分组后继续沿用错误窗口。
        if collapsed and not ctc_review_issues:
            warnings.append(f"「{section['title']}」初始窗口塌缩，改为首尾锚点插值、两句一组局部 force")
            local_rows = align_collapsed_section_local(
                section, group, initial_rows, safe_force, warnings
            )
            output.extend(local_rows)
            continue

        next_start = float(section["start"])
        next_start_locked = False
        next_tail_hold = False
        for position, (line_number, line_text) in enumerate(group):
            # 上一句边界裁决得到的 start 优先：下一句自己的 force 首字偏晚时不再回退它，
            # 否则会把前后两句拆出空隙。
            start_is_locked = next_start_locked
            start_tail_hold = next_tail_hold
            next_start_locked = False
            next_tail_hold = False
            line_end = float(initial_windows.get(line_number, {}).get("end", section["end"]))
            if line_end <= next_start + 0.05:
                # 计算出的 end 无效时，回退到本 Section 末尾；极端情况下至少保留一帧。
                line_end = max(float(section["end"]), next_start + 0.05)
            # 每句都用当前最新 start 重新 force；上一轮结果只用于修上一句。
            result = safe_force(line_text, next_start, line_end, single_audio)
            rows = result.get("lines") or []
            if (
                ctc_review_issues
                and line_end < float(section["end"]) - 0.05
                and not single_alignment_result_valid(rows)
            ):
                warnings.append(f"「{line_text}」候选窗口内单句结果无效，改用 Section 末尾重试")
                result = safe_force(line_text, next_start, float(section["end"]), single_audio)
                rows = result.get("lines") or []
            if len(rows) != 1:
                warnings.append(f"「{line_text}」单句对轨没有返回有效结果，已跳过")
                next_start = rows[0]["end"] if rows else next_start + 0.05
                continue
            row = dict(rows[0])
            # 新 start 由上一句已修好的边界决定，不用 force 返回的 start 覆盖它。
            row["start"] = next_start
            # 首字就是歌词首字且 conf>0.9 时，如果它比窗口 start 晚超过 1 秒，
            # 说明窗口 start 虚早，本句 start 直接用这次 force 的首字 start。
            if row.get("words") and not start_is_locked:
                first_word = row["words"][0]
                expected_first = alignment_text(line_text)[:1]
                first_text = alignment_text(str(first_word.get("text", "")))[:1]
                gap = float(first_word["start"]) - next_start
                if first_text == expected_first and float(first_word.get("score") or 0) > 0.9 and gap > 1.0:
                    warnings.append(f"「{line_text}」首字高 conf 但晚 {gap:.3f}s，start 改用首字 start")
                    next_start = float(first_word["start"])
                    row["start"] = next_start
            row["attempt"] = "single"
            row_missing = lyric_missing_analysis(row)
            if row_missing["firstWordSuspicious"]:
                message = f"「{line_text}」句首缺字「{row_missing['missingText']}」，首字/边界可能不可信"
                if message not in warnings:
                    warnings.append(message)
                row["needsReview"] = True
            # 上句拖长音会把下句首字 start 拉早：锁定边界后，用本句首个高置信字做修正。
            if start_is_locked:
                first_confident_word = next(
                    (
                        word for word in (row.get("words") or [])
                        if float(word.get("score") or 0) >= BOUNDARY_HIGH_CONFIDENCE
                    ),
                    None,
                )
                if first_confident_word:
                    original_first_start = float(first_confident_word["start"])
                    original_first_end = float(first_confident_word["end"])
                    first_start_gap = original_first_start - next_start
                    line_median = lyric_word_median_duration(row)
                    correction = lyric_long_first_word_correction(
                        first_confident_word,
                        onset_anchors,
                        line_median,
                        force=start_tail_hold,
                    )
                    if correction:
                        corrected_start = correction["start"]
                    elif first_start_gap >= FIRST_START_UNRELIABLE_SECONDS:
                        corrected_start = original_first_start
                    else:
                        corrected_start = None
                    if corrected_start is not None and corrected_start > next_start + 0.05:
                            old_start = next_start
                            next_start = corrected_start
                            row["start"] = corrected_start
                            if corrected_start < original_first_end:
                                first_confident_word["start"] = corrected_start
                            row["needsReview"] = True
                            if output:
                                output[-1]["needsReview"] = True
                                output[-1]["end"] = corrected_start
                            message = (
                                f"「{line_text}」上句拖长音导致首字提前，"
                                f"切点从 {old_start:.3f} 修正到 {corrected_start:.3f}"
                            )
                            if message not in warnings:
                                warnings.append(message)
            next_text = group[position + 1][1] if position + 1 < len(group) else None
            if not next_text:
                output.append(row)
                continue

            next_stub = {"text": next_text, "words": []}
            swallow = find_tail_swallow(row, next_stub)
            if swallow:
                cut = float(swallow["cut"])
                row["needsReview"] = True
                next_start = cut
                next_start_locked = True
                row["end"] = cut
                output.append(row)
                continue

            tail_words = row.get("words") or []
            tail_score = float(tail_words[-1].get("score") or 0) if tail_words else 0.0
            if tail_words and tail_score >= BOUNDARY_HIGH_CONFIDENCE:
                # 字完整且尾字高 conf：不改变本句 end，继续下一句。
                next_start = float(row["end"])
                next_start_locked = True
                output.append(row)
                continue

            # 尾字低 conf：从本句最后一个高置信字（含）到句尾，再拼下一句歌词一起预 force；
            # 用预 force 结果中下一句首字的 start 作为本句 end。
            tail_texts = []
            last_high_confidence_word = None
            for word in reversed(tail_words):
                tail_texts.insert(0, str(word.get("text") or ""))
                if float(word.get("score") or 0) >= BOUNDARY_HIGH_CONFIDENCE:
                    last_high_confidence_word = word
                    break
            tail_text = "".join(tail_texts)
            prefix_text = tail_text + next_text
            next_window_start = float(last_high_confidence_word["start"]) if last_high_confidence_word else float(row["start"])
            next_end = float(initial_windows.get(group[position + 1][0], {}).get("end", section["end"]))
            if next_end <= next_window_start + 0.05:
                # 估算起点已经超过下一句初始行 end，回退到本 Section 末尾继续 force。
                next_end = max(float(section["end"]), next_window_start + 0.05)
            next_result = safe_force(prefix_text, next_window_start, next_end, single_audio)
            next_rows = next_result.get("lines") or []
            next_row = dict(next_rows[-1]) if next_rows else {"text": next_text, "start": row["end"], "end": next_end, "confidence": 0, "words": []}
            next_missing = lyric_missing_analysis(next_row)
            # 预 force 文本 = 本句尾部（含最后一个高置信字）+ 下一句。
            # 用字符位置定位下一句首字，避免把本句尾部字算进下一句。
            prefix_char_count = len(alignment_text(tail_text))
            _, next_positions = boundary_word_positions(next_row)
            following_words = [
                word for word in (next_row.get("words") or [])
                if (next_positions.get(id(word)) or (0, 0))[0] >= prefix_char_count
            ]
            if not following_words:
                following_words = (next_row.get("words") or [])[len(tail_texts):]
            following_start = float(following_words[0]["start"]) if following_words else float(next_row.get("start") or row["end"])
            # 边界处是否被上句拖长音占据：取本句尾部和下句首字里最长的一个 word。
            next_words = next_row.get("words") or []
            following_first = following_words[0] if following_words else None
            following_index = next(
                (index for index, word in enumerate(next_words) if word is following_first),
                len(next_words),
            )
            prefix_words = next_words[:following_index]
            boundary_words = prefix_words + ([following_first] if following_first else [])
            tail_hold = lyric_tail_hold_analysis(row, boundary_words)
            prev_tail_hold = tail_hold["prevTailHold"]
            cut = following_start
            row["end"] = cut
            next_start = cut
            next_tail_hold = prev_tail_hold
            next_start_locked = True
            row["needsReview"] = True
            if next_missing["firstWordSuspicious"] or prev_tail_hold:
                if next_missing["firstWordSuspicious"]:
                    message = f"「{next_text}」预 force 句首缺字「{next_missing['missingText']}」，切点 {cut:.3f} 不可信"
                    if message not in warnings:
                        warnings.append(message)
                if prev_tail_hold:
                    message = (
                        f"「{next_text}」上句拖长音（「{tail_hold['holdWord']}」"
                        f"{tail_hold['holdDuration']:.3f}s，约 {tail_hold['holdRatio']:.1f} 倍字长），切点可能偏早"
                    )
                    if message not in warnings:
                        warnings.append(message)
            output.append(row)

    if single_vocals_workspace is not None:
        single_vocals_workspace.cleanup()
    complete = len(output) == len(lines)
    if not complete:
        warnings.append(f"共 {len(lines)} 句歌词，实际返回 {len(output)} 句")
    return {
        "engine": "hybrid",
        "model": "Seed-2.1-lite + whisperx",
        "language": language,
        "lines": output,
        "warnings": warnings,
        "complete": complete,
    }


class WorkspaceError(Exception):
    def __init__(self, status: int, message: str, code: str = "DataError"):
        super().__init__(message)
        self.status = status
        self.code = code


def workspace_path(value: str) -> Path:
    """只允许访问软件 .env 与 projects 内的文件，拒绝越界路径和符号链接。"""
    if not isinstance(value, str) or not value or "\x00" in value:
        raise WorkspaceError(400, "缺少有效的文件路径")
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts:
        raise WorkspaceError(403, "路径超出工作目录")
    candidate = (ROOT / relative).resolve()
    env_file = (ROOT / ".env").resolve()
    try:
        candidate.relative_to(PROJECTS)
        inside_projects = True
    except ValueError:
        inside_projects = False
    if candidate != env_file and not inside_projects:
        raise WorkspaceError(403, "只允许访问 projects 文件夹")
    return candidate


def read_env_value(key: str) -> str:
    """读取软件根目录 .env 中的配置，忽略注释与空行。"""
    try:
        text = (ROOT / ".env").read_text(encoding="utf-8")
    except OSError:
        return ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        if name.strip() != key:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        return value
    return ""


def unique_destination(directory: Path, filename: str) -> Path:
    candidate = directory / filename
    if not candidate.exists():
        return candidate
    stem, suffix = Path(filename).stem, Path(filename).suffix
    for index in range(1, 10000):
        candidate = directory / f"{stem} ({index}){suffix}"
        if not candidate.exists():
            return candidate
    raise WorkspaceError(409, "同名文件过多，请重命名后再导入")


def validate_download_url(value: str) -> str:
    """仅允许下载火山引擎官方域名上的 HTTPS 成片，避免开放代理。"""
    parsed = urlsplit(value)
    host = (parsed.hostname or "").lower().rstrip(".")
    allowed = any(host == suffix[1:] or host.endswith(suffix) for suffix in ALLOWED_DOWNLOAD_SUFFIXES)
    if parsed.scheme != "https" or not host or not allowed or parsed.username or parsed.password:
        raise ValueError("仅支持火山引擎官方 HTTPS 成片地址")
    return value


class SafeRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_download_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class StudioHandler(BaseHTTPRequestHandler):
    server_version = "BCStudioLocal/1.0"

    def log_message(self, fmt, *args):
        sys.stdout.write(f"[本地助手] {fmt % args}\n")
        sys.stdout.flush()

    def allowed_origin(self) -> str | None:
        origin = self.headers.get("Origin", "")
        port = self.server.server_port
        allowed = {"", "null", f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
        return origin if origin in allowed else None

    def send_common_headers(self, cors: bool = False):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if cors:
            origin = self.allowed_origin()
            if origin is not None:
                self.send_header("Access-Control-Allow-Origin", origin or "*")
                self.send_header("Vary", "Origin")

    def send_text(self, status: int, text: str, cors: bool = False, content_type: str = "text/plain; charset=utf-8"):
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_common_headers(cors)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status: int, data: dict, cors: bool = False):
        self.send_text(status, json.dumps(data, ensure_ascii=False), cors, "application/json; charset=utf-8")

    def workspace_origin_allowed(self) -> bool:
        origin = self.headers.get("Origin", "")
        port = self.server.server_port
        return origin in {"", f"http://127.0.0.1:{port}", f"http://localhost:{port}"}

    def require_workspace_origin(self) -> bool:
        if self.workspace_origin_allowed():
            return True
        self.send_json(403, {"error": "Forbidden", "code": "SecurityError"}, True)
        return False

    def read_json(self, limit: int = 1024 * 1024) -> dict:
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError as error:
            raise WorkspaceError(400, "无效的请求长度") from error
        if length < 0 or length > limit:
            raise WorkspaceError(413, "请求内容过大")
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise WorkspaceError(400, "请求不是有效的 JSON") from error
        if not isinstance(data, dict):
            raise WorkspaceError(400, "请求格式不正确")
        return data

    def handle_workspace_error(self, error: Exception):
        if isinstance(error, WorkspaceError):
            self.send_json(error.status, {"error": str(error), "code": error.code}, True)
        elif isinstance(error, FileNotFoundError):
            self.send_json(404, {"error": "文件或文件夹不存在", "code": "NotFoundError"}, True)
        elif isinstance(error, FileExistsError):
            self.send_json(409, {"error": "文件或文件夹已存在", "code": "InvalidModificationError"}, True)
        elif isinstance(error, PermissionError):
            self.send_json(403, {"error": "没有文件读写权限", "code": "NotAllowedError"}, True)
        elif isinstance(error, OSError):
            self.send_json(500, {"error": f"文件操作失败：{error}", "code": "DataError"}, True)
        else:
            raise error

    def list_workspace_directory(self, query: str):
        directory = workspace_path(parse_qs(query).get("path", [""])[0])
        if not directory.is_dir():
            raise WorkspaceError(404, "文件夹不存在", "NotFoundError")
        entries = [
            {"name": entry.name, "kind": "directory" if entry.is_dir() else "file"}
            for entry in directory.iterdir()
            if not entry.name.startswith(".bc-upload-")
        ]
        entries.sort(key=lambda entry: entry["name"].casefold())
        self.send_json(200, {"entries": entries}, True)

    def make_workspace_directory(self):
        data = self.read_json()
        directory = workspace_path(data.get("path", ""))
        if directory == PROJECTS or PROJECTS in directory.parents:
            if directory.exists():
                if not directory.is_dir():
                    raise WorkspaceError(409, "同名文件已存在", "InvalidModificationError")
            elif data.get("create"):
                directory.mkdir()
            else:
                raise WorkspaceError(404, "文件夹不存在", "NotFoundError")
        else:
            raise WorkspaceError(403, "只能在 projects 中新建文件夹")
        self.send_json(200, {"name": directory.name, "kind": "directory"}, True)

    def rename_workspace_project(self):
        data = self.read_json()
        source = workspace_path(data.get("path", ""))
        if source.parent != PROJECTS or not source.is_dir():
            raise WorkspaceError(404, "项目不存在", "NotFoundError")
        name = str(data.get("name", "")).strip()
        if (not name or len(name) > 60 or name in {".", ".."} or name.startswith(".")
                or name.endswith(".") or any(ch in '/\\:*?"<>|' or ord(ch) < 32 for ch in name)):
            raise WorkspaceError(400, "项目名称包含不能用于文件夹的字符", "InvalidModificationError")
        target = PROJECTS / name
        if target != source:
            if target.exists():
                if not target.samefile(source):
                    raise WorkspaceError(409, "同名项目已存在", "InvalidModificationError")
                temporary = PROJECTS / f".rename-{os.getpid()}-{os.urandom(4).hex()}"
                source.rename(temporary)
                temporary.rename(target)
            else:
                source.rename(target)
        self.send_json(200, {"path": f"projects/{name}", "name": name}, True)

    def read_workspace_file(self, query: str):
        path = workspace_path(parse_qs(query).get("path", [""])[0])
        if not path.is_file():
            raise WorkspaceError(404, "文件不存在", "NotFoundError")
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        with path.open("rb") as source:
            self.send_response(200)
            self.send_common_headers(True)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(path.stat().st_size))
            self.send_header("X-Last-Modified", str(int(path.stat().st_mtime * 1000)))
            self.end_headers()
            shutil.copyfileobj(source, self.wfile, length=1024 * 1024)

    def write_workspace_file(self, query: str):
        path = workspace_path(parse_qs(query).get("path", [""])[0])
        if path == PROJECTS or not path.parent.is_dir():
            raise WorkspaceError(404, "目标文件夹不存在", "NotFoundError")
        if path.exists() and not path.is_file():
            raise WorkspaceError(409, "目标是文件夹", "InvalidModificationError")
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError as error:
            raise WorkspaceError(400, "无效的请求长度") from error
        if length < 0:
            raise WorkspaceError(400, "无效的请求长度")
        temporary_name = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".bc-upload-", delete=False) as target:
                temporary_name = target.name
                remaining = length
                while remaining:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise WorkspaceError(400, "文件上传不完整")
                    target.write(chunk)
                    remaining -= len(chunk)
            os.replace(temporary_name, path)
            temporary_name = None
        finally:
            if temporary_name:
                Path(temporary_name).unlink(missing_ok=True)
        self.send_json(200, {"name": path.name, "size": length}, True)

    def delete_workspace_file(self, query: str):
        path = workspace_path(parse_qs(query).get("path", [""])[0])
        if not path.is_file():
            raise WorkspaceError(404, "文件不存在", "NotFoundError")
        if path == (ROOT / ".env").resolve():
            raise WorkspaceError(403, "不能通过素材库删除 .env")
        path.unlink()
        self.send_json(200, {"deleted": path.name}, True)

    def import_workspace_paths(self):
        data = self.read_json()
        project = data.get("project", "")
        kind = data.get("kind", "")
        paths = data.get("paths", [])
        if not isinstance(project, str) or not project or Path(project).name != project or project in {".", ".."}:
            raise WorkspaceError(400, "项目名称不正确")
        if kind not in ASSET_FOLDERS:
            raise WorkspaceError(400, "素材库类型不正确")
        if not isinstance(paths, list) or not paths or len(paths) > 100 or not all(isinstance(item, str) for item in paths):
            raise WorkspaceError(400, "请提供 1–100 个文件路径")
        project_directory = workspace_path(f"projects/{project}")
        if not project_directory.is_dir():
            raise WorkspaceError(404, "项目不存在", "NotFoundError")
        destination_directory = workspace_path(f"projects/{project}/{ASSET_FOLDERS[kind]}")
        destination_directory.mkdir(exist_ok=True)
        sources = []
        for value in paths:
            cleaned = value.strip()
            if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {'\"', "'"}:
                cleaned = cleaned[1:-1]
            source = Path(cleaned).expanduser()
            if not source.is_file():
                raise WorkspaceError(404, f"找不到文件：{cleaned}", "NotFoundError")
            if source.suffix.lower() not in ASSET_EXTENSIONS[kind]:
                raise WorkspaceError(400, f"{source.name} 不是支持的{kind}文件")
            sources.append(source)
        imported = []
        for source in sources:
            destination = unique_destination(destination_directory, source.name)
            shutil.copy2(source, destination)
            imported.append({"name": destination.name, "source": str(source)})
        self.send_json(200, {"imported": imported}, True)

    def analyze_video_scene_cuts(self):
        data = self.read_json()
        video = workspace_path(str(data.get("videoPath", "")))
        if video.suffix.lower() not in ASSET_EXTENSIONS["video"] or not video.is_file():
            raise WorkspaceError(404, "找不到用于切点分析的视频", "NotFoundError")
        ffmpeg = shutil.which("ffmpeg")
        ffprobe = shutil.which("ffprobe")
        if not ffmpeg or not ffprobe:
            raise WorkspaceError(503, "真实切点分析需要本机安装 FFmpeg / FFprobe", "SceneAnalysisUnavailable")
        probe = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
            capture_output=True, text=True, timeout=30, check=False,
        )
        if probe.returncode != 0:
            raise WorkspaceError(500, f"无法读取视频时长：{(probe.stderr or probe.stdout).strip()[-800:]}", "SceneAnalysisError")
        try:
            duration = float((probe.stdout or "").strip())
        except ValueError as error:
            raise WorkspaceError(500, "视频时长无效", "SceneAnalysisError") from error
        if duration <= 0:
            raise WorkspaceError(500, "视频时长无效", "SceneAnalysisError")
        threshold = 0.18
        command = [
            ffmpeg, "-hide_banner", "-i", str(video),
            "-vf", f"scale=640:-2,select='gt(scene,{threshold})',showinfo",
            "-an", "-fps_mode", "passthrough", "-f", "null", "-",
        ]
        if not SCENE_ANALYSIS_LOCK.acquire(timeout=300):
            raise WorkspaceError(503, "另一个视频切点分析正在进行，请稍后再试", "SceneAnalysisBusy")
        try:
            try:
                completed = subprocess.run(command, capture_output=True, text=True, timeout=180, check=False)
            except subprocess.TimeoutExpired as error:
                raise WorkspaceError(504, "视频切点分析超时", "SceneAnalysisError") from error
        finally:
            SCENE_ANALYSIS_LOCK.release()
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "视频切点分析失败").strip()[-1200:]
            raise WorkspaceError(500, f"视频切点分析失败：{detail}", "SceneAnalysisError")
        cuts = sorted({round(float(value), 6) for value in re.findall(r"pts_time:([0-9]+(?:\.[0-9]+)?)", completed.stderr or "")})
        cuts = [value for value in cuts if 0.05 < value < duration - 0.05]
        self.send_json(200, {
            "duration": duration, "cuts": cuts, "engine": "ffmpeg-scene",
            "version": 1, "threshold": threshold,
        }, True)

    def analyze_music_structure(self):
        data = self.read_json()
        audio = workspace_path(str(data.get("audioPath", "")))
        if audio.suffix.lower() not in ASSET_EXTENSIONS["audio"] or not audio.is_file():
            raise WorkspaceError(404, "找不到用于音乐结构分析的原始音频", "NotFoundError")
        if not ALLINONE_MLX_PATH.is_file():
            raise WorkspaceError(503, "All-in-One MLX 尚未安装", "StructureUnavailable")
        temporary = Path(tempfile.mkdtemp(prefix=".bc-structure-", dir=audio.parent))
        try:
            command = [
                str(ALLINONE_MLX_PATH), str(audio),
                "--out-dir", str(temporary / "result"),
                "--demix-dir", str(temporary / "demix"),
                "--spec-dir", str(temporary / "spec"),
                "--no-multiprocess",
            ]
            environment = os.environ.copy()
            environment.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
            if not STRUCTURE_LOCK.acquire(timeout=300):
                raise WorkspaceError(503, "另一个音乐结构分析正在进行，请稍后再试", "StructureBusy")
            try:
                try:
                    completed = subprocess.run(
                        command, capture_output=True, text=True, timeout=600, check=False, env=environment
                    )
                except subprocess.TimeoutExpired as error:
                    raise WorkspaceError(504, "音乐结构分析超时", "StructureError") from error
            finally:
                STRUCTURE_LOCK.release()
            if completed.returncode != 0:
                detail = (completed.stderr or completed.stdout or "All-in-One 分析失败").strip()[-1200:]
                raise WorkspaceError(500, f"音乐结构分析失败：{detail}", "StructureError")
            candidates = [
                path for path in temporary.rglob("*.json")
                if path.is_file() and path.name == f"{audio.stem}.json"
            ]
            if not candidates:
                raise WorkspaceError(500, "音乐结构分析没有返回段落结果", "StructureError")
            result = json.loads(candidates[0].read_text(encoding="utf-8"))
            result["engine"] = "all-in-one-mlx"
            result["model"] = "harmonix-all"
            self.send_json(200, result, True)
        finally:
            shutil.rmtree(temporary, ignore_errors=True)

    def align_lyrics(self):
        data = self.read_json()
        audio = workspace_path(str(data.get("audioPath", "")))
        if audio.suffix.lower() not in ASSET_EXTENSIONS["audio"] or not audio.is_file():
            raise WorkspaceError(404, "找不到用于对轨的歌曲音频", "NotFoundError")
        lyrics = data.get("lyrics", "")
        if not isinstance(lyrics, str) or not lyrics.strip():
            raise WorkspaceError(400, "请先粘贴原始歌词", "AlignmentError")
        language = str(data.get("language", "zh"))
        if not re.fullmatch(r"(?:auto|[a-zA-Z-]{2,12})", language):
            raise WorkspaceError(400, "歌词语言参数不正确", "AlignmentError")
        sections = data.get("sections")
        onsets = data.get("onsets") or []
        if not isinstance(onsets, list) or len(onsets) > 200_000:
            raise WorkspaceError(400, "节奏节点参数不正确", "AlignmentError")
        try:
            if isinstance(sections, list) and sections:
                result = align_lyrics_hybrid(audio, lyrics, sections, language, onsets)
            else:
                result = align_lyrics_with_whisperx(audio, lyrics, language)
        except WorkspaceError:
            raise
        except Exception as error:
            raise WorkspaceError(500, f"歌词对轨失败：{error}", "AlignmentError") from error
        self.send_json(200, result, True)

    def proxy_chat_completions(self):
        # 浏览器直连模型接口被网络 / 跨域拦截时的同域回退；密钥只保留在本地助手中。
        data = self.read_json(30 * 1024 * 1024)
        api_key = read_env_value("ARK_API_KEY")
        base_url = (read_env_value("ARK_BASE_URL") or "https://ark.cn-beijing.volces.com/api/v3").rstrip("/")
        if not api_key:
            raise WorkspaceError(400, "未配置 ARK_API_KEY，无法代理接口请求", "ConfigError")
        request = Request(
            f"{base_url}/chat/completions",
            data=json.dumps(data, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=900) as response:
                status = response.status
                body = response.read().decode("utf-8", errors="replace")
            self.send_text(status, body, True, "application/json; charset=utf-8")
        except HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace").strip()
            try:
                parsed = json.loads(detail)
            except Exception:
                parsed = None
            if not isinstance(parsed, dict):
                parsed = {"error": {"message": detail[:1200] or f"上游接口返回 {error.code}"}}
            parsed.setdefault("code", "UpstreamError")
            self.send_json(error.code, parsed, True)
        except URLError as error:
            raise WorkspaceError(502, f"接口代理失败：{error.reason}", "UpstreamError") from error
        except Exception as error:
            raise WorkspaceError(502, f"接口代理失败：{error}", "UpstreamError") from error


    def do_OPTIONS(self):
        path = urlsplit(self.path).path
        workspace = path.startswith("/api/")
        if (path != "/download" and not workspace) or (workspace and not self.workspace_origin_allowed()) or (not workspace and self.allowed_origin() is None):
            self.send_text(403, "Forbidden")
            return
        self.send_response(204)
        self.send_common_headers(True)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.path == "/favicon.ico":
            # 浏览器默认探测的图标：返回 204，避免控制台出现 404 噪音。
            self.send_response(204)
            self.send_common_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if parsed.path == "/download":
            self.proxy_download(parsed.query)
            return
        if parsed.path == "/health":
            self.send_json(200, {"app": "bc-studio", "workspace": True, "hybridAlignment": True, "mp4Export": shutil.which("ffmpeg") is not None, "chatProxy": True, "rootName": ROOT.name}, True)
            return
        if parsed.path in {"/api/fs/list", "/api/fs/file"}:
            if not self.require_workspace_origin():
                return
            try:
                if parsed.path == "/api/fs/list":
                    self.list_workspace_directory(parsed.query)
                else:
                    self.read_workspace_file(parsed.query)
            except Exception as error:
                self.handle_workspace_error(error)
            return
        if self.allowed_origin() is None:
            self.send_text(403, "Forbidden")
            return
        if parsed.path in ("/", "/index.html"):
            self.serve_static(ROOT / "index.html")
            return
        if parsed.path == "/prompts.js":
            self.serve_static(ROOT / "prompts.js")
            return
        if parsed.path.startswith("/fonts/"):
            relative = unquote(parsed.path).lstrip("/")
            candidate = (ROOT / relative).resolve()
            try:
                candidate.relative_to(ROOT / "fonts")
            except ValueError:
                self.send_text(404, "Not found")
                return
            if candidate.is_file():
                self.serve_static(candidate)
                return
        if parsed.path.startswith("/projects/"):
            relative = unquote(parsed.path).lstrip("/")
            candidate = (ROOT / relative).resolve()
            try:
                candidate.relative_to(PROJECTS)
            except ValueError:
                self.send_text(404, "Not found")
                return
            if candidate.is_file():
                self.serve_static(candidate)
                return
        self.send_text(404, "Not found")

    def serve_static(self, path: Path):
        try:
            body = path.read_bytes()
        except OSError:
            self.send_text(404, "Not found")
            return
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if path.suffix == ".html":
            content_type = "text/html; charset=utf-8"
        elif path.suffix in (".js", ".json", ".md"):
            content_type = f"text/{'javascript' if path.suffix == '.js' else 'plain'}; charset=utf-8"
        self.send_response(200)
        self.send_common_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def proxy_download(self, query: str):
        if self.allowed_origin() is None:
            self.send_text(403, "Forbidden", True)
            return
        video_url = parse_qs(query).get("url", [""])[0]
        try:
            validate_download_url(video_url)
        except ValueError as error:
            self.send_text(403, str(error), True)
            return

        request = Request(
            video_url,
            headers={"User-Agent": "BCStudio-Local/1.0", "Accept-Encoding": "identity"},
        )
        opener = build_opener(SafeRedirectHandler())
        headers_sent = False
        try:
            with opener.open(request, timeout=60) as response:
                self.send_response(200)
                self.send_common_headers(True)
                self.send_header("Content-Type", response.headers.get("Content-Type", "video/mp4"))
                length = response.headers.get("Content-Length")
                if length:
                    self.send_header("Content-Length", length)
                self.send_header("Connection", "close")
                self.end_headers()
                headers_sent = True
                expected = int(length) if length and length.isdigit() else None
                copied = 0
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    copied += len(chunk)
                if expected is not None and copied != expected:
                    sys.stdout.write(f"[本地助手] 成片流不完整：已转发 {copied}/{expected} 字节\n")
                    sys.stdout.flush()
                    self.close_connection = True
        except HTTPError as error:
            if headers_sent:
                sys.stdout.write(f"[本地助手] 成片响应出错：HTTP {error.code}\n")
                sys.stdout.flush()
                self.close_connection = True
            else:
                self.send_text(502, f"成片服务器返回 HTTP {error.code}", True)
        except (URLError, TimeoutError, ValueError) as error:
            if headers_sent:
                sys.stdout.write(f"[本地助手] 成片传输中断：{error}\n")
                sys.stdout.flush()
                self.close_connection = True
            else:
                self.send_text(502, f"本地下载助手获取成片失败：{error}", True)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except OSError as error:
            sys.stdout.write(f"[本地助手] 成片下载连接中断：{error}\n")
            sys.stdout.flush()
            self.close_connection = True

    def export_mp4(self, query: str):
        """将浏览器视频转码为 MP4。"""
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError as error:
            raise WorkspaceError(400, "无效的导出内容长度") from error
        if length <= 0 or length > 2 * 1024 * 1024 * 1024:
            raise WorkspaceError(413, "导出视频为空或超过 2GB 限制")
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise WorkspaceError(503, "MP4 导出需要本机安装 FFmpeg，并确保 ffmpeg 在 PATH 中", "ExportUnavailable")
        params = parse_qs(query)
        project = str(params.get("project", [""])[0])
        directory = workspace_path(f"projects/{project}/videos")
        if not directory.is_dir():
            raise WorkspaceError(404, "项目视频文件夹不存在", "NotFoundError")
        requested = Path(str(params.get("name", ["export.mp4"])[0])).name
        stem = re.sub(r"[^\w\-㐀-鿿]+", "_", Path(requested).stem).strip("._") or "export"
        temp_directory = Path(tempfile.mkdtemp(prefix=".bc-export-", dir=directory))
        source = temp_directory / "input.webm"
        target = temp_directory / f"{stem}.mp4"
        try:
            with source.open("wb") as output:
                remaining = length
                while remaining:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise WorkspaceError(400, "导出视频传输不完整")
                    output.write(chunk)
                    remaining -= len(chunk)
            command = [
                ffmpeg, "-y", "-loglevel", "error", "-i", str(source),
                "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(target)
            ]
            try:
                result = subprocess.run(command, capture_output=True, text=True, timeout=1800, check=False)
            except subprocess.TimeoutExpired as error:
                raise WorkspaceError(504, "MP4 转码超时，请稍后再试", "ExportError") from error
            if result.returncode != 0 or not target.is_file():
                detail = (result.stderr or result.stdout or "FFmpeg 转码失败").strip()[-800:]
                raise WorkspaceError(500, f"MP4 转码失败：{detail}", "ExportError")
            payload = target.read_bytes()
            self.send_response(200)
            self.send_common_headers(True)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        finally:
            shutil.rmtree(temp_directory, ignore_errors=True)

    def do_POST(self):
        parsed = urlsplit(self.path)
        if parsed.path not in {"/api/fs/mkdir", "/api/fs/rename", "/api/fs/import", "/api/lyrics/align", "/api/music/structure", "/api/video/scene-cuts", "/api/export/mp4", "/api/llm/chat"}:
            self.send_text(404, "Not found")
            return
        if not self.require_workspace_origin():
            return
        try:
            if parsed.path == "/api/fs/mkdir":
                self.make_workspace_directory()
            elif parsed.path == "/api/fs/rename":
                self.rename_workspace_project()
            elif parsed.path == "/api/fs/import":
                self.import_workspace_paths()
            elif parsed.path == "/api/export/mp4":
                self.export_mp4(parsed.query)
            elif parsed.path == "/api/music/structure":
                self.analyze_music_structure()
            elif parsed.path == "/api/video/scene-cuts":
                self.analyze_video_scene_cuts()
            elif parsed.path == "/api/llm/chat":
                self.proxy_chat_completions()
            else:
                self.align_lyrics()
        except Exception as error:
            self.handle_workspace_error(error)

    def do_PUT(self):
        parsed = urlsplit(self.path)
        if parsed.path != "/api/fs/file":
            self.send_text(404, "Not found")
            return
        if not self.require_workspace_origin():
            return
        try:
            self.write_workspace_file(parsed.query)
        except Exception as error:
            self.handle_workspace_error(error)

    def do_DELETE(self):
        parsed = urlsplit(self.path)
        if parsed.path != "/api/fs/file":
            self.send_text(404, "Not found")
            return
        if not self.require_workspace_origin():
            return
        try:
            self.delete_workspace_file(parsed.query)
        except Exception as error:
            self.handle_workspace_error(error)

    def do_HEAD(self):
        self.send_text(405, "Method not allowed")


def open_studio(url: str):
    if sys.platform == "darwin":
        for app in ("Google Chrome", "Microsoft Edge"):
            result = subprocess.run(
                ["open", "-a", app, url],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            if result.returncode == 0:
                return
    webbrowser.open(url)


def main():
    parser = argparse.ArgumentParser(description="启动创作台、本地下载助手与可选歌词对轨服务")
    parser.add_argument("--port", type=int, default=int(os.environ.get("BC_STUDIO_PORT", "8765")))
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args()

    server = ThreadingHTTPServer(("127.0.0.1", args.port), StudioHandler)
    url = f"http://127.0.0.1:{server.server_port}/"
    print("帧流 FrameFlow 已启动。项目固定保存在 projects 文件夹，素材可直接导入。")
    print(f"地址：{url}")
    print("请保持此窗口运行；按 Ctrl+C 停止。")
    if not args.no_browser:
        threading.Timer(0.6, open_studio, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
