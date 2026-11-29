"""Builds a tiny stand-in X-ray model for tests: synthetic 'lung' pictures, a small CNN trained for a few seconds, exported to ONNX with the same
config format as a real model (224 px, 3 channels, per-image normalisation, logits). It tests the plumbing, not medicine."""
import io, json
from pathlib import Path
import numpy as np


def make_picture(rng, tb, size=256, bright=0.0, source=0):
    y, x = np.mgrid[0:size, 0:size] / size
    a = np.full((size, size), .55 + bright, "float32")
    for cx in (.32, .68):
        a -= .35 * np.exp(-(((x - cx) / .13) ** 2 + ((y - .5) / .30) ** 2))
    if tb:
        px, py = rng.uniform(.2, .8), rng.uniform(.3, .5); a += .5 * np.exp(-(((x - px) / .07) ** 2 + ((y - py) / .07) ** 2))
    a += rng.normal(0, .03, a.shape).astype("float32")
    if source == 1: a[:6, :] = 1.0          # a border mark that only one "hospital" has
    return np.clip(a, 0, 1)


def to_png(a):
    from PIL import Image
    b = io.BytesIO(); Image.fromarray((a * 255).astype("uint8")).save(b, "PNG"); return b.getvalue()


def build(dirpath, thr=(0.5, 0.5), seed=0):
    import torch, torch.nn as nn
    dirpath = Path(dirpath); dirpath.mkdir(parents=True, exist_ok=True); rng = np.random.default_rng(seed); torch.manual_seed(seed)
    def prep(a):
        from PIL import Image
        g = np.asarray(Image.fromarray((a * 255).astype("uint8")).resize((224, 224)), "float32") / 255; g = (g - g.mean()) / (g.std() + 1e-6); return np.repeat(g[None], 3, 0)
    X, y = [], []
    for i in range(240): t = i % 2; X.append(prep(make_picture(rng, t))); y.append(t)
    X, y = torch.tensor(np.array(X)), torch.tensor(y, dtype=torch.float32)
    net = nn.Sequential(nn.Conv2d(3, 8, 7, 4), nn.ReLU(), nn.Conv2d(8, 16, 5, 2), nn.ReLU(), nn.AdaptiveMaxPool2d(1), nn.Flatten(), nn.Linear(16, 1))
    opt = torch.optim.Adam(net.parameters(), 3e-3)
    for _ in range(120):
        idx = torch.randint(0, len(X), (48,)); loss = nn.functional.binary_cross_entropy_with_logits(net(X[idx]).squeeze(1), y[idx]); opt.zero_grad(); loss.backward(); opt.step()
    net.eval(); torch.onnx.export(net, torch.zeros(1, 3, 224, 224), str(dirpath / "xray_model.onnx"), input_names=["x"], output_names=["y"], dynamo=False, opset_version=13)
    json.dump(dict(size=224, channels=3, mean=.5, std=.25, per_image_norm=True, logits=True, thr_low=thr[0], thr_high=thr[1]), open(dirpath / "xray_config.json", "w"))
    return dirpath
