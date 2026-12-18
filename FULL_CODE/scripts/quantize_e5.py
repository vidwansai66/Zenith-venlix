"""OPTIONAL: make a smaller int8 COPY of the e5 ONNX model. The original file is never changed.
Needs the 'onnx' package (pip install onnx) - install only after the human approves.
Usage (from FULL_CODE/):  python -m scripts.quantize_e5
Then use it with:          $env:H5_EMB_ONNX = "model_int8.onnx"
Check retrieval with both files before choosing one.
"""

import sys

from onnxruntime.quantization import QuantType, quantize_dynamic

from config import EMB_DIR, EMB_ONNX_FILE

src = EMB_DIR / EMB_ONNX_FILE if len(sys.argv) < 2 else EMB_DIR / sys.argv[1]
dst = EMB_DIR / "model_int8.onnx" if len(sys.argv) < 3 else EMB_DIR / sys.argv[2]
if not src.exists():
    raise SystemExit(f"Not found: {src}")
if dst.exists():
    raise SystemExit(f"{dst.name} already exists; not overwriting it. Delete it yourself first if you want a new one.")

quantize_dynamic(str(src), str(dst), weight_type=QuantType.QInt8)
print(f"{dst.name}: {dst.stat().st_size / 2**20:.0f} MiB (from {src.name}, {src.stat().st_size / 2**20:.0f} MiB)")
