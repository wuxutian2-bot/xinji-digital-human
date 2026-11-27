"""Train a lightweight multi-task Chinese encoder (RoBERTa / RBT6 / MacBERT) for
psychological state & interaction intent extraction, and export to FP32/INT8 ONNX.

Runs with the CUDA training environment (D:\\模型微调\\.venv-train\\Scripts\\python.exe).
Strictly never touches the frozen holdout split during training or threshold tuning.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import random
from statistics import mean
import time

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset
from transformers import AutoConfig, AutoModel, AutoTokenizer, get_cosine_schedule_with_warmup

DIMS = ("stress", "anxiety", "low_mood")
INTENTS = (
    "venting",
    "seeking_practical_help",
    "seeking_clarification",
    "ending",
    "small_talk",
    "other",
)
ADVICE_PREFS = ("unspecified", "declined", "requested")
INTENT_TO_ID = {k: i for i, k in enumerate(INTENTS)}
PREF_TO_ID = {k: i for i, k in enumerate(ADVICE_PREFS)}


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def load_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def f1_binary(pairs: list[tuple[bool, bool]]) -> float:
    tp = sum(a and b for a, b in pairs)
    denom = sum(int(a) + int(b) for a, b in pairs)
    return 2 * tp / denom if denom else 0.0


def compute_metrics(truths: list[dict], preds: list[dict]) -> dict:
    pairs = list(zip(truths, preds))
    dim_scores = {}
    for d in DIMS:
        obs_f1 = f1_binary([(t[d] is not None, p[d] is not None) for t, p in pairs])
        overlap = [abs(t[d] - p[d]) for t, p in pairs if t[d] is not None and p[d] is not None]
        dim_scores[d] = {
            "observed_f1": obs_f1,
            "mae": mean(overlap) if overlap else None,
            "paired_n": len(overlap),
        }
    per_intent = {}
    for c in INTENTS:
        per_intent[c] = f1_binary([(t["intent"] == c, p["intent"] == c) for t, p in pairs])
    return {
        "n": len(pairs),
        "dimensions": dim_scores,
        "observed_macro_f1": mean(v["observed_f1"] for v in dim_scores.values()),
        "intent_macro_f1": mean(per_intent.values()),
        "per_intent_f1": per_intent,
        "intent_accuracy": mean(t["intent"] == p["intent"] for t, p in pairs),
        "advice_preference_accuracy": mean(
            t["advice_preference"] == p["advice_preference"] for t, p in pairs
        ),
        "mean_mae": mean(
            v["mae"] for v in dim_scores.values() if v["mae"] is not None
        )
        if any(v["mae"] is not None for v in dim_scores.values())
        else None,
    }


class StateIntentDataset(Dataset):
    def __init__(self, rows: list[dict], tokenizer, max_length: int = 128):
        self.rows = rows
        self.tokenizer = tokenizer
        self.max_length = max_length

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, idx: int) -> dict:
        r = self.rows[idx]
        enc = self.tokenizer(
            r["text"],
            truncation=True,
            max_length=self.max_length,
            padding="max_length",
            return_tensors="pt",
        )
        obs = [1.0 if r[d] is not None else 0.0 for d in DIMS]
        scores = [float(r[d]) if r[d] is not None else 0.0 for d in DIMS]
        return {
            "input_ids": enc["input_ids"].squeeze(0),
            "attention_mask": enc["attention_mask"].squeeze(0),
            "intent": torch.tensor(INTENT_TO_ID[r["intent"]], dtype=torch.long),
            "pref": torch.tensor(PREF_TO_ID[r["advice_preference"]], dtype=torch.long),
            "obs": torch.tensor(obs, dtype=torch.float32),
            "scores": torch.tensor(scores, dtype=torch.float32),
            "weight": torch.tensor(float(r.get("sample_weight", 1.0)), dtype=torch.float32),
        }


class MultiTaskStateIntentEncoder(nn.Module):
    def __init__(self, backbone_name_or_path: str, dropout: float = 0.15):
        super().__init__()
        self.config = AutoConfig.from_pretrained(backbone_name_or_path)
        self.encoder = AutoModel.from_pretrained(backbone_name_or_path, config=self.config)
        hidden = self.config.hidden_size
        self.dropout = nn.Dropout(dropout)
        feat_dim = hidden * 2
        self.intent_head = nn.Linear(feat_dim, len(INTENTS))
        self.pref_head = nn.Linear(feat_dim, len(ADVICE_PREFS))
        self.obs_head = nn.Linear(feat_dim, len(DIMS))
        self.score_head = nn.Linear(feat_dim, len(DIMS))

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor):
        out = self.encoder(input_ids=input_ids, attention_mask=attention_mask)
        seq = out.last_hidden_state
        cls = seq[:, 0, :]
        mask = attention_mask.unsqueeze(-1).to(seq.dtype)
        denom = mask.sum(dim=1).clamp(min=1.0)
        mean_pool = (seq * mask).sum(dim=1) / denom
        feat = self.dropout(torch.cat([cls, mean_pool], dim=-1))
        intent_logits = self.intent_head(feat)
        pref_logits = self.pref_head(feat)
        obs_logits = self.obs_head(feat)
        score_preds = torch.sigmoid(self.score_head(feat))
        return intent_logits, pref_logits, obs_logits, score_preds


@torch.no_grad()
def predict_raw(model: nn.Module, loader: DataLoader, device: torch.device) -> dict[str, np.ndarray]:
    model.eval()
    intent_all, pref_all, obs_all, score_all = [], [], [], []
    for batch in loader:
        il, pl, ol, sp = model(
            batch["input_ids"].to(device), batch["attention_mask"].to(device)
        )
        intent_all.append(il.cpu().numpy())
        pref_all.append(pl.cpu().numpy())
        obs_all.append(torch.sigmoid(ol).cpu().numpy())
        score_all.append(sp.cpu().numpy())
    return {
        "intent_logits": np.concatenate(intent_all, axis=0),
        "pref_logits": np.concatenate(pref_all, axis=0),
        "obs_probs": np.concatenate(obs_all, axis=0),
        "scores": np.concatenate(score_all, axis=0),
    }


def decode_predictions(raw: dict[str, np.ndarray], obs_thresholds: list[float]) -> list[dict]:
    preds = []
    n = len(raw["intent_logits"])
    for i in range(n):
        intent_id = int(np.argmax(raw["intent_logits"][i]))
        pref_id = int(np.argmax(raw["pref_logits"][i]))
        item = {
            "intent": INTENTS[intent_id],
            "advice_preference": ADVICE_PREFS[pref_id],
        }
        for j, d in enumerate(DIMS):
            if float(raw["obs_probs"][i, j]) >= obs_thresholds[j]:
                val = round(float(np.clip(raw["scores"][i, j], 0.0, 1.0)), 3)
                item[d] = val
            else:
                item[d] = None
        preds.append(item)
    return preds


def tune_obs_thresholds(truths: list[dict], raw: dict[str, np.ndarray]) -> list[float]:
    thresholds = []
    for j, d in enumerate(DIMS):
        best_t, best_f1 = 0.5, -1.0
        for t in np.linspace(0.30, 0.70, 9):
            f1 = f1_binary(
                [(r[d] is not None, float(raw["obs_probs"][i, j]) >= t) for i, r in enumerate(truths)]
            )
            if f1 > best_f1 or (abs(f1 - best_f1) < 1e-9 and abs(t - 0.5) < abs(best_t - 0.5)):
                best_f1 = f1
                best_t = float(round(t, 2))
        thresholds.append(best_t)
    return thresholds


def split_dev_by_family(dev_rows: list[dict], val_ratio: float = 0.25, seed: int = 20261127):
    fams = sorted({r["family"] for r in dev_rows})
    rng = random.Random(seed)
    rng.shuffle(fams)
    val_count = max(1, int(round(len(fams) * val_ratio)))
    val_fams = set(fams[:val_count])
    train_dev = [r for r in dev_rows if r["family"] not in val_fams]
    val_dev = [r for r in dev_rows if r["family"] in val_fams]
    return train_dev, val_dev


def train_once(
    backbone: str,
    train_rows: list[dict],
    val_rows: list[dict] | None,
    epochs: int,
    batch_size: int,
    lr: float,
    max_length: int,
    seed: int,
    device: torch.device,
) -> tuple[MultiTaskStateIntentEncoder, object, dict, list[float]]:
    seed_everything(seed)
    tokenizer = AutoTokenizer.from_pretrained(backbone)
    model = MultiTaskStateIntentEncoder(backbone).to(device)

    train_ds = StateIntentDataset(train_rows, tokenizer, max_length=max_length)
    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, drop_last=False)
    val_loader = (
        DataLoader(
            StateIntentDataset(val_rows, tokenizer, max_length=max_length),
            batch_size=64,
            shuffle=False,
        )
        if val_rows
        else None
    )

    # Inverse-sqrt intent class weights to protect minority classes
    counts = Counter(r["intent"] for r in train_rows)
    total = sum(counts.values())
    intent_weights = torch.tensor(
        [math.sqrt(total / max(1, counts[c])) for c in INTENTS],
        dtype=torch.float32,
        device=device,
    )
    intent_weights = intent_weights / intent_weights.mean()

    ce_intent = nn.CrossEntropyLoss(weight=intent_weights, label_smoothing=0.03, reduction="none")
    ce_pref = nn.CrossEntropyLoss(label_smoothing=0.02, reduction="none")
    bce_obs = nn.BCEWithLogitsLoss(reduction="none")
    huber = nn.SmoothL1Loss(beta=0.1, reduction="none")

    no_decay = ("bias", "LayerNorm.weight", "LayerNorm.bias")
    params = [
        {
            "params": [p for n, p in model.named_parameters() if not any(nd in n for nd in no_decay)],
            "weight_decay": 0.01,
        },
        {
            "params": [p for n, p in model.named_parameters() if any(nd in n for nd in no_decay)],
            "weight_decay": 0.0,
        },
    ]
    optimizer = torch.optim.AdamW(params, lr=lr)
    total_steps = max(1, len(train_loader) * epochs)
    scheduler = get_cosine_schedule_with_warmup(
        optimizer, num_warmup_steps=int(0.1 * total_steps), num_training_steps=total_steps
    )
    scaler = torch.amp.GradScaler("cuda", enabled=(device.type == "cuda"))

    best_score = -1e9
    best_state = None
    best_metrics = {}
    best_thresholds = [0.5, 0.5, 0.5]
    history = []

    for epoch in range(1, epochs + 1):
        model.train()
        running_loss = 0.0
        for batch in train_loader:
            optimizer.zero_grad(set_to_none=True)
            input_ids = batch["input_ids"].to(device)
            attention_mask = batch["attention_mask"].to(device)
            y_intent = batch["intent"].to(device)
            y_pref = batch["pref"].to(device)
            y_obs = batch["obs"].to(device)
            y_scores = batch["scores"].to(device)
            w = batch["weight"].to(device)

            with torch.amp.autocast("cuda", dtype=torch.bfloat16, enabled=(device.type == "cuda")):
                il, pl, ol, sp = model(input_ids, attention_mask)
                l_intent = (ce_intent(il, y_intent) * w).mean()
                l_pref = (ce_pref(pl, y_pref) * w).mean()
                l_obs = (bce_obs(ol, y_obs).mean(dim=-1) * w).mean()
                score_mask = y_obs
                if score_mask.sum() > 0:
                    l_score = (huber(sp, y_scores) * score_mask * w.unsqueeze(-1)).sum() / (
                        (score_mask * w.unsqueeze(-1)).sum().clamp(min=1e-6)
                    )
                else:
                    l_score = torch.tensor(0.0, device=device)
                loss = 1.6 * l_intent + 0.9 * l_pref + 1.3 * l_obs + 2.2 * l_score

            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            scaler.step(optimizer)
            scaler.update()
            scheduler.step()
            running_loss += float(loss.item())

        avg_loss = running_loss / max(1, len(train_loader))
        if val_loader is not None and val_rows is not None:
            raw = predict_raw(model, val_loader, device)
            th = tune_obs_thresholds(val_rows, raw)
            m = compute_metrics(val_rows, decode_predictions(raw, th))
            mae_pen = m["mean_mae"] if m["mean_mae"] is not None else 0.3
            composite = (
                0.45 * m["intent_macro_f1"]
                + 0.35 * m["observed_macro_f1"]
                + 0.15 * m["advice_preference_accuracy"]
                - 0.10 * mae_pen
            )
            history.append(
                {
                    "epoch": epoch,
                    "loss": round(avg_loss, 4),
                    "val_intent_macro_f1": round(m["intent_macro_f1"], 4),
                    "val_observed_macro_f1": round(m["observed_macro_f1"], 4),
                    "val_pref_acc": round(m["advice_preference_accuracy"], 4),
                    "val_mean_mae": round(mae_pen, 4),
                    "composite": round(composite, 4),
                }
            )
            print(
                f"Epoch {epoch}/{epochs} loss={avg_loss:.4f} | "
                f"val_intent_f1={m['intent_macro_f1']:.3f} "
                f"val_obs_f1={m['observed_macro_f1']:.3f} "
                f"val_pref_acc={m['advice_preference_accuracy']:.3f} "
                f"val_mae={mae_pen:.3f}",
                flush=True,
            )
            if composite > best_score:
                best_score = composite
                best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}
                best_metrics = m
                best_thresholds = th
        else:
            print(f"Epoch {epoch}/{epochs} loss={avg_loss:.4f}", flush=True)

    if best_state is not None:
        model.load_state_dict(best_state)
        if val_loader is not None and val_rows is not None:
            raw_best = predict_raw(model, val_loader, device)
            preds_best = decode_predictions(raw_best, best_thresholds)
            fam_errs = defaultdict(list)
            for t, p in zip(val_rows, preds_best):
                t_obs = tuple(d for d in DIMS if t[d] is not None)
                p_obs = tuple(d for d in DIMS if p[d] is not None)
                if t_obs != p_obs or t["intent"] != p["intent"]:
                    fam_errs[t["family"]].append((t["id"], t["text"][:36], t_obs, p_obs, t["intent"], p["intent"]))
            if fam_errs:
                print("Val error summary (by dev family):", flush=True)
                for fam, items in sorted(fam_errs.items()):
                    ex = items[0]
                    print(f"  {fam} ({len(items)} err): e.g. {ex[0]} obs {ex[2]}->{ex[3]} intent {ex[4]}->{ex[5]} | {ex[1]}", flush=True)
    return model, tokenizer, {"best_val_metrics": best_metrics, "history": history}, best_thresholds


def export_onnx_and_benchmark(
    model: MultiTaskStateIntentEncoder,
    tokenizer,
    out_dir: Path,
    backbone: str,
    max_length: int,
    obs_thresholds: list[float],
    sample_texts: list[str],
) -> dict:
    import onnx
    import onnxruntime as ort
    from onnxruntime.quantization import QuantType, quant_utils, quantize_dynamic

    out_dir.mkdir(parents=True, exist_ok=True)
    model_cpu = model.to("cpu").eval()

    dummy = tokenizer(
        "最近工作压力有点大，我就想跟你说说。",
        truncation=True,
        max_length=max_length,
        padding="max_length",
        return_tensors="pt",
    )
    fp32_path = out_dir / "model_fp32.onnx"
    int8_path = out_dir / "model_int8.onnx"

    torch.onnx.export(
        model_cpu,
        (dummy["input_ids"], dummy["attention_mask"]),
        str(fp32_path),
        input_names=["input_ids", "attention_mask"],
        output_names=["intent_logits", "pref_logits", "obs_logits", "score_preds"],
        dynamic_axes={
            "input_ids": {0: "batch", 1: "seq"},
            "attention_mask": {0: "batch", 1: "seq"},
            "intent_logits": {0: "batch"},
            "pref_logits": {0: "batch"},
            "obs_logits": {0: "batch"},
            "score_preds": {0: "batch"},
        },
        opset_version=14,
        dynamo=False,
    )

    # In-memory shape inference + pure-Python external-data loading avoids Windows C++ UTF-8 path bugs
    def _in_memory_shape_infer(model_path: Path):
        p_model = Path(model_path)
        m = onnx.load_from_string(p_model.read_bytes())
        base = p_model.parent
        for t in m.graph.initializer:
            if t.data_location == onnx.TensorProto.EXTERNAL:
                info = {kv.key: kv.value for kv in t.external_data}
                ext_path = base / info["location"]
                offset = int(info.get("offset", 0))
                with ext_path.open("rb") as fh:
                    fh.seek(offset)
                    length = int(info.get("length", ext_path.stat().st_size - offset))
                    t.raw_data = fh.read(length)
                t.ClearField("external_data")
                t.data_location = onnx.TensorProto.DEFAULT
        m = onnx.shape_inference.infer_shapes(m)
        quant_utils.add_infer_metadata(m)
        return m

    orig_loader = quant_utils.load_model_with_shape_infer
    quant_utils.load_model_with_shape_infer = _in_memory_shape_infer
    try:
        # Also patch reference inside quantize module if imported directly
        import onnxruntime.quantization.quantize as _ort_q
        import onnxruntime.quantization.onnx_quantizer as _ort_oq

        if hasattr(_ort_q, "load_model_with_shape_infer"):
            _ort_q.load_model_with_shape_infer = _in_memory_shape_infer
        if hasattr(_ort_oq, "load_model_with_shape_infer"):
            _ort_oq.load_model_with_shape_infer = _in_memory_shape_infer
        quantize_dynamic(
            model_input=str(fp32_path),
            model_output=str(int8_path),
            weight_type=QuantType.QInt8,
            op_types_to_quantize=["MatMul", "Gemm"],
        )
    finally:
        quant_utils.load_model_with_shape_infer = orig_loader

    # Save vocab.txt for dependency-free runtime tokenization
    tokenizer.save_vocabulary(str(out_dir))
    vocab_path = out_dir / "vocab.txt"
    if not vocab_path.is_file():
        raise FileNotFoundError("vocab.txt not exported by tokenizer")

    # Benchmark CPU single-sample latency (real unpadded seq length <= max_length)
    bench_report = {}
    for variant, path in (("fp32", fp32_path), ("int8", int8_path)):
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        sess = ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])
        encoded = [
            tokenizer(t, truncation=True, max_length=max_length, return_tensors="np")
            for t in sample_texts
        ]
        # Warmup
        for enc in encoded[:10]:
            sess.run(
                None,
                {
                    "input_ids": enc["input_ids"].astype(np.int64),
                    "attention_mask": enc["attention_mask"].astype(np.int64),
                },
            )
        times_ms = []
        for enc in encoded:
            t0 = time.perf_counter()
            sess.run(
                None,
                {
                    "input_ids": enc["input_ids"].astype(np.int64),
                    "attention_mask": enc["attention_mask"].astype(np.int64),
                },
            )
            times_ms.append((time.perf_counter() - t0) * 1000.0)
        arr = np.array(times_ms)
        bench_report[variant] = {
            "size_mb": round(path.stat().st_size / (1024 * 1024), 2),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "mean_ms": round(float(arr.mean()), 2),
            "p50_ms": round(float(np.percentile(arr, 50)), 2),
            "p95_ms": round(float(np.percentile(arr, 95)), 2),
            "max_ms": round(float(arr.max()), 2),
        }

    meta = {
        "backbone": backbone,
        "max_length": max_length,
        "dims": list(DIMS),
        "intents": list(INTENTS),
        "advice_preferences": list(ADVICE_PREFS),
        "obs_thresholds": obs_thresholds,
        "onnx_benchmark_cpu_4threads": bench_report,
    }
    (out_dir / "model_config.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return meta


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backbone", default="hfl/chinese-roberta-wwm-ext")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--mode", choices=["dev_only", "dev_plus_aug"], default="dev_plus_aug")
    parser.add_argument("--epochs", type=int, default=6)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=3e-5)
    parser.add_argument("--max-length", type=int, default=128)
    parser.add_argument("--dev-weight", type=float, default=2.0)
    parser.add_argument("--seed", type=int, default=20261127)
    parser.add_argument("--final-refit", action="store_true")
    args = parser.parse_args()

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Using device: {device} | backbone={args.backbone} | mode={args.mode}", flush=True)

    dev_rows = load_jsonl(args.data_dir / "dev_adjudicated.jsonl")
    aug_rows = load_jsonl(args.data_dir / "train_aug.jsonl") if args.mode == "dev_plus_aug" else []

    train_dev, val_dev = split_dev_by_family(dev_rows, val_ratio=0.25, seed=args.seed)
    print(
        f"Dev split (family-isolated): train_dev={len(train_dev)}, val_dev={len(val_dev)}, aug={len(aug_rows)}",
        flush=True,
    )

    train_rows = [dict(r, sample_weight=args.dev_weight) for r in train_dev] + [
        dict(r, sample_weight=1.0) for r in aug_rows
    ]

    model, tokenizer, val_info, thresholds = train_once(
        backbone=args.backbone,
        train_rows=train_rows,
        val_rows=val_dev,
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        max_length=args.max_length,
        seed=args.seed,
        device=device,
    )

    if args.final_refit:
        # Pick best epoch count (at least 3 epochs for full convergence) from val history
        candidates = [x for x in val_info["history"] if x["epoch"] >= min(3, args.epochs)]
        best_ep = max(candidates or val_info["history"], key=lambda x: x["composite"])["epoch"]
        print(f"Final refit on full dev ({len(dev_rows)}) + aug ({len(aug_rows)}) for {best_ep} epochs...", flush=True)
        full_train = [dict(r, sample_weight=args.dev_weight) for r in dev_rows] + [
            dict(r, sample_weight=1.0) for r in aug_rows
        ]
        model, tokenizer, _, _ = train_once(
            backbone=args.backbone,
            train_rows=full_train,
            val_rows=None,
            epochs=best_ep,
            batch_size=args.batch_size,
            lr=args.lr,
            max_length=args.max_length,
            seed=args.seed + 100,
            device=device,
        )

    sample_texts = [r["text"] for r in dev_rows[:60]]
    export_meta = export_onnx_and_benchmark(
        model=model,
        tokenizer=tokenizer,
        out_dir=args.out_dir,
        backbone=args.backbone,
        max_length=args.max_length,
        obs_thresholds=thresholds,
        sample_texts=sample_texts,
    )
    summary = {
        "backbone": args.backbone,
        "mode": args.mode,
        "final_refit": args.final_refit,
        "obs_thresholds": thresholds,
        "val_info": val_info,
        "export_meta": export_meta,
    }
    (args.out_dir / "train_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("DONE! Export & CPU latency benchmark:")
    print(json.dumps(export_meta["onnx_benchmark_cpu_4threads"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
