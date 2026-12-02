"""Run villa's flat ink inference with checkpoints loaded by torch's safe (weights-only) unpickler.

villa's load_checkpoint passes weights_only=False, which runs arbitrary pickle code from a
downloaded file. Released d9v2, Reader v2 and our fine-tunes hold only tensors, dicts and
numbers, so they load with weights_only=True; anything else is refused. Arguments are those
of `python -m vesuvius.ink_detection.inference.infer`.
"""
import sys

import torch

from vesuvius.ink_detection.inference import infer
from vesuvius.ink_detection.models import checkpoint


def safe_load_checkpoint(path, *args, **kwargs):
    resolved = checkpoint.resolve_checkpoint_path(path) if hasattr(checkpoint, "resolve_checkpoint_path") else path
    return torch.load(str(resolved), map_location="cpu", weights_only=True)


checkpoint.load_checkpoint = safe_load_checkpoint
infer.load_checkpoint = safe_load_checkpoint

if __name__ == "__main__":
    sys.exit(infer.main(sys.argv[1:]))
