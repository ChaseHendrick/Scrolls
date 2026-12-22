"""Kernel results against their PyTorch references. On a machine without a GPU the kernels run in Triton's
interpreter (set before triton is imported), so these tests check the same code that runs on the GPU."""
import os

import pytest

torch = pytest.importorskip("torch")
if not torch.cuda.is_available():
    os.environ.setdefault("TRITON_INTERPRET", "1")
pytest.importorskip("triton")

from scrollperf import kernels as K  # noqa: E402
from scrollperf import infer as I  # noqa: E402

DEV = "cuda" if torch.cuda.is_available() else "cpu"
NORM = dict(lo=0.0, hi=212.0, mean=87.544, std=47.744)


def _vol(shape, seed=0):
    g = torch.Generator().manual_seed(seed)
    return torch.randint(0, 256, shape, generator=g, dtype=torch.uint8).to(DEV)


def test_steps_match_nnunet_rule():
    assert K.sliding_window_steps((384,), (192,), 0.5) == [[0, 96, 192]]
    assert K.sliding_window_steps((110,), (64,), 0.5) == [[0, 23, 46]]
    assert K.sliding_window_steps((64,), (64,), 0.5) == [[0]]
    with pytest.raises(ValueError):
        K.sliding_window_steps((10,), (64,), 0.5)


