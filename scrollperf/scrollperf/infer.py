"""Sliding-window 3D inference with the fused kernels, and a model pass that swaps nnU-Net's norm and activation
modules for the fused instance norm kernel.

`predict_volume` runs the whole hot path on one GPU: gather and normalize a batch of patches from a uint8 volume, run
the network, blend the predictions with a Gaussian weight, and finalize to a uint8 probability and label. With
impl="torch" every step is plain PyTorch (the reference); with impl="triton" every step except the convolutions runs
in the fused kernels of scrollperf.kernels.

`fuse_resenc(net)` works on the networks of dynamic_network_architectures (nnU-Net v2's ResidualEncoderUNet and
PlainConvUNet): it finds blocks by class name and attributes, so it needs no import of that package.
"""
from __future__ import annotations

import itertools
import time

import torch
from torch import nn

from . import kernels as K

__all__ = ["FusedInstanceNormAct", "fuse_resenc", "count_fused", "predict_volume", "patch_origins"]


try:   # registered as an opaque custom op so torch.compile can trace a fused network without a graph break
    @torch.library.custom_op("scrollperf::instnorm_act", mutates_args=())
    def _instnorm_act_op(x: torch.Tensor, weight: torch.Tensor, bias: torch.Tensor, residual: torch.Tensor,
                         has_res: bool, eps: float, slope: float) -> torch.Tensor:
        return K.instnorm_act(x, weight, bias, eps, residual=residual if has_res else None, negative_slope=slope)

    @_instnorm_act_op.register_fake
    def _(x, weight, bias, residual, has_res, eps, slope):
        return torch.empty_like(x)
except (AttributeError, RuntimeError):   # torch older than 2.4
    _instnorm_act_op = None


class FusedInstanceNormAct(nn.Module):
    """InstanceNorm (affine) then optional residual add then LeakyReLU, in the fused Triton kernel."""

    def __init__(self, norm: nn.Module, negative_slope: float):
        super().__init__()
        self.weight = norm.weight
        self.bias = norm.bias
        self.eps = float(norm.eps)
        self.negative_slope = float(negative_slope)

    def forward(self, x, residual=None):
        if _instnorm_act_op is not None and torch.compiler.is_compiling():
            return _instnorm_act_op(x.contiguous(), self.weight, self.bias, x if residual is None else residual.contiguous(),
                                    residual is not None, self.eps, self.negative_slope)
        return K.instnorm_act(x, self.weight, self.bias, self.eps, residual=residual,
                              negative_slope=self.negative_slope)


def _slope(nonlin):
    if nonlin is None:
        return 1.0
    if isinstance(nonlin, nn.LeakyReLU):
        return float(nonlin.negative_slope)
    if isinstance(nonlin, nn.ReLU):
        return 0.0
    if isinstance(nonlin, nn.Identity):
        return 1.0
    return None


def _is_instnorm(m):
    return isinstance(m, (nn.InstanceNorm1d, nn.InstanceNorm2d, nn.InstanceNorm3d)) and not m.track_running_stats


def _fuse_cdnr(block):
    """ConvDropoutNormReLU: all_modules is Sequential(conv, [dropout], [norm], [nonlin])."""
    norm = getattr(block, "norm", None)
    if norm is None or not _is_instnorm(norm):
        return False
    slope = _slope(getattr(block, "nonlin", None))
    if slope is None:
        return False
    mods = [m for m in block.all_modules if m is not norm and m is not getattr(block, "nonlin", None)]
    if getattr(block, "dropout", None) is not None and not isinstance(block.dropout, nn.Identity):
        return False   # dropout sits between conv and norm; inference-only fusion keeps it out of scope
    block.all_modules = nn.Sequential(*mods, FusedInstanceNormAct(norm, slope))
    del block.norm   # the fused module holds its weight and bias; drop the unused module so it is not counted twice
    if getattr(block, "nonlin", None) is not None:
        del block.nonlin
    block._scrollperf_fused = True
    return True


class _FusedBasicBlockD(nn.Module):
    """BasicBlockD with its second norm, the residual add and the final activation in one kernel."""

    def __init__(self, blk):
        super().__init__()
        self.conv1 = blk.conv1
        self.conv2_conv = blk.conv2.conv
        self.skip = blk.skip
        self.tail = FusedInstanceNormAct(blk.conv2.norm, _slope(blk.nonlin2))

    def forward(self, x):
        residual = self.skip(x)
        return self.tail(self.conv2_conv(self.conv1(x)), residual=residual)


