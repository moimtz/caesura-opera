"""Train the head finder: a small U-Net from a staff strip (10 px a space) to three maps of head centres.
Usage: trainnet.py <strips.npz> <out prefix> <minutes>"""

import math
import sys
import time

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

torch.set_num_threads(8)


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
    def __init__(self, w=16):
        super().__init__()
        self.e1, self.e2, self.e3, self.e4 = block(1, w), block(w, 2 * w), block(2 * w, 4 * w), block(4 * w, 6 * w)
        self.d3, self.d2, self.d1 = block(10 * w, 4 * w), block(6 * w, 2 * w), block(3 * w, w)
        self.out = nn.Conv2d(w, OUT, 1)

    def forward(self, x):
        a = self.e1(x)
        b = self.e2(F.max_pool2d(a, 2))
        c = self.e3(F.max_pool2d(b, 2))
        d = self.e4(F.max_pool2d(c, 2))
        u = self.d3(torch.cat([F.interpolate(d, size=c.shape[2:]), c], 1))
        u = self.d2(torch.cat([F.interpolate(u, size=b.shape[2:]), b], 1))
        u = self.d1(torch.cat([F.interpolate(u, size=a.shape[2:]), a], 1))
        return self.out(u)


H, W, SIGMA = 180, 320, 1.3
OUT = 6  # black, hollow and whole heads; sharps, flats and naturals


def heat(pts, x0, width):
    t = np.zeros((OUT, H, width), np.float32)
    yy, xx = np.mgrid[0:H, 0:width]
    for x, y, k in pts:
        x = x - x0
        if -4 <= x < width + 4:
            a, b, c, d = max(0, int(y) - 5), min(H, int(y) + 6), max(0, int(x) - 5), min(width, int(x) + 6)
            if a < b and c < d:
                g = np.exp(-((xx[a:b, c:d] - x) ** 2 + (yy[a:b, c:d] - y) ** 2) / (2 * SIGMA**2))
                t[int(k), a:b, c:d] = np.maximum(t[int(k), a:b, c:d], g)
                cy, cx = int(round(y)), int(round(x))
                if 0 <= cy < H and 0 <= cx < width:
                    t[int(k), cy, cx] = 1.0  # the centre's own pixel
    return t


def batch(data, n, rng):
    xs, ts = [], []
    for _ in range(n):
        i = rng.integers(data["n"])
        img, pts = data[f"x{i}"], data[f"y{i}"]
        x0 = int(rng.integers(0, max(1, img.shape[1] - W)))
        piece = np.zeros((H, W), np.float32)
        part = img[:, x0 : x0 + W] / 255.0
        piece[:, : part.shape[1]] = part
        shift = int(rng.integers(-3, 4))  # a staff placed a little off
        piece = np.roll(piece, shift, axis=0)
        p = pts.copy()
        p[:, 1] += shift
        xs.append(piece[None])
        ts.append(heat(p, x0, W))
    return torch.from_numpy(np.stack(xs)), torch.from_numpy(np.stack(ts))


def focal(logits, target):
    p = torch.sigmoid(logits).clamp(1e-4, 1 - 1e-4)
    pos = target.eq(1).float()
    neg = 1 - pos
    loss = -(pos * (1 - p) ** 2 * torch.log(p) + neg * (1 - target) ** 4 * p**2 * torch.log(1 - p)).sum()
    return loss / pos.sum().clamp(min=1)


if __name__ == "__main__":
    raw = np.load(sys.argv[1])
    data = {k: raw[k] for k in raw.files}
    data["n"] = int(raw["n"])
    rng = np.random.default_rng(0)
    torch.manual_seed(0)
    net = Net()
    if len(sys.argv) > 4:  # start from another model's weights, all but its last layer
        start_from = {k: v for k, v in torch.load(sys.argv[4]).items() if not k.startswith("out.")}
        net.load_state_dict(start_from, strict=False)
    opt = torch.optim.AdamW(net.parameters(), 2e-3, weight_decay=1e-4)
    print("parameters", sum(p.numel() for p in net.parameters()))
    end = time.time() + 60 * float(sys.argv[3])
    step = 0
    start = time.time()
    avg = None
    total = None
    while time.time() < end:
        frac = (time.time() - start) / (end - start)
        for g in opt.param_groups:
            g["lr"] = 2e-3 * (0.5 * (1 + math.cos(math.pi * min(1, frac))) * 0.95 + 0.05)
        x, t = batch(data, 12, rng)
        loss = focal(net(x), t)
        opt.zero_grad()
        loss.backward()
        opt.step()
        step += 1
        avg = loss.item() if avg is None else 0.98 * avg + 0.02 * loss.item()
        if step % 100 == 0:
            print(f"step {step} loss {avg:.3f} {(time.time() - start) / step:.2f}s/step", flush=True)
            torch.save(net.state_dict(), sys.argv[2] + ".pt")
    torch.save(net.state_dict(), sys.argv[2] + ".pt")
    net.eval()
    torch.onnx.export(
        net,
        torch.zeros(1, 1, H, W),
        sys.argv[2] + ".onnx",
        input_names=["strip"],
        output_names=["heads"],
        dynamic_axes={"strip": {3: "width"}, "heads": {3: "width"}},
        opset_version=17,
        external_data=False,
    )
    print("done", step)
