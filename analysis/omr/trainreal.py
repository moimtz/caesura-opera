"""Train the symbol finder on synthetic strips and on real ones labelled by the reader (realstrips.py), half and half.
On a real strip only its own staff's rows count, and the classes it does not check (`masked`) do not count at all.
Usage: trainreal.py <synthetic prefix> <real prefix> <out prefix> <minutes> <start .pt> [learning rate]"""

import json
import math
import queue
import sys
import threading
import time
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trainnet import BATCH, Data, H, Net, W, export, heat  # noqa: E402


class Real(Data):
    def __init__(self, prefix: str):
        super().__init__(prefix)
        meta = json.loads(Path(prefix).with_suffix(".json").read_text())
        self.masked = meta.get("masked", [])

    def window(self, rng):
        if rng.random() < 0.75 and self.present:
            c = self.present[rng.integers(len(self.present))]
            m = self.marks[self.by_class[c][rng.integers(len(self.by_class[c]))]]
            s = self.strips[int(np.searchsorted(self.starts, m[0], side="right")) - 1]
            x0 = int(m[0] - s["at"] - rng.integers(16, W - 16))
        else:
            s = self.strips[rng.integers(len(self.strips))]
            x0 = int(rng.integers(-40, max(1, s["width"] - W + 40)))
        x0 = max(0, min(x0, max(0, s["width"] - W)))
        piece = np.zeros((H, W), np.float32)
        part = self.pixels[:, s["at"] + x0: s["at"] + min(s["width"], x0 + W)] / 255.0
        piece[:, : part.shape[1]] = part
        pts = self.marks[s["first"]: s["first"] + s["count"]].copy()
        pts[:, 0] -= s["at"]
        shift = int(rng.integers(-3, 4))
        piece = np.roll(piece, shift, axis=0)
        pts[:, 1] += shift
        mask = np.zeros((len(self.classes), H, W), np.float32)
        r0, r1 = s["rows"]
        mask[:, max(0, r0 + shift): min(H, r1 + shift), : part.shape[1]] = 1
        mask[self.masked] = 0
        return piece, heat(pts, x0, len(self.classes)), mask


def focal(logits, target, mask):
    """trainnet.focal where the mask is 1 only."""
    p = torch.sigmoid(logits).clamp(1e-4, 1 - 1e-4)
    pos = target.eq(1).float() * mask
    count = pos.sum(dim=(0, 2, 3))
    hit = -(pos * (1 - p) ** 2 * torch.log(p)).sum(dim=(0, 2, 3))
    miss = -(mask * (1 - pos) * (1 - target) ** 4 * p**2 * torch.log(1 - p)).sum()
    present = count > 0
    hits = (hit[present] / count[present]).mean() if present.any() else hit.sum() * 0
    return hits + miss / count.sum().clamp(min=1)


if __name__ == "__main__":
    device = "cuda" if torch.cuda.is_available() else "cpu"
    synth, real = Data(sys.argv[1]), Real(sys.argv[2])
    out = len(synth.classes)
    lr = float(sys.argv[6]) if len(sys.argv) > 6 else 5e-4
    rng = np.random.default_rng(1)
    torch.manual_seed(1)
    net = Net(out)
    with torch.no_grad():
        net.out.bias.fill_(-4.6)  # a class the start model lacks begins near 1 %, as in trainnet
    # the start model's weights; when it knows fewer classes (the first ones here), its maps go to those
    state = torch.load(sys.argv[5], map_location="cpu")
    own = net.state_dict()
    net.load_state_dict({k: v for k, v in state.items() if k in own and own[k].shape == v.shape}, strict=False)
    with torch.no_grad():
        n = state["out.bias"].shape[0]
        if n < out:
            net.out.weight[:n] = state["out.weight"]
            net.out.bias[:n] = state["out.bias"]
    net.to(device)
    torch.backends.cudnn.benchmark = True
    batches = queue.Queue(maxsize=4)

    def cut():
        while True:
            xs, ts, ms = [], [], []
            for i in range(BATCH):
                if i % 2:
                    x, t, m = real.window(rng)
                else:
                    x, t = synth.window(rng)
                    m = np.ones_like(t)
                xs.append(x), ts.append(t), ms.append(m)
            batches.put((torch.from_numpy(np.stack(xs)[:, None]), torch.from_numpy(np.stack(ts)),
                         torch.from_numpy(np.stack(ms))))

    threading.Thread(target=cut, daemon=True).start()
    opt = torch.optim.AdamW(net.parameters(), lr, weight_decay=1e-4)
    end = time.time() + 60 * float(sys.argv[4])
    step, start, avg = 0, time.time(), None
    while time.time() < end:
        frac = (time.time() - start) / (end - start)
        for g in opt.param_groups:
            g["lr"] = lr * (0.5 * (1 + math.cos(math.pi * min(1, frac))) * 0.95 + 0.05)
        x, t, m = batches.get()
        loss = focal(net(x.to(device)), t.to(device), m.to(device))
        opt.zero_grad()
        loss.backward()
        opt.step()
        step += 1
        avg = loss.item() if avg is None else 0.98 * avg + 0.02 * loss.item()
        if step % 200 == 0:
            print(f"step {step} loss {avg:.3f} {(time.time() - start) / step:.3f}s/step", flush=True)
            torch.save(net.state_dict(), sys.argv[3] + ".pt")
    torch.save(net.state_dict(), sys.argv[3] + ".pt")
    export(net, sys.argv[3] + ".onnx", out)
    print("done", step)
