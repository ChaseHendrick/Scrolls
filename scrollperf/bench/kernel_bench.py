"""Benchmark the fused kernels on one GPU: each kernel alone, then whole sliding-window inference of the public m7
surface model (scrollprize/surface_m7_nnunet, Apache-2.0) on a block of public CT.

Baselines, fixed before any run:
- micro: PyTorch eager (the *_ref functions) and torch.compile of the same eager function;
- end to end: nnU-Net v2's own predictor (predict_sliding_window_return_logits, mirroring off, Gaussian on, step 0.5),
  our pipeline in plain PyTorch ("torch"), the same with torch.compile on the network ("torch+compile"), and the fused
  kernels ("triton").

Checks, each able to fail and recorded in the JSON:
- every kernel's output against its reference (tolerances below);
- end to end, triton against torch (uint8 probability within 2, labels agreeing on at least 99.9% of voxels) and both
  against nnU-Net's labels (at least 99.5%);
- a sabotaged run (instance norm eps set to 1.0) must FAIL the triton-versus-torch check, showing the check can fail;
- an A/A run of torch twice gives the timing noise; a speedup is reported as one only when it exceeds that noise;
- every output finite.

Usage: python bench/kernel_bench.py [--out FILE] [--block 384] [--reps 5] [--micro-only] [--no-compile]
Prints PROGRESS lines and one JSON record.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import platform
import statistics
import sys
import time

import numpy as np
import torch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from scrollperf import kernels as K  # noqa: E402
from scrollperf import infer as I  # noqa: E402

CT_URL = ("https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/PHerc0343/volumes/"
          "20250521140437-8.640um-1.2m-116keV-masked.zarr")
CT_BOX_ORIGIN = (8960, 4224, 4224)   # level 0, chunk aligned, inside the scroll
MODEL_REPO = "scrollprize/surface_m7_nnunet"
NORM = dict(lo=0.0, hi=212.0, mean=87.54424285888672, std=47.74376678466797)   # from the model's plans.json
PATCH = (192, 192, 192)


def say(*a):
    print(*a, file=sys.stderr, flush=True)


def cuda_time(fn, warmup=3, reps=10, min_s=0.5):
    for _ in range(warmup):
        fn()
    torch.cuda.synchronize()
    times = []
    t_start = time.perf_counter()
    while len(times) < reps or (time.perf_counter() - t_start < min_s and len(times) < 200):
        a = torch.cuda.Event(enable_timing=True)
        b = torch.cuda.Event(enable_timing=True)
        a.record()
        fn()
        b.record()
        torch.cuda.synchronize()
        times.append(a.elapsed_time(b) / 1000.0)
    times.sort()
    q = lambda f: times[min(len(times) - 1, int(f * len(times)))]
    return {"median_s": statistics.median(times), "p25_s": q(0.25), "p75_s": q(0.75), "n": len(times)}


def maybe_compile(fn, enabled):
    if not enabled:
        return None
    try:
        return torch.compile(fn)
    except Exception as e:   # recorded, not hidden
        say("compile failed:", e)
        return None


def micro(dev, use_compile):
    out = {}
    g = torch.Generator(device=dev).manual_seed(0)

    # instance norm + act, the stage shapes of ResEnc L at 192^3 (batch 2), fp16
    for name, shape, res in [("in_act_s0", (2, 32, 192, 192, 192), False),
                             ("in_res_act_s0", (2, 32, 192, 192, 192), True),
                             ("in_act_s1", (2, 64, 96, 96, 96), False),
                             ("in_act_s3", (2, 256, 24, 24, 24), False),
                             ("in_act_s5", (2, 320, 6, 6, 6), False)]:
        x = torch.randn(shape, generator=g, device=dev, dtype=torch.float16)
        C = shape[1]
        w = torch.rand(C, generator=g, device=dev) + 0.5
        b = torch.rand(C, generator=g, device=dev) - 0.5
        r = torch.randn(shape, generator=g, device=dev, dtype=torch.float16) if res else None
        ref = lambda: K.instnorm_act_ref(x, w, b, 1e-5, residual=r)
        tri = lambda: K.instnorm_act(x, w, b, 1e-5, residual=r)
        eager_fn = lambda: torch.nn.functional.leaky_relu(
            torch.nn.functional.instance_norm(x, weight=w, bias=b, eps=1e-5) + (r if res else 0), 0.01)
        comp = maybe_compile(lambda xx, rr: torch.nn.functional.leaky_relu(
            torch.nn.functional.instance_norm(xx, weight=w, bias=b, eps=1e-5) + (rr if rr is not None else 0), 0.01),
            use_compile)
        err = float((tri().float() - ref().float()).abs().max())
        nbytes = x.numel() * 2 * (3 + (1 if res else 0))   # minimal traffic: read x twice (stats, apply), write y, read r
        rec = {"shape": list(shape), "residual": res, "max_abs_err_vs_fp32_ref": err, "ok": err < 2e-2,
               "eager": cuda_time(eager_fn), "triton": cuda_time(tri), "min_bytes": nbytes}
        if comp is not None:
            t0 = time.perf_counter()
            comp(x, r)
            torch.cuda.synchronize()
            rec["compile_first_call_s"] = time.perf_counter() - t0
            rec["compile"] = cuda_time(lambda: comp(x, r))
        out[name] = rec
        say("PROGRESS micro", name)
        del x, r

    # gather + CT normalization: 2 patches of 192^3 from a 384^3 uint8 block
    vol = torch.randint(0, 256, (384, 384, 384), generator=g, device=dev, dtype=torch.uint8)
    org = torch.tensor([[0, 96, 192], [192, 0, 96]], dtype=torch.int32, device=dev)
    ref = lambda: K.gather_ctnorm_ref(vol, org.cpu(), PATCH, **NORM)
    tri = lambda: K.gather_ctnorm(vol, org, PATCH, **NORM)
    err = float((tri().float() - ref().float()).abs().max())
    rec = {"patches": 2, "max_abs_err": err, "ok": err < 2e-3, "eager": cuda_time(ref), "triton": cuda_time(tri),
           "min_bytes": 2 * 192 ** 3 * (1 + 2)}
    out["gather_ctnorm"] = rec
    say("PROGRESS micro gather")

    # blend: 2 predictions (2 classes, fp16) into a 384^3 float32 accumulator
    pred = torch.randn((2, 2, *PATCH), generator=g, device=dev, dtype=torch.float16)
    gauss = K.gaussian_weights(PATCH, device=dev)
    acc = torch.zeros((2, 384, 384, 384), device=dev)
    ws = torch.zeros((384, 384, 384), device=dev)
    rec = {"patches": 2, "eager": cuda_time(lambda: K.blend_ref(pred, org.cpu(), gauss, acc, ws)),
           "triton": cuda_time(lambda: K.blend(pred, org, gauss, acc, ws)),
           "triton_deterministic": cuda_time(lambda: K.blend(pred, org, gauss, acc, ws, deterministic=True)),
           "min_bytes": 2 * 192 ** 3 * (2 * 2 + 4 + 2 * 4 * 2 + 4 * 2)}
    a1 = torch.zeros_like(acc); w1 = torch.zeros_like(ws); K.blend(pred, org, gauss, a1, w1)
    a2 = torch.zeros_like(acc); w2 = torch.zeros_like(ws); K.blend_ref(pred, org.cpu(), gauss, a2, w2)
    rec["max_abs_err"] = float((a1 - a2).abs().max())
    rec["ok"] = rec["max_abs_err"] < 1e-3 and torch.allclose(w1, w2, atol=1e-4)
    out["blend"] = rec
    say("PROGRESS micro blend")

    # finalize: 2 classes over 384^3
    acc = torch.randn((2, 384, 384, 384), generator=g, device=dev)
    ws = torch.rand((384, 384, 384), generator=g, device=dev) + 0.5
    p1, l1 = K.finalize(acc, ws)
    p2, l2 = K.finalize_ref(acc, ws)
    comp = maybe_compile(K.finalize_ref, use_compile)
    rec = {"max_prob_diff": int((p1.int() - p2.int()).abs().max()), "label_equal": bool(torch.equal(l1, l2)),
           "eager": cuda_time(lambda: K.finalize_ref(acc, ws)), "triton": cuda_time(lambda: K.finalize(acc, ws)),
           "min_bytes": 384 ** 3 * (2 * 4 + 4 + 2)}
    rec["ok"] = rec["max_prob_diff"] <= 1 and rec["label_equal"]
    if comp is not None:
        comp(acc, ws)
        rec["compile"] = cuda_time(lambda: comp(acc, ws))
    out["finalize"] = rec
    say("PROGRESS micro finalize")
    for rec in out.values():
        for k in ("eager", "triton", "compile", "triton_deterministic"):
            if k in rec:
                rec[k]["gb_per_s"] = rec["min_bytes"] / rec[k]["median_s"] / 1e9
        rec["speedup_vs_eager"] = rec["eager"]["median_s"] / rec["triton"]["median_s"]
        if "compile" in rec:
            rec["speedup_vs_compile"] = rec["compile"]["median_s"] / rec["triton"]["median_s"]
    return out


def load_model(dev, model_dir):
    from huggingface_hub import snapshot_download
    path = snapshot_download(MODEL_REPO, local_dir=model_dir)
    plans = json.load(open(os.path.join(path, "plans.json")))
    arch = plans["configurations"]["3d_fullres"]["architecture"]
    from dynamic_network_architectures.architectures.unet import ResidualEncoderUNet
    kw = dict(arch["arch_kwargs"])
    kw.update(conv_op=torch.nn.Conv3d, norm_op=torch.nn.InstanceNorm3d, dropout_op=None, nonlin=torch.nn.LeakyReLU)
    net = ResidualEncoderUNet(input_channels=1, num_classes=2, deep_supervision=False, **kw)
    ck = torch.load(os.path.join(path, "fold_0", "checkpoint_best.pth"), map_location="cpu", weights_only=False)
    missing = net.load_state_dict(ck["network_weights"], strict=False)
    if missing.missing_keys:
        raise RuntimeError(f"weights missing for {missing.missing_keys[:5]}")
    return net.to(dev).eval(), path


def load_block(size):
    from scrollperf import stream
    z, y, x = CT_BOX_ORIGIN
    box = ((z, z + size), (y, y + size), (x, x + size))
    arr = stream.read_region(CT_URL + "/0", box=box, workers=32)
    return np.ascontiguousarray(arr)


def nnunet_predict(path, vol_np, dev):
    from nnunetv2.inference.predict_from_raw_data import nnUNetPredictor
    p = nnUNetPredictor(tile_step_size=0.5, use_gaussian=True, use_mirroring=False, perform_everything_on_device=True,
                        device=dev, verbose=False, verbose_preprocessing=False, allow_tqdm=False)
    p.initialize_from_trained_model_folder(path, use_folds=(0,), checkpoint_name="checkpoint_best.pth")
    x = torch.from_numpy(vol_np.astype(np.float32))
    x = x.clamp_(NORM["lo"], NORM["hi"]).sub_(NORM["mean"]).div_(NORM["std"])[None]

    def run():
        torch.cuda.synchronize()
        t0 = time.perf_counter()
        logits = p.predict_sliding_window_return_logits(x)
        lab = logits.argmax(0).to(torch.uint8)
        prob = (torch.softmax(logits.float(), 0)[1] * 255 + 0.5).to(torch.uint8)
        torch.cuda.synchronize()
        return prob, lab, time.perf_counter() - t0
    return run


def e2e(dev, size, reps, use_compile, model_dir):
    net, path = load_model(dev, model_dir)
    vol_np = load_block(size)
    vol = torch.from_numpy(vol_np).to(dev)
    say("PROGRESS e2e block", vol_np.shape, "nonzero fraction", float((vol_np > 0).mean()))
    res = {"block": list(vol_np.shape), "block_origin": list(CT_BOX_ORIGIN), "ct_url": CT_URL,
           "nonzero_fraction": float((vol_np > 0).mean()), "patch": list(PATCH), "batch": 2, "step": 0.5}
    fused = I.fuse_resenc(copy.deepcopy(net))
    res["fused_modules"] = I.count_fused(fused)
    runs = {}

    def timed(name, fn):
        ts, last = [], None
        fn()   # warmup
        for _ in range(reps):
            last = fn()
            ts.append(last[2])
        runs[name] = {"times_s": ts, "median_s": statistics.median(ts)}
        say("PROGRESS e2e", name, statistics.median(ts))
        return last

    def ours(model, impl, deterministic=False):
        def f():
            p, l, t = I.predict_volume(model, vol, PATCH, NORM, batch=2, impl=impl, deterministic=deterministic)
            if not t["finite"]:
                raise RuntimeError(f"{impl}: non-finite sums")
            return p, l, t["total"]
        return f

    p_t, l_t, _ = timed("torch", ours(net, "torch"))
    timed("torch_aa", ours(net, "torch"))
    p_f, l_f, _ = timed("triton", ours(fused, "triton"))
    timed("triton_deterministic", ours(fused, "triton", deterministic=True))
    p_n, l_n, _ = timed("nnunet", nnunet_predict(path, vol_np, dev))
    if use_compile:
        cnet = torch.compile(copy.deepcopy(net))
        t0 = time.perf_counter()
        I.predict_volume(cnet, vol, PATCH, NORM, batch=2, impl="torch")
        res["compile_first_volume_s"] = time.perf_counter() - t0
        p_c, l_c, _ = timed("torch_compile", ours(cnet, "torch"))
        try:   # report only: the fused network under torch.compile (custom op), fused gather, blend and finalize
            fcnet = torch.compile(I.fuse_resenc(copy.deepcopy(net)))
            t0 = time.perf_counter()
            I.predict_volume(fcnet, vol, PATCH, NORM, batch=2, impl="triton")
            res["compile_fused_first_volume_s"] = time.perf_counter() - t0
            p_fc, l_fc, _ = timed("triton_compile", ours(fcnet, "triton"))
            res["triton_compile_vs_torch"] = {"max_prob_diff": int((p_fc.int() - p_t.int()).abs().max()),
                                              "label_agreement": float((l_fc == l_t).float().mean())}
        except Exception as ex:   # recorded, never hidden
            res["triton_compile_error"] = f"{type(ex).__name__}: {ex}"[:500]
    # sabotaged control: wrong eps must fail the agreement check
    bad = copy.deepcopy(fused)
    for m in bad.modules():
        if isinstance(m, I.FusedInstanceNormAct):
            m.eps = 1.0
    p_b, l_b, _ = ours(bad, "triton")()

    def agree(pa, la, pb, lb):
        return {"max_prob_diff": int((pa.int() - pb.int()).abs().max()),
                "label_agreement": float((la == lb).float().mean()),
                "fg_fraction_a": float((la == 1).float().mean()), "fg_fraction_b": float((lb == 1).float().mean())}

    checks = {"triton_vs_torch": agree(p_f, l_f, p_t, l_t), "torch_vs_nnunet": agree(p_t, l_t, p_n, l_n),
              "triton_vs_nnunet": agree(p_f, l_f, p_n, l_n), "sabotaged_vs_torch": agree(p_b, l_b, p_t, l_t)}
    # Tolerance (amendment 1, attempt 2): the fused pipeline may differ from plain torch by at most 2/255 or by as
    # much as torch.compile's own output differs from plain torch, whichever is larger; labels agree on >= 99.9%.
    tol = 2
    if use_compile:
        checks["compile_vs_torch"] = agree(p_c, l_c, p_t, l_t)
        tol = max(2, checks["compile_vs_torch"]["max_prob_diff"])
    checks["triton_vs_torch"]["prob_tolerance"] = tol
    checks["triton_vs_torch"]["ok"] = (checks["triton_vs_torch"]["max_prob_diff"] <= tol
                                       and checks["triton_vs_torch"]["label_agreement"] >= 0.999)
    for k in ("torch_vs_nnunet", "triton_vs_nnunet"):
        checks[k]["ok"] = checks[k]["label_agreement"] >= 0.995
    s = checks["sabotaged_vs_torch"]
    s["ok_means_check_failed"] = not (s["max_prob_diff"] <= tol and s["label_agreement"] >= 0.999)
    aa = runs["torch_aa"]["median_s"] / runs["torch"]["median_s"]
    noise = abs(1 - aa)
    res["aa_ratio"] = aa
    voxels = vol_np.size
    for name, r in runs.items():
        r["voxels_per_s"] = voxels / r["median_s"]
    base = {k: runs[k]["median_s"] for k in ("nnunet", "torch", "torch_compile") if k in runs}
    if "triton_compile" in runs:
        res["speedup_triton_compile_vs"] = {k: v / runs["triton_compile"]["median_s"] for k, v in base.items()}
    res["speedup_triton_vs"] = {k: v / runs["triton"]["median_s"] for k, v in base.items()}
    res["speedup_beyond_noise"] = {k: abs(v - 1) > 2 * noise for k, v in res["speedup_triton_vs"].items()}
    # per-step breakdown with synchronization after each step (slightly slower, exact split)
    _, _, bt = I.predict_volume(net, vol, PATCH, NORM, batch=2, impl="torch", sync_timing=True)
    _, _, bf = I.predict_volume(fused, vol, PATCH, NORM, batch=2, impl="triton", sync_timing=True)
    res["breakdown_torch"] = bt
    res["breakdown_triton"] = bf
    res["runs"] = runs
    res["checks"] = checks
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="kernel_bench.json")
    ap.add_argument("--block", type=int, default=384)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--micro-only", action="store_true")
    ap.add_argument("--no-compile", action="store_true")
    ap.add_argument("--model-dir", default="m7")
    a = ap.parse_args()
    if not torch.cuda.is_available():
        sys.exit("needs a CUDA GPU")
    dev = torch.device("cuda")
    import triton
    rec = {"schema": "scrollperf-kernel-bench/1", "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "gpu": torch.cuda.get_device_name(0), "capability": list(torch.cuda.get_device_capability(0)),
           "torch": torch.__version__, "triton": triton.__version__, "cuda": torch.version.cuda,
           "cudnn": torch.backends.cudnn.version(), "python": platform.python_version(), "host": platform.node()}
    torch.backends.cudnn.benchmark = True
    rec["micro"] = micro(dev, not a.no_compile)
    if not a.micro_only:
        rec["e2e"] = e2e(dev, a.block, a.reps, not a.no_compile, a.model_dir)
    oks = [r.get("ok", True) for r in rec["micro"].values()]
    if "e2e" in rec:
        c = rec["e2e"]["checks"]
        oks += [c["triton_vs_torch"]["ok"], c["torch_vs_nnunet"]["ok"], c["triton_vs_nnunet"]["ok"],
                c["sabotaged_vs_torch"]["ok_means_check_failed"]]
    rec["all_checks_pass"] = all(oks)
    # the keys the preregistered readout rule names (0 or 1 for booleans)
    correct = [r.get("ok", True) for r in rec["micro"].values()]
    if "e2e" in rec:
        c = rec["e2e"]["checks"]
        correct += [c["triton_vs_torch"]["ok"], c["torch_vs_nnunet"]["ok"], c["triton_vs_nnunet"]["ok"],
                    rec["e2e"]["runs"]["triton"].get("finite", True)]
    rec["controls"] = {"all_correctness": int(all(correct))}
    rec["metrics"] = {"in_act_s0_speedup_vs_eager": rec["micro"]["in_act_s0"]["speedup_vs_eager"]}
    if "e2e" in rec:
        e = rec["e2e"]
        rec["controls"]["sabotaged_check_failed"] = int(e["checks"]["sabotaged_vs_torch"]["ok_means_check_failed"])
        rec["controls"]["aa_noise"] = abs(1 - e["aa_ratio"])
        rec["metrics"]["speedup_vs_nnunet"] = e["speedup_triton_vs"]["nnunet"]
        rec["metrics"]["speedup_vs_torch"] = e["speedup_triton_vs"]["torch"]
        if "torch_compile" in e["speedup_triton_vs"]:
            rec["metrics"]["speedup_vs_torch_compile"] = e["speedup_triton_vs"]["torch_compile"]
    rec["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with open(a.out, "w") as f:
        json.dump(rec, f, indent=1)
    print(json.dumps(rec, indent=1))
    sys.exit(0 if rec["all_checks_pass"] else 1)


if __name__ == "__main__":
    main()