def fuse_resenc(net: nn.Module) -> nn.Module:
    """Replace norm and activation modules with fused kernels, in place. Returns the network."""
    for name, mod in list(net.named_modules()):
        if type(mod).__name__ != "BasicBlockD":
            continue
        ok = (not getattr(mod, "apply_stochastic_depth", False) and not getattr(mod, "apply_se", False)
              and _is_instnorm(getattr(mod.conv2, "norm", None)) and _slope(getattr(mod, "nonlin2", None)) is not None
              and getattr(mod.conv2, "nonlin", None) is None)
        if not ok:
            continue
        parent = net.get_submodule(name.rsplit(".", 1)[0]) if "." in name else net
        setattr(parent, name.rsplit(".", 1)[-1], _FusedBasicBlockD(mod))
    for mod in list(net.modules()):
        if type(mod).__name__ == "ConvDropoutNormReLU" and not getattr(mod, "_scrollperf_fused", False):
            _fuse_cdnr(mod)
    return net


def count_fused(net):
    return sum(isinstance(m, FusedInstanceNormAct) for m in net.modules())


def patch_origins(vol_shape, patch, step=0.5):
    steps = K.sliding_window_steps(vol_shape, patch, step)
    return torch.tensor(list(itertools.product(*steps)), dtype=torch.int32)


@torch.inference_mode()
def predict_volume(net, vol, patch, norm, step=0.5, batch=2, impl="triton", num_classes=2, fg=1,
                   amp_dtype=torch.float16, deterministic=False, sync_timing=False):
    """Sliding-window inference over a (D, H, W) uint8 volume on the network's device.

    norm: dict with lo, hi, mean, std (nnU-Net's CTNormalization: percentile_00_5, percentile_99_5, mean, std).
    Returns (prob uint8, label uint8, timing dict in seconds). With sync_timing the per-step times are exact (the
    GPU is synchronized after each step, which costs a little speed); without it only the total is meaningful."""
    dev = vol.device
    origins = patch_origins(vol.shape, patch, step)
    org_dev = origins.to(dev)
    gauss = K.gaussian_weights(patch, device=dev)
    acc = torch.zeros((num_classes, *vol.shape), dtype=torch.float32, device=dev)
    wsum = torch.zeros(vol.shape, dtype=torch.float32, device=dev)
    t = {"gather": 0.0, "network": 0.0, "blend": 0.0, "finalize": 0.0}

    def tick():
        if sync_timing and dev.type == "cuda":
            torch.cuda.synchronize()
        return time.perf_counter()

    if dev.type == "cuda":
        torch.cuda.synchronize()
    t0 = time.perf_counter()
    for i in range(0, len(origins), batch):
        o = origins[i:i + batch]
        a = tick()
        if impl == "triton":
            x = K.gather_ctnorm(vol, org_dev[i:i + batch], patch, norm["lo"], norm["hi"], norm["mean"], norm["std"],
                                out_dtype=amp_dtype)
        else:
            x = K.gather_ctnorm_ref(vol, o, patch, norm["lo"], norm["hi"], norm["mean"], norm["std"],
                                    out_dtype=torch.float32)
        b = tick()
        with torch.autocast(device_type=dev.type, dtype=amp_dtype, enabled=dev.type == "cuda"):
            pred = net(x)
        if isinstance(pred, (list, tuple)):
            pred = pred[0]
        c = tick()
        if impl == "triton":
            K.blend(pred, org_dev[i:i + batch], gauss, acc, wsum, deterministic=deterministic)
        else:
            K.blend_ref(pred, o, gauss, acc, wsum)
        d = tick()
        t["gather"] += b - a
        t["network"] += c - b
        t["blend"] += d - c
    a = tick()
    if impl == "triton":
        prob, lab = K.finalize(acc, wsum, fg)
    else:
        prob, lab = K.finalize_ref(acc, wsum, fg)
    if dev.type == "cuda":
        torch.cuda.synchronize()
    t1 = time.perf_counter()
    t["finalize"] = t1 - a
    t["total"] = t1 - t0
    t["patches"] = int(len(origins))
    finite = bool(torch.isfinite(acc).all()) and bool((wsum > 0).all())
    t["finite"] = finite
    return prob, lab, t
