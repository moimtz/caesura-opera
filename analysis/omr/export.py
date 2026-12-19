"""Export a checkpoint to one ONNX file, for inference. Usage: export.py <in.pt> <out.onnx>"""

import sys
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).parent))
from trainnet import Net, export  # noqa: E402

state = torch.load(sys.argv[1], map_location="cpu")
classes = state["out.weight"].shape[0]
net = Net(classes, w=state["e1.0.weight"].shape[0])
net.load_state_dict(state)
export(net, sys.argv[2], classes)
print("ok")
