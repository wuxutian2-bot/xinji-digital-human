"""Measurements from a single decoded microphone segment."""

from dataclasses import dataclass
import re

import numpy as np


@dataclass(frozen=True)
class AcousticEvidence:
    emotion: str | None
    event: str | None
    longest_pause_s: float | None
    chinese_chars_per_s: float | None
    rate_ratio: float | None = None


def _tag(raw, allowed):
    tag = (raw or "").removeprefix("<|").removesuffix("|>").lower()
    return tag if tag in allowed else None


def measure_segment(result, audio: np.ndarray, sample_rate: int) -> AcousticEvidence:
    emotion = _tag(
        getattr(result, "emotion", None),
        {
            "neutral",
            "happy",
            "sad",
            "angry",
            "fearful",
            "disgusted",
            "surprised",
            "other",
        },
    )
    event = _tag(
        getattr(result, "event", None),
        {
            "speech",
            "cry",
            "laughter",
            "breath",
            "cough",
            "sneeze",
            "applause",
            "bgm",
            "sing",
            "speech_noise",
            "nospeech",
        },
    )
    frame = max(1, round(sample_rate * 0.02))
    frames = audio[: audio.size // frame * frame].reshape(-1, frame)
    pause = rate = None
    if len(frames):
        rms = np.sqrt(np.mean(frames**2, axis=1))
        # Require a quiet run bracketed by sustained activity on both sides.
        # Omitting the recording edges also excludes microphone/VAD padding.
        active = rms > max(0.002, float(np.percentile(rms, 90)) * 0.09)
        edges = np.flatnonzero(np.diff(active.astype(int), prepend=0, append=0))
        runs = edges.reshape(-1, 2)
        runs = runs[(runs[:, 1] - runs[:, 0]) >= 3]
        if len(runs):
            gaps = runs[1:, 0] - runs[:-1, 1]
            pause = round(float(gaps.max(initial=0)) * frame / sample_rate, 2)
            # Articulation rate: retain short within-word gaps, omit long pauses.
            duration = (
                (
                    runs[-1, 1]
                    - runs[0, 0]
                    - gaps[gaps * frame >= sample_rate * 0.25].sum()
                )
                * frame
                / sample_rate
            )
            chars = len(re.findall(r"[\u3400-\u9fff]", result.text))
            if (
                getattr(result, "lang", "") in {"<|zh|>", "zh"}
                and chars >= 4
                and duration >= 0.6
                and not re.search(r"[A-Za-z0-9]", result.text)
            ):
                rate = round(chars / duration, 2)
    return AcousticEvidence(emotion, event, pause, rate)
