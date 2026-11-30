"""Lightweight local ONNX multi-task estimator for psychological state and intent.

Uses only stdlib + numpy + onnxruntime (no torch/transformers runtime dependency).
Safety risk_level always remains owned by SafetyGuard; explicit rule intent takes
precedence via resolve_estimated_intent().
"""

from __future__ import annotations

from copy import copy
import json
from pathlib import Path
import time
import unicodedata

import numpy as np

from .context_state import ContextStateEstimator
from .schemas import EmotionEstimate, InteractionIntent, PsychologicalState, SafetyAction


def _is_whitespace(char: str) -> bool:
    if char in (" ", "\t", "\n", "\r"):
        return True
    return unicodedata.category(char) == "Zs"


def _is_control(char: str) -> bool:
    if char in ("\t", "\n", "\r"):
        return False
    return unicodedata.category(char) in ("Cc", "Cf")


def _is_punctuation(char: str) -> bool:
    cp = ord(char)
    if (
        (33 <= cp <= 47)
        or (58 <= cp <= 64)
        or (91 <= cp <= 96)
        or (123 <= cp <= 126)
    ):
        return True
    return unicodedata.category(char).startswith("P")


def _is_chinese_char(cp: int) -> bool:
    return (
        (0x4E00 <= cp <= 0x9FFF)
        or (0x3400 <= cp <= 0x4DBF)
        or (0x20000 <= cp <= 0x2A6DF)
        or (0x2A700 <= cp <= 0x2B73F)
        or (0x2B740 <= cp <= 0x2B81F)
        or (0x2B820 <= cp <= 0x2CEAF)
        or (0xF900 <= cp <= 0xFAFF)
        or (0x2F800 <= cp <= 0x2FA1F)
    )


class BertWordPieceTokenizer:
    """Minimal pure-Python Chinese BERT WordPiece tokenizer matching HF BertTokenizer."""

    def __init__(self, vocab_path: Path, do_lower_case: bool = True):
        self.vocab: dict[str, int] = {}
        with vocab_path.open("r", encoding="utf-8") as f:
            for idx, line in enumerate(f):
                token = line.rstrip("\r\n")
                self.vocab[token] = idx
        self.do_lower_case = do_lower_case
        self.cls_id = self.vocab.get("[CLS]", 101)
        self.sep_id = self.vocab.get("[SEP]", 102)
        self.unk_id = self.vocab.get("[UNK]", 100)
        self.unk_token = "[UNK]"
        self.max_input_chars_per_word = 100

    def _clean_text(self, text: str) -> str:
        out = []
        for ch in text:
            cp = ord(ch)
            if cp == 0 or cp == 0xFFFD or _is_control(ch):
                continue
            out.append(" " if _is_whitespace(ch) else ch)
        return "".join(out)

    def _tokenize_chinese_chars(self, text: str) -> str:
        out = []
        for ch in text:
            if _is_chinese_char(ord(ch)):
                out.append(" ")
                out.append(ch)
                out.append(" ")
            else:
                out.append(ch)
        return "".join(out)

    def _strip_accents(self, text: str) -> str:
        return "".join(
            ch
            for ch in unicodedata.normalize("NFD", text)
            if unicodedata.category(ch) != "Mn"
        )

    def _split_on_punc(self, text: str) -> list[str]:
        chars = list(text)
        output: list[list[str]] = []
        start_new = True
        for ch in chars:
            if _is_punctuation(ch):
                output.append([ch])
                start_new = True
            else:
                if start_new:
                    output.append([])
                start_new = False
                output[-1].append(ch)
        return ["".join(x) for x in output]

    def _wordpiece(self, token: str) -> list[str]:
        if len(token) > self.max_input_chars_per_word:
            return [self.unk_token]
        sub_tokens: list[str] = []
        start = 0
        n = len(token)
        while start < n:
            end = n
            cur_substr = None
            while start < end:
                substr = token[start:end]
                if start > 0:
                    substr = "##" + substr
                if substr in self.vocab:
                    cur_substr = substr
                    break
                end -= 1
            if cur_substr is None:
                return [self.unk_token]
            sub_tokens.append(cur_substr)
            start = end
        return sub_tokens

    def encode(self, text: str, max_length: int = 128) -> tuple[np.ndarray, np.ndarray]:
        cleaned = self._tokenize_chinese_chars(self._clean_text(text))
        token_ids: list[int] = [self.cls_id]
        limit = max(2, max_length) - 1
        for orig in cleaned.strip().split():
            if self.do_lower_case:
                orig = self._strip_accents(orig.lower())
            for piece in self._split_on_punc(orig):
                if not piece:
                    continue
                for wp in self._wordpiece(piece):
                    token_ids.append(self.vocab.get(wp, self.unk_id))
                    if len(token_ids) >= limit:
                        break
                if len(token_ids) >= limit:
                    break
            if len(token_ids) >= limit:
                break
        token_ids.append(self.sep_id)
        input_ids = np.asarray([token_ids], dtype=np.int64)
        attention_mask = np.ones_like(input_ids, dtype=np.int64)
        return input_ids, attention_mask


