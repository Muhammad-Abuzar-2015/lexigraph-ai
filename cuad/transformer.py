"""RoBERTa token tagger for CUAD: one pass over the text scores every token for all 41 categories.

The published CUAD baselines ask one question per category, so they read each contract 41 times. This model reads it
once and returns 41 independent probabilities per token, which is what makes it usable on a laptop CPU.

Optional: needs ``pip install -r requirements-train.txt`` (torch, tokenizers, safetensors). The application runs without it.
"""
from __future__ import annotations

import json
import math
import random
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from cuad.taxonomy import CATEGORIES

MAX_LEN = 512
BODY = MAX_LEN - 2
BOS, EOS, PAD = 0, 2, 1


class Layer(nn.Module):
    def __init__(self, dim: int, heads: int, drop: float):
        super().__init__()
        self.heads, self.drop = heads, drop
        self.qkv, self.out = nn.Linear(dim, 3 * dim), nn.Linear(dim, dim)
        self.norm1, self.norm2 = nn.LayerNorm(dim, eps=1e-5), nn.LayerNorm(dim, eps=1e-5)
        self.up, self.down = nn.Linear(dim, 4 * dim), nn.Linear(4 * dim, dim)

    def forward(self, x: torch.Tensor, mask: torch.Tensor | None) -> torch.Tensor:
        b, t, d = x.shape
        q, k, v = self.qkv(x).view(b, t, 3, self.heads, d // self.heads).permute(2, 0, 3, 1, 4)
        p = self.drop if self.training else 0.0  # none on the attention weights: that would disable the fast CPU kernel
        a = F.scaled_dot_product_attention(q, k, v, attn_mask=mask).transpose(1, 2).reshape(b, t, d)
        x = self.norm1(x + F.dropout(self.out(a), p))
        return self.norm2(x + F.dropout(self.down(F.gelu(self.up(x))), p))


class Tagger(nn.Module):
    """RoBERTa encoder with one linear layer giving a logit per category and token."""

    def __init__(self, labels: int = len(CATEGORIES), dim: int = 768, layers: int = 12, heads: int = 12, vocab: int = 50265, drop: float = 0.1):
        super().__init__()
        self.words, self.positions = nn.Embedding(vocab, dim), nn.Embedding(514, dim)
        self.token_type = nn.Parameter(torch.zeros(1, dim))
        self.norm, self.drop = nn.LayerNorm(dim, eps=1e-5), drop
        self.layers = nn.ModuleList(Layer(dim, heads, drop) for _ in range(layers))
        self.head = nn.Linear(dim, labels)

    def encode(self, ids: torch.Tensor) -> torch.Tensor:
        pos = torch.arange(2, 2 + ids.shape[1], device=ids.device)
        x = self.norm(self.words(ids) + self.positions(pos) + self.token_type)
        x = F.dropout(x, self.drop if self.training else 0.0)
        keep = ids != PAD
        mask = None if bool(keep.all()) else keep[:, None, None, :]
        for layer in self.layers:
            x = layer(x, mask)
        return x

    def forward(self, ids: torch.Tensor) -> torch.Tensor:
        return self.head(self.encode(ids))


# ------------------------------------------------------------------------------- pretrained weights
def _rename_spacy(sd: dict) -> dict:
    out = {}
    e = "curated_encoder.embeddings.inner."
    out["words.weight"] = sd[e + "word_embeddings.weight"]
    out["positions.weight"] = sd[e + "position_embeddings.weight"]
    out["token_type"] = sd[e + "token_type_embeddings.weight"]
    names = {"mha.input": "qkv", "mha.output": "out", "attn_output_layernorm": "norm1", "ffn.intermediate": "up", "ffn.output": "down", "ffn_output_layernorm": "norm2"}
    for w in ("weight", "bias"):
        out[f"norm.{w}"] = sd[e + f"layer_norm.{w}"]
        for i in range(12):
            for a, b in names.items():
                out[f"layers.{i}.{b}.{w}"] = sd[f"curated_encoder.layers.{i}.{a}.{w}"]
    return out


def _rename_hf(sd: dict) -> dict:
    sd = {k.removeprefix("roberta."): v for k, v in sd.items()}
    out = {"words.weight": sd["embeddings.word_embeddings.weight"], "positions.weight": sd["embeddings.position_embeddings.weight"],
           "token_type": sd["embeddings.token_type_embeddings.weight"]}
    names = {"attention.output.dense": "out", "attention.output.LayerNorm": "norm1", "intermediate.dense": "up", "output.dense": "down", "output.LayerNorm": "norm2"}
    for w in ("weight", "bias"):
        out[f"norm.{w}"] = sd[f"embeddings.LayerNorm.{w}"]
        for i in range(12):
            p = f"encoder.layer.{i}."
            out[f"layers.{i}.qkv.{w}"] = torch.cat([sd[f"{p}attention.self.{n}.{w}"] for n in ("query", "key", "value")])
            for a, b in names.items():
                out[f"layers.{i}.{b}.{w}"] = sd[f"{p}{a}.{w}"]
    return out


def load_encoder(model: Tagger, source: Path) -> str:
    """``source`` is either a Hugging Face ``roberta-base`` folder or spaCy's ``en_core_web_trf`` package folder."""
    if (source / "model.safetensors").exists():
        from safetensors.torch import load_file

        sd, name = _rename_hf(load_file(str(source / "model.safetensors"))), "roberta-base (Hugging Face)"
    else:
        import io

        import msgpack

        outer = msgpack.unpackb(next(source.rglob("transformer/model")).read_bytes(), raw=False, strict_map_key=False)
        inner = msgpack.unpackb(outer["shims"][6][0], raw=False, strict_map_key=False)
        sd = _rename_spacy(torch.load(io.BytesIO(inner["state"]), weights_only=True, map_location="cpu"))
        name = "roberta-base as shipped in spaCy en_core_web_trf 3.7.3 (MIT), already tuned by its authors for tagging, parsing and NER"
    missing, unexpected = model.load_state_dict(sd, strict=False)
    if unexpected or set(missing) != {"head.weight", "head.bias"}:
        raise RuntimeError(f"encoder weights do not fit: missing={missing[:4]} unexpected={unexpected[:4]}")
    return name


def build_tokenizer(source: Path):
    from tokenizers import Tokenizer, decoders, models, pre_tokenizers

    if (source / "tokenizer.json").exists():
        tok = Tokenizer.from_file(str(source / "tokenizer.json"))
        tok.no_padding()
        tok.no_truncation()
        return tok
    import msgpack

    outer = msgpack.unpackb(next(source.rglob("transformer/model")).read_bytes(), raw=False, strict_map_key=False)
    bpe = msgpack.unpackb(outer["attrs"][3]["byte_bpe_processor"], raw=False, strict_map_key=False)
    tok = Tokenizer(models.BPE(vocab=bpe["vocab"], merges=[tuple(m) for m in bpe["merges"]]))
    tok.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False, trim_offsets=True)
    tok.decoder = decoders.ByteLevel()
    return tok