def test_gaussian_matches_scipy_when_available():
    nd = pytest.importorskip("scipy.ndimage")
    import numpy as np
    for size in (16, 33, 64):
        delta = np.zeros(size)
        delta[size // 2] = 1
        ref = nd.gaussian_filter1d(delta, size / 8, order=0, mode="constant", cval=0)
        ref3 = np.multiply.outer(np.multiply.outer(ref, ref), ref)
        ref3 = ref3 / (ref3.max() / 10)
        got = K.gaussian_weights((size,) * 3, dtype=torch.float64).numpy()
        assert np.allclose(got, ref3, rtol=1e-6, atol=1e-9)


@pytest.mark.parametrize("dtype", [torch.float16, torch.float32])
def test_gather_ctnorm(dtype):
    vol = _vol((40, 36, 33))
    org = [[0, 0, 0], [8, 4, 1], [24, 20, 17]]
    got = K.gather_ctnorm(vol, org, (16, 16, 16), out_dtype=dtype, **NORM)
    ref = K.gather_ctnorm_ref(vol, org, (16, 16, 16), out_dtype=dtype, **NORM)
    assert got.shape == (3, 1, 16, 16, 16) and got.dtype == dtype
    assert torch.allclose(got.float(), ref.float(), atol=2e-3 if dtype == torch.float16 else 1e-6)


def test_gather_refuses_outside():
    vol = _vol((20, 20, 20))
    with pytest.raises(ValueError):
        K.gather_ctnorm(vol, [[10, 0, 0]], (16, 16, 16), **NORM)


@pytest.mark.parametrize("spatial", [(6, 6, 6), (24, 20, 18)])   # the single-pass kernel, then the two-pass one
@pytest.mark.parametrize("res", [False, True])
@pytest.mark.parametrize("slope", [0.01, 1.0])
def test_instnorm_act(spatial, res, slope, monkeypatch):
    if spatial[0] > 6:
        monkeypatch.setattr(K, "SMALL_PLANE", 64)   # force the stats and apply path on a small test tensor
    g = torch.Generator().manual_seed(1)
    x = (torch.randn((2, 3, *spatial), generator=g) * 3 + 5).to(DEV)
    w = torch.randn(3, generator=g).to(DEV)
    b = torch.randn(3, generator=g).to(DEV)
    r = torch.randn(x.shape, generator=g).to(DEV) if res else None
    got = K.instnorm_act(x, w, b, 1e-5, residual=r, negative_slope=slope)
    ref = K.instnorm_act_ref(x, w, b, 1e-5, residual=r, negative_slope=slope)
    assert torch.allclose(got, ref, atol=1e-4, rtol=1e-4)


def test_instnorm_large_offset_is_stable(monkeypatch):
    """A plane with a large mean and a small spread: the shifted sums keep the variance right."""
    monkeypatch.setattr(K, "SMALL_PLANE", 64)
    g = torch.Generator().manual_seed(2)
    x = (torch.randn((1, 2, 16, 16, 16), generator=g) * 0.01 + 1000.0).to(DEV)
    got = K.instnorm_act(x, None, None, 1e-5, negative_slope=1.0)
    ref = K.instnorm_act_ref(x.double(), None, None, 1e-5, negative_slope=1.0).float()
    assert torch.allclose(got, ref, atol=5e-3)


def test_instnorm_check_can_fail():
    """Control: the comparison used above catches a wrong eps."""
    g = torch.Generator().manual_seed(3)
    x = torch.randn((1, 2, 6, 6, 6), generator=g).to(DEV) * 0.1
    good = K.instnorm_act_ref(x, None, None, 1e-5)
    bad = K.instnorm_act(x, None, None, 1e-1)
    assert not torch.allclose(bad, good, atol=1e-4, rtol=1e-4)


@pytest.mark.parametrize("deterministic", [False, True])
def test_blend(deterministic):
    g = torch.Generator().manual_seed(4)
    P = (8, 8, 8)
    org = I.patch_origins((16, 12, 12), P, 0.5)
    pred = torch.randn((len(org), 2, *P), generator=g).to(DEV)
    gauss = K.gaussian_weights(P, device=DEV)
    acc = torch.zeros((2, 16, 12, 12), device=DEV)
    ws = torch.zeros((16, 12, 12), device=DEV)
    K.blend(pred, org.to(DEV), gauss, acc, ws, deterministic=deterministic)
    acc_r = torch.zeros_like(acc)
    ws_r = torch.zeros_like(ws)
    K.blend_ref(pred, org, gauss, acc_r, ws_r)
    assert torch.allclose(acc, acc_r, atol=1e-5) and torch.allclose(ws, ws_r, atol=1e-5)
    assert bool((ws > 0).all())


def test_finalize():
    g = torch.Generator().manual_seed(5)
    acc = torch.randn((3, 10, 11, 12), generator=g).to(DEV) * 4
    ws = (torch.rand((10, 11, 12), generator=g) + 0.5).to(DEV)
    p, lab = K.finalize(acc, ws, fg=1)
    pr, labr = K.finalize_ref(acc, ws, fg=1)
    assert (p.int() - pr.int()).abs().max() <= 1
    assert torch.equal(lab, labr)


class _CDNR(torch.nn.Module):
    """A copy of the shape of dynamic_network_architectures' ConvDropoutNormReLU, for a test without that package."""

    def __init__(self, cin, cout, nonlin=True):
        super().__init__()
        self.conv = torch.nn.Conv3d(cin, cout, 3, padding=1)
        self.norm = torch.nn.InstanceNorm3d(cout, affine=True)
        ops = [self.conv, self.norm]
        if nonlin:
            self.nonlin = torch.nn.LeakyReLU(0.01, inplace=True)
            ops.append(self.nonlin)
        self.all_modules = torch.nn.Sequential(*ops)

    def forward(self, x):
        return self.all_modules(x)


_CDNR.__name__ = "ConvDropoutNormReLU"


class _BB(torch.nn.Module):
    def __init__(self, c):
        super().__init__()
        self.conv1 = _CDNR(c, c)
        self.conv2 = _CDNR(c, c, nonlin=False)
        self.nonlin2 = torch.nn.LeakyReLU(0.01, inplace=True)
        self.skip = lambda x: x

    def forward(self, x):
        r = self.skip(x)
        return self.nonlin2(self.conv2(self.conv1(x)) + r)


_BB.__name__ = "BasicBlockD"


def test_fuse_resenc_matches_unfused():
    torch.manual_seed(6)
    net = torch.nn.Sequential(_CDNR(1, 4), _BB(4), _CDNR(4, 2, nonlin=False)).to(DEV).eval()
    for m in net.modules():
        if isinstance(m, torch.nn.InstanceNorm3d):
            m.weight.data.uniform_(0.5, 1.5)
            m.bias.data.uniform_(-0.5, 0.5)
    x = torch.randn((2, 1, 8, 8, 8), device=DEV)
    with torch.no_grad():
        ref = net(x).clone()
        I.fuse_resenc(net)
        assert I.count_fused(net) == 4
        got = net(x)
    assert torch.allclose(got, ref, atol=1e-4, rtol=1e-4)


def test_predict_volume_triton_equals_torch():
    torch.manual_seed(7)
    net = torch.nn.Sequential(_CDNR(1, 4), _BB(4), torch.nn.Conv3d(4, 2, 1)).to(DEV).eval()
    vol = _vol((20, 18, 16), seed=8)
    pr, lr, tr = I.predict_volume(net, vol, (8, 8, 8), NORM, batch=3, impl="torch", amp_dtype=torch.float32)
    import copy
    fused = I.fuse_resenc(copy.deepcopy(net))
    pt, lt, tt = I.predict_volume(fused, vol, (8, 8, 8), NORM, batch=3, impl="triton", amp_dtype=torch.float32)
    assert tr["finite"] and tt["finite"] and tr["patches"] == tt["patches"] == 48
    assert (pt.int() - pr.int()).abs().max() <= 1
    assert (lt == lr).float().mean() > 0.999


def test_fuse_real_resenc_l():
    """The m7 surface model's architecture (nnU-Net ResEnc L, 3d_fullres plans), random weights, small input."""
    pytest.importorskip("dynamic_network_architectures")
    from dynamic_network_architectures.architectures.unet import ResidualEncoderUNet
    import copy
    torch.manual_seed(9)
    net = ResidualEncoderUNet(
        input_channels=1, n_stages=6, features_per_stage=[32, 64, 128, 256, 320, 320], conv_op=torch.nn.Conv3d,
        kernel_sizes=[[3, 3, 3]] * 6, strides=[[1, 1, 1]] + [[2, 2, 2]] * 5, n_blocks_per_stage=[1, 3, 4, 6, 6, 6],
        num_classes=2, n_conv_per_stage_decoder=[1, 1, 1, 1, 1], conv_bias=True, norm_op=torch.nn.InstanceNorm3d,
        norm_op_kwargs={"eps": 1e-5, "affine": True}, nonlin=torch.nn.LeakyReLU, nonlin_kwargs={"inplace": True},
        deep_supervision=False).to(DEV).eval()
    for m in net.modules():
        if isinstance(m, torch.nn.InstanceNorm3d):
            m.weight.data.uniform_(0.5, 1.5)
            m.bias.data.uniform_(-0.2, 0.2)
    n_norms = sum(isinstance(m, torch.nn.InstanceNorm3d) for m in net.modules())
    x = torch.randn((1, 1, 64, 64, 64), device=DEV)
    with torch.no_grad():
        ref = net(x)
        fused = I.fuse_resenc(copy.deepcopy(net))
        left = sum(isinstance(m, torch.nn.InstanceNorm3d) for m in fused.modules())
        got = fused(x)
    assert left == 0 and I.count_fused(fused) == n_norms
    assert torch.isfinite(got).all()
    assert torch.allclose(got, ref, atol=2e-3, rtol=2e-3), float((got - ref).abs().max())


def test_blend_and_finalize_offsets_are_64_bit():
    """The kernels step 64-bit pointers by one channel per class instead of forming class index times volume size,
    which wraps in 32-bit arithmetic past 2**31 voxels times classes."""
    import inspect
    src = inspect.getsource(K._blend_kernel.fn) + inspect.getsource(K._finalize_kernel.fn)
    assert "c * DHW" not in src and "c * S" not in src
    assert "a_ptr += DHW" in src and src.count("c_ptr += S") == 2