class OnnxStateIntentEstimator:
    """Fast local ONNX multi-task estimator for state dimensions, intent, and advice preference."""

    def __init__(
        self,
        model_dir: str | Path,
        quantized: bool = False,
        intra_op_num_threads: int = 4,
    ):
        self.model_dir = Path(model_dir)
        self.quantized = quantized
        self.intra_op_num_threads = intra_op_num_threads
        self.rules = ContextStateEstimator()
        self._session = None
        self._tokenizer: BertWordPieceTokenizer | None = None
        self._config: dict | None = None
        self._load_error: str | None = None
        self.last_latency_ms: float | None = None
        self._load()

    def _load(self) -> None:
        try:
            import onnxruntime as ort

            cfg_path = self.model_dir / "model_config.json"
            vocab_path = self.model_dir / "vocab.txt"
            model_name = "model_int8.onnx" if self.quantized else "model_fp32.onnx"
            model_path = self.model_dir / model_name
            if not model_path.is_file() and self.quantized:
                model_path = self.model_dir / "model_fp32.onnx"
            if not (cfg_path.is_file() and vocab_path.is_file() and model_path.is_file()):
                raise FileNotFoundError(f"Missing ONNX estimator artifacts in {self.model_dir}")

            self._config = json.loads(cfg_path.read_text(encoding="utf-8"))
            self._tokenizer = BertWordPieceTokenizer(vocab_path)
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = self.intra_op_num_threads
            opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            self._session = ort.InferenceSession(
                str(model_path), sess_options=opts, providers=["CPUExecutionProvider"]
            )
            self._load_error = None
        except Exception as exc:
            self._session = None
            self._load_error = f"{type(exc).__name__}: {exc}"

    @property
    def is_ready(self) -> bool:
        return (
            self._session is not None
            and self._tokenizer is not None
            and self._config is not None
        )

    def for_connection(self) -> OnnxStateIntentEstimator:
        """Share loaded inference artifacts while keeping per-connection metrics."""
        estimator = copy(self)
        estimator.last_latency_ms = None
        return estimator

    def predict_structured(self, text: str) -> dict:
        if not self.is_ready:
            raise RuntimeError(self._load_error or "ONNX estimator not loaded")
        assert self._tokenizer is not None and self._session is not None and self._config is not None

        t0 = time.perf_counter()
        input_ids, attention_mask = self._tokenizer.encode(
            text, max_length=int(self._config.get("max_length", 128))
        )
        intent_logits, pref_logits, obs_logits, score_preds = self._session.run(
            None,
            {"input_ids": input_ids, "attention_mask": attention_mask},
        )
        self.last_latency_ms = (time.perf_counter() - t0) * 1000.0

        intents = self._config["intents"]
        prefs = self._config["advice_preferences"]
        dims = self._config["dims"]
        thresholds = self._config.get("obs_thresholds", [0.5, 0.5, 0.5])

        intent_idx = int(np.argmax(intent_logits[0]))
        pref_idx = int(np.argmax(pref_logits[0]))
        obs_probs = 1.0 / (1.0 + np.exp(-np.clip(obs_logits[0], -30.0, 30.0)))

        scores: dict[str, float | None] = {}
        for j, dim in enumerate(dims):
            if float(obs_probs[j]) >= float(thresholds[j]):
                scores[dim] = round(float(np.clip(score_preds[0][j], 0.0, 1.0)), 3)
            else:
                scores[dim] = None

        return {
            "intent": intents[intent_idx],
            "advice_preference": prefs[pref_idx],
            "scores": scores,
            "latency_ms": self.last_latency_ms,
        }

    async def estimate(self, text: str, safety) -> PsychologicalState:
        state = await self.rules.estimate(text, safety)
        if (
            safety.action == SafetyAction.ESCALATE
            or safety.safe_response
            or not text.strip()
        ):
            return state
        try:
            pred = self.predict_structured(text)
        except Exception:
            state.estimator_fallback_reason = "invalid_response"
            return state

        observed = {k: v for k, v in pred["scores"].items() if v is not None}
        state.estimator_source = "onnx_v1"
        state.observed_dimensions = list(observed)
        state.emotion = EmotionEstimate(
            **{k: observed.get(k) for k in ("stress", "anxiety", "low_mood")}
        )
        state.confidence = "medium" if observed else "unknown"
        state.summary = (
            "onnx estimated signals: " + ", ".join(observed)
            if observed
            else "no observed dimensions"
        )
        intent_val = pred["intent"]
        pref_val = pred["advice_preference"]
        state.interaction_intent = InteractionIntent(
            primary=intent_val if intent_val != "other" else "unknown",
            certainty="inferred",
            source="current_turn",
            advice_preference=pref_val,
            preference_source="current_turn" if pref_val != "unspecified" else "unknown",
            feedback="unspecified",
            feedback_source="unknown",
        )
        return state

    async def aclose(self) -> None:
        self._session = None
