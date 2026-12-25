"""Compare autoreg_kv with villa's own autoreg_mesh inference loop on a made-up input, and time both.

Builds villa's AutoregMeshModel with random weights and a made-up prompt and volume memory, then runs villa's
infer_autoreg_mesh and infer_autoreg_mesh_cached on the same input with stopping off, so both emit every vertex.
Every id and offset bin must be the same, positions within 0.001 voxel and stop probabilities within 0.00001; only then
are the times printed. Random weights make no useful mesh: this checks the arithmetic, not the model.

    python3 scripts/tracerspeed/check.py --villa VILLA/vesuvius/src
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import villa_stub  # noqa: E402

MAX_XYZ = 1e-3      # voxels
MAX_STOP = 1e-5


def made_up_batch(model, *, grid=(8, 16), prompt=64, direction='left', seed=0, device='cpu'):
    """A collated batch of one sample with the keys villa's inference reads."""
    import numpy as np
    import torch
    from vesuvius.neural_tracing.autoreg_mesh.serialization import DIRECTION_TO_ID
    g = torch.Generator().manual_seed(seed)
    n_mem = int(np.prod(model.coarse_grid_shape))
    size = torch.tensor(model.input_shape, dtype=torch.float32)-1
    xyz = torch.rand(1, prompt, 3, generator=g)*size
    mask = torch.ones(1, prompt, dtype=torch.bool)
    if prompt > 4:
        mask[0, -2:] = False                    # padding on the right, as villa's collate pads
    h, w = grid
    cond = (h, 4) if direction in ('left', 'right') else (4, w)
    b = dict(
        volume=torch.zeros(1, 1, 1, 1, 1),
        vol_tokens=torch.randn(1, n_mem, model.memory_proj.in_features, generator=g),
        prompt_tokens=dict(
            coarse_ids=torch.randint(0, n_mem, (1, prompt), generator=g),
            offset_bins=torch.stack([torch.randint(0, n, (1, prompt), generator=g) for n in model.offset_num_bins], -1),
            xyz=xyz, strip_coords=torch.rand(1, prompt, 2, generator=g), mask=mask, valid_mask=mask.clone()),
        prompt_anchor_xyz=xyz[:, prompt//2],
        direction_id=torch.tensor([DIRECTION_TO_ID[direction]], dtype=torch.long),
        direction=[direction],
        target_grid_shape=torch.tensor([[h, w]]),
        conditioning_grid_local=torch.rand(1, *cond, 3, generator=g)*size,
        min_corner=torch.tensor([[100., 200., 300.]]),
        wrap_metadata=[{}],
    )
    return {k: (v.to(device) if torch.is_tensor(v) else v) for k, v in b.items()}


def compare(ref, new):
    """Whether new is ref: the same vertices, ids and bins, and the largest position and stop differences."""
    import numpy as np
    n = len(ref['predicted_coarse_ids'])
    rec = dict(vertices=n, same_ids=bool(np.array_equal(ref['predicted_coarse_ids'], new['predicted_coarse_ids'])),
               same_bins=bool(np.array_equal(ref['predicted_offset_bins'], new['predicted_offset_bins'])),
               max_xyz_diff=None, max_stop_diff=None)
    if n and n == len(new['predicted_coarse_ids']):
        a, b = (r['predicted_continuation_vertices_local'] for r in (ref, new))
        if np.isfinite(a).all() and np.isfinite(b).all():
            rec['max_xyz_diff'] = float(np.abs(a-b).max())
        a, b = (r['stop_probabilities'] for r in (ref, new))
        if np.isfinite(a).all() and np.isfinite(b).all():
            rec['max_stop_diff'] = float(np.abs(a-b).max())
    rec['pass'] = (rec['same_ids'] and rec['same_bins'] and rec['max_xyz_diff'] is not None
                   and rec['max_stop_diff'] is not None and rec['max_xyz_diff'] <= MAX_XYZ
                   and rec['max_stop_diff'] <= MAX_STOP)
    return rec


def run(villa, *, grid=(8, 16), prompt=64, direction='left', inputs=2, device='cpu', overrides=None):
    """The record of one check: a row per made-up input, and pass only when every row passes."""
    import torch
    villa_stub.install(villa)
    from vesuvius.neural_tracing.autoreg_mesh import config, infer, model
    import autoreg_kv
    cfg = config.validate_autoreg_mesh_config(dict(overrides or {}))
    both = dict(villa=infer.infer_autoreg_mesh, cached=autoreg_kv.infer_autoreg_mesh_cached)
    sync = torch.cuda.synchronize if str(device).startswith('cuda') else (lambda: None)
    rows = []
    for seed in range(inputs):
        torch.manual_seed(1000+seed)
        m = model.AutoregMeshModel(cfg)
        torch.nn.init.normal_(m.position_refine_head.weight, std=0.02)      # villa starts it at zero
        m = m.to(device).eval()
        kw = dict(direction=direction, device=device)
        if seed == 0:                                                       # warm-up, not timed
            for f in both.values():
                f(m, made_up_batch(m, grid=(2, 4), prompt=8, seed=99, **kw), stop_probability_threshold=None)
        batch, out, sec = made_up_batch(m, grid=grid, prompt=prompt, seed=seed, **kw), {}, {}
        for name in list(both)[::1 if seed % 2 == 0 else -1]:
            sync()
            t = time.perf_counter()
            out[name] = both[name](m, batch, stop_probability_threshold=None)
            sync()
            sec[name] = time.perf_counter()-t
        row = compare(out['villa'], out['cached'])
        if row['pass']:
            row.update(villa_s=round(sec['villa'], 4), cached_s=round(sec['cached'], 4))
        rows.append(row)
    return dict(device=str(device), torch=torch.__version__, threads=torch.get_num_threads(), grid=list(grid),
                prompt=prompt, direction=direction, coarse_mode=cfg['coarse_prediction_mode'], rows=rows,
                **{'pass': bool(rows) and all(r['pass'] for r in rows)})


def main(argv=None):
    ap = argparse.ArgumentParser(prog='check.py', description='Compare cached decoding with villa\'s loop and time both.')
    ap.add_argument('--villa', default=os.environ.get('VILLA_SRC'), help='vesuvius/src of a villa checkout '
                                                                        '(default: VILLA_SRC)')
    ap.add_argument('--grid', nargs=2, type=int, default=(8, 16), metavar=('H', 'W'), help='vertices to emit')
    ap.add_argument('--prompt', type=int, default=64, help='prompt tokens')
    ap.add_argument('--direction', default='left', choices=('left', 'right', 'up', 'down'), help='side to continue on')
    ap.add_argument('--inputs', type=int, default=2, help='made-up inputs, each with its own random weights')
    ap.add_argument('--device', default='cpu', help='torch device')
    ap.add_argument('--threads', type=int, help='torch CPU threads (default: torch\'s own)')
    ap.add_argument('--json', action='store_true', help='print the record as JSON')
    a = ap.parse_args(argv)
    if min(*a.grid, a.prompt, a.inputs, 1 if a.threads is None else a.threads) < 1:
        ap.error('--grid, --prompt, --inputs and --threads must be 1 or more')
    try:
        import torch
        if a.threads:
            torch.set_num_threads(a.threads)
        rec = run(a.villa, grid=tuple(a.grid), prompt=a.prompt, direction=a.direction, inputs=a.inputs, device=a.device)
    except (ImportError, OSError, RuntimeError, AssertionError, AttributeError, KeyError, TypeError, ValueError) as exc:
        # besides a missing torch or villa: a villa whose model has changed shape ends here, not in a wrong answer
        print(f'tracerspeed: {type(exc).__name__}: ' + ' '.join(str(exc).split()), file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(rec, allow_nan=False))
    else:
        for i, r in enumerate(rec['rows']):
            took = f"villa {r['villa_s']:.2f} s, cached {r['cached_s']:.2f} s" if r['pass'] else 'not timed'
            print(f"input {i}: {r['vertices']} vertices, same ids {r['same_ids']}, same bins {r['same_bins']}, "
                  f"largest difference {r['max_xyz_diff']} voxel, {'pass' if r['pass'] else 'FAIL'}; {took}")
    return 0 if rec['pass'] else 1


if __name__ == '__main__':
    sys.exit(main())
