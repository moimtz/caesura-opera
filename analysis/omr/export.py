"""Export a checkpoint to one ONNX file, for inference. Usage: export.py <in.pt> <out.onnx>"""

import sys
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).parent))
from trainnet import H, Net, W

state = torch.load(sys.argv[1])
net = Net()
net.out = torch.nn.Conv2d(net.out.in_channels, state["out.weight"].shape[0], 1)
net.load_state_dict(state)
net.eval()
torch.onnx.export(
    net,
    torch.zeros(1, 1, H, W),
    sys.argv[2],
    input_names=["strip"],
    output_names=["heads"],
    dynamic_axes={"strip": {3: "width"}, "heads": {3: "width"}},
    opset_version=18,
    external_data=False,
)
print("ok")
