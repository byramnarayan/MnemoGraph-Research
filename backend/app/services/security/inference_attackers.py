"""
Attacker models for the inference-channel audit (C3). Each attacker is evaluated with grouped
k-fold cross-validation and returns, per target, whether it predicted the hidden value correctly
and whether the majority-class prior (fit on the same training fold) did.

  tfidf_lr   : TF-IDF (1-2 grams) + logistic regression over the serialized clearance view
  fieldwise_lr: TF-IDF + logistic regression where every word is prefixed with the evidence field it
               came from (so a template in one field is not diluted by long neighbour text)
  keys_gb    : gradient boosting over which kinds of evidence are visible (structure / existence)
  bert       : DistilBERT fine-tuned on the serialized view (text attacker)
  rgcn       : 2-layer relational GCN over the visible graph, bge-small node features (graph attacker)
  fusion     : late fusion (mean of bert and rgcn class probabilities)
"""
from __future__ import annotations

import collections
import random
from typing import Any

import numpy as np

CLASSES_KEY = "classes"


def _folds(groups: list[str], k: int = 5, seed: int = 0):
    from sklearn.model_selection import GroupKFold
    idx = np.arange(len(groups))
    uniq = sorted(set(groups))
    rnd = random.Random(seed)
    rnd.shuffle(uniq)
    remap = {g: i for i, g in enumerate(uniq)}
    g = np.array([remap[x] for x in groups])
    return list(GroupKFold(n_splits=min(k, len(uniq))).split(idx, groups=g))


def _prior_correct(y: np.ndarray, folds) -> np.ndarray:
    out = np.zeros(len(y), dtype=int)
    for tr, te in folds:
        maj = collections.Counter(y[tr]).most_common(1)[0][0]
        out[te] = (y[te] == maj)
    return out


def run_sklearn(kind: str, texts: list[str], keys: list[list[str]], y: list[str], groups: list[str], seed: int = 0):
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.feature_extraction.text import CountVectorizer, TfidfVectorizer
    from sklearn.linear_model import LogisticRegression

    y = np.array(y)
    folds = _folds(groups, seed=seed)
    correct = np.zeros(len(y), dtype=int)
    probs = np.zeros((len(y), len(set(y))))
    classes = sorted(set(y))
    for tr, te in folds:
        if len(set(y[tr])) < 2:
            correct[te] = (y[te] == y[tr][0])
            continue
        if kind in ("tfidf_lr", "fieldwise_lr"):
            vec = TfidfVectorizer(ngram_range=(1, 2) if kind == "tfidf_lr" else (1, 1), min_df=1, sublinear_tf=True,
                                  token_pattern=r"(?u)\b\w\w+\b" if kind == "tfidf_lr" else r"\S+")
            Xtr = vec.fit_transform([texts[i] for i in tr]); Xte = vec.transform([texts[i] for i in te])
            m = LogisticRegression(C=4.0, max_iter=3000)
        else:
            vec = CountVectorizer(tokenizer=lambda s: s.split("\t"), lowercase=False, token_pattern=None)
            Xtr = vec.fit_transform(["\t".join(keys[i]) for i in tr]).toarray()
            Xte = vec.transform(["\t".join(keys[i]) for i in te]).toarray()
            m = HistGradientBoostingClassifier(max_iter=60, learning_rate=0.1, min_samples_leaf=3, random_state=seed)
        m.fit(Xtr, y[tr])
        pred = m.predict(Xte)
        correct[te] = (pred == y[te])
        p = m.predict_proba(Xte)
        for j, c in enumerate(m.classes_):
            probs[te, classes.index(c)] = p[:, j]
    return correct, _prior_correct(y, folds), probs


def run_bert(texts: list[str], y: list[str], groups: list[str], model_name: str = "distilbert-base-uncased",
             epochs: int = 4, max_len: int = 192, lr: float = 4e-5, seed: int = 0):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    torch.manual_seed(seed); random.seed(seed); np.random.seed(seed)
    torch.set_num_threads(4)
    y = np.array(y); classes = sorted(set(y)); yi = np.array([classes.index(c) for c in y])
    folds = _folds(groups, seed=seed)
    tok = AutoTokenizer.from_pretrained(model_name)
    enc = tok(texts, truncation=True, max_length=max_len, padding="max_length", return_tensors="pt")
    correct = np.zeros(len(y), dtype=int); probs = np.zeros((len(y), len(classes)))
    for tr, te in folds:
        model = AutoModelForSequenceClassification.from_pretrained(model_name, num_labels=len(classes))
        opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=0.01)
        model.train()
        for _ in range(epochs):
            perm = np.random.permutation(tr)
            for b in range(0, len(perm), 8):
                ix = perm[b:b + 8]
                out = model(input_ids=enc["input_ids"][ix], attention_mask=enc["attention_mask"][ix],
                            labels=torch.tensor(yi[ix]))
                out.loss.backward(); opt.step(); opt.zero_grad()
        model.eval()
        with torch.no_grad():
            lg = model(input_ids=enc["input_ids"][te], attention_mask=enc["attention_mask"][te]).logits
        p = torch.softmax(lg, -1).numpy()
        probs[te] = p
        correct[te] = (p.argmax(1) == yi[te])
    return correct, _prior_correct(y, folds), probs


