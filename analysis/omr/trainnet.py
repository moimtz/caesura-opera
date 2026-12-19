"""Train the symbol finder: a small U-Net from a staff strip (10 px a space) to one map per class of symbol centres
(heads, accidentals, rests, dots, flags, tremolo strokes, tuplet numbers: `gentrain.CLASSES`). On the GPU when there is
one. Usage: trainnet.py <strips prefix> <out prefix> <minutes> [start from .pt]

Windows are drawn balanced: most are placed on a mark of a class chosen at random, so that rare classes (breves, tremolos,
whole rests) are seen as often as black heads; the loss of each class is weighed by its own count of centres."""

import json
import math
import queue
import sys
import threading
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

H, W, SIGMA = 180, 320, 1.3
WIDTH = 16  # channels of the first block
BATCH = 8  # windows a step: more does not fit well in a 2 GB GPU


def block(a, b):
    return nn.Sequential(
        nn.Conv2d(a, b, 3, padding=1),
        nn.BatchNorm2d(b),
        nn.ReLU(inplace=True),
        nn.Conv2d(b, b, 3, padding=1),
        nn.BatchNorm2d(b),
        nn.ReLU(inplace=True),
    )


class Net(nn.Module):
    def __init__(self, out: int, w: int = WIDTH):
        super().__init__()
        self.e1, self.e2, self.e3, self.e4 = block(1, w), block(w, 2 * w), block(2 * w, 4 * w), block(4 * w, 6 * w)
        self.d3, self.d2, self.d1 = block(10 * w, 4 * w), block(6 * w, 2 * w), block(3 * w, w)
        self.out = nn.Conv2d(w, out, 1)

    def forward(self, x):
        a = self.e1(x)
        b = self.e2(F.max_pool2d(a, 2))
        c = self.e3(F.max_pool2d(b, 2))
        d = self.e4(F.max_pool2d(c, 2))
        u = self.d3(torch.cat([F.interpolate(d, size=c.shape[2:]), c], 1))
        u = self.d2(torch.cat([F.interpolate(u, size=b.shape[2:]), b], 1))
        u = self.d1(torch.cat([F.interpolate(u, size=a.shape[2:]), a], 1))
        return self.out(u)


def heat(pts, x0, out):
    """The target maps of a window: a small Gaussian at each centre, 1 at the centre's own pixel."""
    t = np.zeros((out, H, W), np.float32)
    yy, xx = np.mgrid[0:H, 0:W]
    for x, y, k in pts:
        x = x - x0
        if -4 <= x < W + 4:
            a, b, c, d = max(0, int(y) - 5), min(H, int(y) + 6), max(0, int(x) - 5), min(W, int(x) + 6)
            if a < b and c < d:
                g = np.exp(-((xx[a:b, c:d] - x) ** 2 + (yy[a:b, c:d] - y) ** 2) / (2 * SIGMA**2))
                t[int(k), a:b, c:d] = np.maximum(t[int(k), a:b, c:d], g)
                cy, cx = int(round(y)), int(round(x))
                if 0 <= cy < H and 0 <= cx < W:
                    t[int(k), cy, cx] = 1.0
    return t


class Data:
    def __init__(self, prefix: str):
        p = Path(prefix)
        self.pixels = np.load(p.with_suffix(".npy"), mmap_mode="r")  # read from disk as needed
        self.marks = np.load(p.with_suffix(".marks.npy"))
        meta = json.loads(p.with_suffix(".json").read_text())
        self.classes = meta["classes"]
        self.strips = meta["strips"]
        self.starts = np.array([s["at"] for s in self.strips])
        self.by_class = [np.nonzero(self.marks[:, 2] == c)[0] for c in range(len(self.classes))]
        self.present = [c for c, idx in enumerate(self.by_class) if len(idx)]

    def window(self, rng):
        """A window of one strip: on a mark of a random class, or anywhere."""
        if rng.random() < 0.75:
            c = self.present[rng.integers(len(self.present))]
            m = self.marks[self.by_class[c][rng.integers(len(self.by_class[c]))]]
            s = self.strips[int(np.searchsorted(self.starts, m[0], side="right")) - 1]
            local = m[0] - s["at"]
            x0 = int(local - rng.integers(16, W - 16))
        else:
            s = self.strips[rng.integers(len(self.strips))]
            x0 = int(rng.integers(-40, max(1, s["width"] - W + 40)))
        x0 = max(0, min(x0, max(0, s["width"] - W)))
        piece = np.zeros((H, W), np.float32)
        part = self.pixels[:, s["at"] + x0 : s["at"] + min(s["width"], x0 + W)] / 255.0
        piece[:, : part.shape[1]] = part
        pts = self.marks[s["first"] : s["first"] + s["count"]].copy()
        pts[:, 0] -= s["at"]
        shift = int(rng.integers(-3, 4))  # a staff placed a little off
        piece = np.roll(piece, shift, axis=0)
        pts[:, 1] += shift
        return piece, heat(pts, x0, len(self.classes))

    def batch(self, n, rng):
        xs, ts = zip(*(self.window(rng) for _ in range(n)))
        return torch.from_numpy(np.stack(xs)[:, None]), torch.from_numpy(np.stack(ts))