# ----------------------------------------------------------------------------------------- windows
def encode(tok, text: str) -> tuple[np.ndarray, np.ndarray]:
    enc = tok.encode(text, add_special_tokens=False)
    return np.asarray(enc.ids, dtype=np.int32), np.asarray(enc.offsets, dtype=np.int32).reshape(-1, 2)


def token_labels(offsets: np.ndarray, annotations) -> list[tuple[int, int, int]]:
    """(category index, first token, last token + 1) for each annotation."""
    out = []
    for a in annotations:
        s = int(np.searchsorted(offsets[:, 1], a.start, side="right"))
        e = int(np.searchsorted(offsets[:, 0], a.end, side="left"))
        if e > s:
            out.append((CATEGORIES.index(a.category), s, e))
    return out


def predict_tokens(model: Tagger, ids: np.ndarray, stride: int = 384, batch: int = 8) -> np.ndarray:
    """Probability per token and category. Overlapping windows are merged by keeping, for each token, the window in which it is most central."""
    n = len(ids)
    if n == 0:
        return np.zeros((0, len(CATEGORIES)), dtype=np.float32)
    starts = list(range(0, max(1, n - BODY + stride), stride)) if n > BODY else [0]
    probs, best = np.zeros((n, len(CATEGORIES)), dtype=np.float32), np.full(n, -1.0)
    model.eval()
    with torch.inference_mode(), torch.autocast("cpu", torch.bfloat16):
        for i in range(0, len(starts), batch):
            part = starts[i:i + batch]
            longest = max(min(BODY, n - s) for s in part)
            x = torch.full((len(part), longest + 2), PAD)
            for j, s in enumerate(part):
                w = ids[s:s + BODY]
                x[j, 0], x[j, 1:len(w) + 1], x[j, len(w) + 1] = BOS, torch.from_numpy(w.astype(np.int64)), EOS
            y = model(x).float().sigmoid().numpy()
            for j, s in enumerate(part):
                m = min(BODY, n - s)
                pos = np.arange(m)
                left = pos if s else np.full(m, BODY)
                right = (m - 1 - pos) if s + m < n else np.full(m, BODY)
                central = np.minimum(left, right).astype(float)
                take = central > best[s:s + m]
                idx = np.nonzero(take)[0]
                probs[s + idx] = y[j, 1 + idx]
                best[s + idx] = central[idx]
    return probs