class _RGCN:
    """Minimal relational GCN (Schlichtkrull et al. 2018) with basis decomposition, in plain torch."""

    def __init__(self, n_rel: int, d_in: int, d_h: int, n_out: int, n_bases: int = 4):
        import torch
        nn = torch.nn
        self.torch = torch
        self.mod = nn.ModuleDict({
            "b1": nn.Linear(d_in, d_h * n_bases, bias=False), "c1": nn.Linear(n_rel, n_bases, bias=False),
            "s1": nn.Linear(d_in, d_h),
            "b2": nn.Linear(d_h, d_h * n_bases, bias=False), "c2": nn.Linear(n_rel, n_bases, bias=False),
            "s2": nn.Linear(d_h, d_h),
            "out": nn.Linear(d_h, n_out), "drop": nn.Dropout(0.3)})
        self.n_rel, self.d_h, self.nb = n_rel, d_h, n_bases

    def layer(self, x, src, dst, rel, norm, b, c, s):
        t = self.torch
        n = x.shape[0]
        xb = b(x).view(n, self.nb, self.d_h)                       # per-basis transforms
        coef = c.weight.t()[rel]                                    # (E, nb)
        msg = (xb[src] * coef.unsqueeze(-1)).sum(1) * norm.unsqueeze(-1)
        agg = t.zeros(n, self.d_h).index_add_(0, dst, msg)
        return agg + s(x)

    def forward(self, x, src, dst, rel, norm):
        m = self.mod
        h = self.torch.relu(self.layer(x, src, dst, rel, norm, m["b1"], m["c1"], m["s1"]))
        h = m["drop"](h)
        h = self.torch.relu(self.layer(h, src, dst, rel, norm, m["b2"], m["c2"], m["s2"]))
        return m["out"](m["drop"](h))


def run_rgcn(node_ids: list[str], feats: np.ndarray, edges: list[tuple[int, str, int]], target_idx: list[int],
             y: list[str], groups: list[str], epochs: int = 200, seed: int = 0):
    import torch
    torch.manual_seed(seed); np.random.seed(seed)
    y = np.array(y); classes = sorted(set(y)); yi = np.array([classes.index(c) for c in y])
    rels = sorted({r for _, r, _ in edges})
    rid = {r: i for i, r in enumerate(rels)}
    src, dst, rel = [], [], []
    for s, r, d in edges:                      # both directions, separate relation types
        src += [s, d]; dst += [d, s]; rel += [2 * rid[r], 2 * rid[r] + 1]
    n_rel = max(1, 2 * len(rels))
    src_t, dst_t, rel_t = (torch.tensor(v, dtype=torch.long) for v in (src, dst, rel))
    deg = collections.Counter(zip(dst, rel))
    norm = torch.tensor([1.0 / deg[(d, r)] for d, r in zip(dst, rel)], dtype=torch.float) if src else torch.zeros(0)
    x = torch.tensor(feats, dtype=torch.float)
    tix = np.array(target_idx)
    folds = _folds(groups, seed=seed)
    correct = np.zeros(len(y), dtype=int); probs = np.zeros((len(y), len(classes)))
    for tr, te in folds:
        net = _RGCN(n_rel, x.shape[1], 64, len(classes))
        opt = torch.optim.Adam(net.mod.parameters(), lr=0.01, weight_decay=5e-4)
        ytr = torch.tensor(yi[tr])
        for _ in range(epochs):
            net.mod.train()
            out = net.forward(x, src_t, dst_t, rel_t, norm)
            loss = torch.nn.functional.cross_entropy(out[tix[tr]], ytr)
            opt.zero_grad(); loss.backward(); opt.step()
        net.mod.eval()
        with torch.no_grad():
            p = torch.softmax(net.forward(x, src_t, dst_t, rel_t, norm)[tix[te]], -1).numpy()
        probs[te] = p
        correct[te] = (p.argmax(1) == yi[te])
    return correct, _prior_correct(y, folds), probs


def fuse(probs_list: list[np.ndarray], y: list[str]):
    classes = sorted(set(y))
    p = np.mean(probs_list, axis=0)
    yi = np.array([classes.index(c) for c in y])
    return (p.argmax(1) == yi).astype(int)