def focal(logits, target):
    """Focal loss on centres (as CenterNet). The centres of each class in the batch are weighed by their own count, so
    that a rare class counts as much as black heads; the background is weighed by the count of all centres."""
    p = torch.sigmoid(logits).clamp(1e-4, 1 - 1e-4)
    pos = target.eq(1).float()
    count = pos.sum(dim=(0, 2, 3))
    hit = -(pos * (1 - p) ** 2 * torch.log(p)).sum(dim=(0, 2, 3))
    miss = -((1 - pos) * (1 - target) ** 4 * p**2 * torch.log(1 - p)).sum()
    present = count > 0
    hits = (hit[present] / count[present]).mean() if present.any() else hit.sum()
    return hits + miss / count.sum().clamp(min=1)


def export(net, out: str, classes: int):
    net = net.cpu().eval()
    torch.onnx.export(
        net,
        torch.zeros(1, 1, H, W),
        out,
        input_names=["strip"],
        output_names=["heads"],
        dynamic_axes={"strip": {3: "width"}, "heads": {3: "width"}},
        opset_version=18,
        external_data=False,
    )


if __name__ == "__main__":
    device = "cuda" if torch.cuda.is_available() else "cpu"
    data = Data(sys.argv[1])
    out = len(data.classes)
    rng = np.random.default_rng(0)
    torch.manual_seed(0)
    net = Net(out)
    with torch.no_grad():
        net.out.bias.fill_(-4.6)  # centres are rare: start every map near 1 %, as CenterNet does
    if len(sys.argv) > 4:  # start from another model's weights; its first classes are the first ones here
        state = torch.load(sys.argv[4], map_location="cpu")
        own = net.state_dict()
        net.load_state_dict({k: v for k, v in state.items() if k in own and own[k].shape == v.shape}, strict=False)
        with torch.no_grad():
            n = state["out.bias"].shape[0]
            if n < out and state["out.weight"].shape[1:] == net.out.weight.shape[1:]:
                net.out.weight[:n] = state["out.weight"]
                net.out.bias[:n] = state["out.bias"]
    net.to(device)
    torch.backends.cudnn.benchmark = True
    batches = queue.Queue(maxsize=4)  # windows are cut in a thread while the GPU works

    def cut():
        while True:
            batches.put(data.batch(BATCH, rng))

    threading.Thread(target=cut, daemon=True).start()
    opt = torch.optim.AdamW(net.parameters(), 2e-3, weight_decay=1e-4)
    print("device", device, "parameters", sum(p.numel() for p in net.parameters()), "classes", out, flush=True)
    end = time.time() + 60 * float(sys.argv[3])
    step, start, avg = 0, time.time(), None
    while time.time() < end:
        frac = (time.time() - start) / (end - start)
        for g in opt.param_groups:
            g["lr"] = 2e-3 * (0.5 * (1 + math.cos(math.pi * min(1, frac))) * 0.95 + 0.05)
        x, t = batches.get()
        loss = focal(net(x.to(device)), t.to(device))
        opt.zero_grad()
        loss.backward()
        opt.step()
        step += 1
        avg = loss.item() if avg is None else 0.98 * avg + 0.02 * loss.item()
        if step % 200 == 0:
            print(f"step {step} loss {avg:.3f} {(time.time() - start) / step:.3f}s/step", flush=True)
            torch.save(net.state_dict(), sys.argv[2] + ".pt")
    torch.save(net.state_dict(), sys.argv[2] + ".pt")
    export(net, sys.argv[2] + ".onnx", out)
    print("done", step)