# ---------------------------------------------------------------------------------------- training
def train(train_docs: list, out: Path, base: Path, epochs: int = 2, batch: int = 8, lr: float = 5e-5, head_lr: float = 5e-3,
          empty_keep: float = 0.5, seed: int = 13, save_every: int = 200, log=print) -> dict:
    """Fine-tune on ``(ids, offsets, labels)`` documents. Resumes from ``out/state.pt`` if it exists."""
    torch.manual_seed(seed)
    out.mkdir(parents=True, exist_ok=True)
    model = Tagger()
    base_name = load_encoder(model, base)
    nn.init.normal_(model.head.weight, std=0.02)
    model.words.weight.requires_grad_(False)  # a third of all parameters, and the vocabulary is already well trained
    nn.init.constant_(model.head.bias, -5.0)  # start from "almost nothing is annotated"

    def windows(epoch: int) -> list[tuple[int, int]]:
        rng, w = random.Random(seed * 1000 + epoch), []
        for d, (ids, _, labels) in enumerate(train_docs):
            first = -rng.randrange(0, BODY // 2) if len(ids) > BODY else 0
            for s in range(first, len(ids), BODY - 60):
                a, b = max(0, s), min(len(ids), s + BODY)
                if b - a < 16:
                    continue
                if any(x < b and y > a for _, x, y in labels) or rng.random() < empty_keep:
                    w.append((d, a))
        rng.shuffle(w)
        # similar lengths together, so little is wasted on padding
        return w

    plan = [windows(e) for e in range(epochs)]
    total = sum(math.ceil(len(p) / batch) for p in plan)
    decay = [p for n, p in model.named_parameters() if p.requires_grad and p.ndim > 1 and not n.startswith("head")]
    plain = [p for n, p in model.named_parameters() if p.ndim <= 1 and not n.startswith("head")]
    opt = torch.optim.AdamW([{"params": decay, "lr": lr, "weight_decay": 0.01}, {"params": plain, "lr": lr, "weight_decay": 0.0},
                             {"params": list(model.head.parameters()), "lr": head_lr, "weight_decay": 0.0}], fused=True)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / (0.04 * total)) * max(0.03, 1 - s / total))
    history, done, spent = [], 0, 0.0
    ck = out / "state.pt"
    if ck.exists():
        st = torch.load(ck, weights_only=False)  # our own file
        model.load_state_dict(st["model"]), opt.load_state_dict(st["opt"]), sched.load_state_dict(st["sched"])
        history, done, spent = st["history"], st["step"], st["spent"]
        log(f"resuming at step {done}/{total}")
    started, step, run, seen = time.time(), 0, 0.0, 0
    for e, p in enumerate(plan):
        for i in range(0, len(p), batch):
            step += 1
            if step <= done:
                continue
            part = p[i:i + batch]
            longest = max(min(BODY, len(train_docs[d][0]) - s) for d, s in part)
            x = torch.full((len(part), longest + 2), PAD)
            y, live = torch.zeros(len(part), longest + 2, len(CATEGORIES)), torch.zeros(len(part), longest + 2)
            for j, (d, s) in enumerate(part):
                ids, _, labels = train_docs[d]
                w = ids[s:s + BODY]
                x[j, 0], x[j, 1:len(w) + 1], x[j, len(w) + 1] = BOS, torch.from_numpy(w.astype(np.int64)), EOS
                live[j, 1:len(w) + 1] = 1
                for c, a, b in labels:
                    a, b = max(a, s), min(b, s + len(w))
                    if b > a:
                        y[j, 1 + a - s:1 + b - s, c] = 1
            model.train()
            with torch.autocast("cpu", torch.bfloat16):
                z = model(x)
            loss = (F.binary_cross_entropy_with_logits(z.float(), y, reduction="none").sum(-1) * live).sum() / live.sum()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step(), sched.step(), opt.zero_grad(set_to_none=True)
            run, seen = run + loss.item(), seen + 1
            if step % 25 == 0:
                mins = (spent + time.time() - started) / 60
                history.append({"step": step, "epoch": round(e + i / len(p), 3), "loss": round(run / seen, 4), "minutes": round(mins, 1)})
                log(f"step {step}/{total}  loss {run / seen:.4f}  {mins:.0f} min")
                run, seen = 0.0, 0
            if step % save_every == 0 or step == total:
                torch.save({"model": model.state_dict(), "opt": opt.state_dict(), "sched": sched.state_dict(), "history": history, "step": step,
                            "spent": spent + time.time() - started}, ck)
    meta = {"model": "cuad-roberta", "base": base_name, "categories": CATEGORIES, "windows": [len(p) for p in plan], "steps": total,
            "hyperparameters": {"epochs": epochs, "batch": batch, "lr": lr, "head_lr": head_lr, "empty_windows_kept": empty_keep, "seed": seed, "max_tokens": MAX_LEN},
            "minutes": round((spent + time.time() - started) / 60, 1), "history": history}
    (out / "training.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    save(model, out)
    build_tokenizer(base).save(str(out / "tokenizer.json"))
    return meta


def save(model: Tagger, out: Path) -> None:
    from safetensors.torch import save_file

    save_file({k: v.to(torch.float16).contiguous().clone() for k, v in model.state_dict().items()}, str(out / "tagger.safetensors"))


def load(folder: Path) -> tuple[Tagger, object]:
    from safetensors.torch import load_file
    from tokenizers import Tokenizer

    model = Tagger()
    model.load_state_dict({k: v.float() for k, v in load_file(str(folder / "tagger.safetensors")).items()})
    return model.eval(), Tokenizer.from_file(str(folder / "tokenizer.json"))
