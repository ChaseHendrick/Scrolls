#!/usr/bin/env python3
"""winddir: one command from a scroll's public surface prediction and center line to its winding direction.

  python3 scripts/spiralsense/winddir.py --scroll PHerc0343 --out p0343.json --spec spiral-inputs.json
  python3 scripts/spiralsense/winddir.py --m7 M7.zarr --line CENTER_LINE.json --out out.json

It runs the slice-chain rule of slicechains.py (unchanged) and works out what that script asks you for:
- the sheet pitch, per plane, from the radial autocorrelation of the prediction along 48 rays;
- the z range, from the center line;
- the pyramid level: predictions made at CT level 0 are read at their level 1, those made at CT level 2 at level 0.
Every plane is also tracked mirrored, with those votes flipped. The answer is CW, ACW or abstain.

Two checks can take a call back:
- mirror: the plain and the mirrored planes must give opposite answers;
- shuffled: each plane is cut into 12 wedges put back in a random order, which breaks the spiral. If the
  shuffled planes still give the same answer, the call is withdrawn. --no-control skips it, and the output says so.

--scroll looks up the two inputs in winding-directions.csv beside this file. --spec writes the required part of the
input manifest villa's spiral fit reads (spiral-inputs.json) with the center line beside it as umbilicus.json; it writes
nothing when the answer is abstain, and never writes over an existing file.
Geometry only. It reads no ink, and its answer is model output, not catalog truth.
"""
import argparse
import csv
import http.client
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numcodecs  # noqa: E402
import numpy as np  # noqa: E402
import slicechains as sc  # noqa: E402

TABLE = os.path.join(HERE, 'winding-directions.csv')
R_L0, N_WEDGES, SEED = 1500.0, 12, 20261220
MIN_VOTES, MIN_SHARE = 5, 0.8


def read(path, missing_ok=False):
    """Bytes of a local path or an http(s) URL; None for a missing one when missing_ok."""
    if not re.match(r'https?://', path):
        if missing_ok and not os.path.exists(path):
            return None
        with open(path, 'rb') as f:
            return f.read()
    err = None
    for k in range(5):
        try:
            with urllib.request.urlopen(path, timeout=90) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                if missing_ok:
                    return None
                raise
            err = e
        except (OSError, http.client.HTTPException) as e:  # a cut-off body is an HTTPException
            err = e
        time.sleep(2 * (k + 1))
    raise RuntimeError(f'could not read {path}: {err}')


def open_m7(url):
    """(zarr level, CT level-0 voxels per pixel, .zarray) of a binary surface prediction."""
    url = url.rstrip('/')
    level, scale = (0, 4) if '-L2-' in url.rsplit('/', 1)[-1] else (1, 2)
    raw = read(f'{url}/{level}/.zarray', missing_ok=True)
    if raw is None:
        raise SystemExit(f'winddir: no surface prediction at {url} (no {level}/.zarray)')
    return level, scale, json.loads(raw)


def fetch(url, level, scale, meta, line, z):
    """The binary plane round the center line at level-0 height z, and the center in its pixels."""
    sh, ch = meta['shape'], meta['chunks']
    sep = meta.get('dimension_separator', '.')
    cz, oz = divmod(z // scale, ch[0])
    cx, cy = sc.centre_at(line, z)
    x0 = max(0, int((cx - R_L0) / scale) // ch[2])
    x1 = min((sh[2] - 1) // ch[2], int((cx + R_L0) / scale) // ch[2])
    y0 = max(0, int((cy - R_L0) / scale) // ch[1])
    y1 = min((sh[1] - 1) // ch[1], int((cy + R_L0) / scale) // ch[1])
    codec = numcodecs.get_codec(meta['compressor']) if meta.get('compressor') else None
    cells = [(j, i) for j in range(y0, y1 + 1) for i in range(x0, x1 + 1)]

    def get(c):
        b = read(f'{url}/{level}/' + sep.join(map(str, (cz, *c))), missing_ok=True)
        return None if b is None else np.frombuffer(codec.decode(b) if codec else b, np.uint8).reshape(ch)[oz].copy()

    with ThreadPoolExecutor(16) as ex:
        got = list(ex.map(get, cells))
    img = np.zeros(((y1 - y0 + 1) * ch[1], (x1 - x0 + 1) * ch[2]), np.uint8)
    for (j, i), a in zip(cells, got):
        if a is not None:
            img[(j - y0) * ch[1]:(j - y0 + 1) * ch[1], (i - x0) * ch[2]:(i - x0 + 1) * ch[2]] = a
    return img, cx / scale - x0 * ch[2], cy / scale - y0 * ch[1]


def pitch_px(img, cx, cy):
    """Median first autocorrelation peak along 48 rays, in pixels, or None. It carries no direction."""
    lags, rmax = [], int(min(R_L0 / 2, max(img.shape)))
    for a in np.linspace(0, 2 * math.pi, 48, endpoint=False):
        r = np.arange(20, rmax)
        x, y = (cx + r * np.cos(a)).astype(int), (cy + r * np.sin(a)).astype(int)
        ok = (x >= 0) & (x < img.shape[1]) & (y >= 0) & (y < img.shape[0])
        p = (img[y[ok], x[ok]] > 0).astype(float)
        if len(p) < 70 or p.sum() < 10:
            continue
        p -= p.mean()
        ac = np.correlate(p, p, 'full')[len(p) - 1:]
        for k in range(4, 60):
            if ac[k] > ac[k - 1] and ac[k] >= ac[k + 1] and ac[k] > 0:
                lags.append(k)
                break
    return float(np.median(lags)) if lags else None


def shuffle_wedges(img, cx, cy, z):
    """The plane with its 12 wedges round the center put in a seeded random order."""
    rng, n = np.random.default_rng(SEED + int(z)), N_WEDGES
    perm = rng.permutation(n)
    while np.all(perm == np.arange(n)):
        perm = rng.permutation(n)
    h, w = img.shape
    yy, xx = np.mgrid[:h, :w].astype(float)
    dest = (np.mod(np.arctan2(yy - cy, xx - cx), 2 * math.pi) // (2 * math.pi / n)).astype(int) % n
    rot = (np.argsort(perm)[dest] - dest) * (2 * math.pi / n)
    c, s = np.cos(rot), np.sin(rot)
    xi = np.round(cx + (xx - cx) * c - (yy - cy) * s).astype(int)
    yi = np.round(cy + (xx - cx) * s + (yy - cy) * c).astype(int)
    ok = (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
    out = np.zeros_like(img)
    out[ok] = img[yi[ok], xi[ok]]
    return out


def votes(img, cx, cy, pitch, r_px):
    """[plain CW, plain ACW, mirrored CW, mirrored ACW] for one plane."""
    out = []
    for im, x in ((img, cx), (img[:, ::-1], img.shape[1] - 1 - cx)):
        vs = [q['vote'] for q in sc.plane_chains(im, x, cy, pitch, r_px=r_px)]
        out += [vs.count('CW'), vs.count('ACW')]
    return out


def one_plane(job):
    url, level, scale, meta, line, z, control = job
    img, cx, cy = fetch(url, level, scale, meta, line, z)
    pitch = pitch_px(img, cx, cy) or 9.0
    row = {'z': z, 'pitch_px': pitch, 'votes': votes(img, cx, cy, pitch, R_L0 / scale)}
    if control:
        row['shuffled'] = votes(shuffle_wedges(img, cx, cy, z), cx, cy, pitch, R_L0 / scale)
    return row


def decide(cw, acw):
    n = cw + acw
    return None if n < MIN_VOTES or max(cw, acw) / n < MIN_SHARE else ('CW' if cw > acw else 'ACW')


def verdict(rows, control=True):
    """The pooled call with both checks applied, from per-plane rows."""
    p = np.sum([r['votes'] for r in rows], axis=0) if rows else np.zeros(4, int)
    cw, acw = int(p[0] + p[3]), int(p[1] + p[2])
    raw, reason = decide(cw, acw), None
    res = {'CW': cw, 'ACW': acw, 'planes': len(rows), 'planes_voting': sum(1 for r in rows if sum(r['votes']))}
    if raw is None:
        reason = (f'{cw + acw} votes, fewer than {MIN_VOTES}' if cw + acw < MIN_VOTES
                  else f'the larger side holds {max(cw, acw) / (cw + acw):.2f} of the votes, under {MIN_SHARE}')
    # the side with more votes, plain planes against mirrored ones: they must differ
    res['mirror_flips'] = bool((p[0] > p[1] and p[3] > p[2]) or (p[1] > p[0] and p[2] > p[3]))
    if raw and not res['mirror_flips']:
        reason = 'the mirrored planes did not give the opposite answer'
    if control:
        s = np.sum([r['shuffled'] for r in rows], axis=0) if rows else np.zeros(4, int)
        res['shuffled'] = {'CW': int(s[0] + s[3]), 'ACW': int(s[1] + s[2])}
        if raw and not reason and decide(*res['shuffled'].values()) == raw:
            reason = 'the shuffled planes gave the same answer'
    else:
        res['shuffled'] = 'not run'
    share = max(cw, acw) / (cw + acw) if cw + acw else 0.0
    return {'call': raw if raw and not reason else 'abstain',
            'confidence': ('high' if cw + acw >= 20 and share >= 0.9 else 'moderate') if raw and not reason else None,
            'reason': reason, **res}


def plan_z(line, planes, shape_z, scale, z_max=None):
    lo, hi = max(0, int(min(p[0] for p in line))), int(max(p[0] for p in line))
    if z_max is not None:
        hi = min(hi, int(z_max) - 1)
    if hi - lo < 10:
        return []
    return [z for z in sorted({int(z) for z in np.linspace(lo, hi, planes + 2)[1:-1]}) if z // scale < shape_z]


def lookup(scroll):
    """The table row to run for a scroll or a volume id: the first with both inputs."""
    with open(TABLE, newline='', encoding='utf-8') as f:
        rows = [r for r in csv.DictReader(f) if scroll.lower() in (r['scroll'].lower(), r['volume'])]
    if not rows:
        raise SystemExit(f'winddir: {scroll} is not in {os.path.basename(TABLE)}; give --m7 and --line')
    for r in rows:
        if r['m7'] and r['center_line']:
            return r
    raise SystemExit(f'winddir: no public surface prediction and center line listed for {scroll}; '
                     'give --m7 and --line')


def write_spec(path, call, volume, scroll, voxel_um, line):
    """The required fields of villa's spiral-inputs.json, with the center line beside it as umbilicus.json."""
    umb = os.path.join(os.path.dirname(os.path.abspath(path)), 'umbilicus.json')
    with open(umb, 'x', encoding='utf-8') as f:
        json.dump({'control_points': [{'z': z, 'y': y, 'x': x} for z, y, x in line]}, f, indent=1)
    with open(path, 'x', encoding='utf-8') as f:
        json.dump({'schema_version': 1, 'volume_uuid': volume,
                   'scroll': {'name': scroll, 'voxel_size_um': voxel_um, 'spiral_outward_sense': call},
                   'umbilicus': {'path': 'umbilicus.json'}}, f, indent=2)


def build_parser():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--scroll', help='scroll or volume id listed in winding-directions.csv, such as PHerc0343')
    ap.add_argument('--m7', help='path or URL of the binary m7 surface prediction zarr')
    ap.add_argument('--line', help='path or URL of the center line (umbilicus) in the same volume')
    ap.add_argument('--planes', type=int, default=400, help='z planes sampled (default 400, as tested; fewer planes abstain more often)')
    ap.add_argument('--z-max', type=int, help='read only planes below this level-0 z (default: z_max in the table, if any)')
    ap.add_argument('--no-control', action='store_true', help='skip the shuffled check (about twice as fast)')
    ap.add_argument('--workers', type=int, default=min(4, os.cpu_count() or 1), help='planes at once')
    ap.add_argument('--out', help='write the full result JSON here')
    ap.add_argument('--spec', help="write the required part of villa's spiral-inputs.json here when there is a call")
    ap.add_argument('--name', help='scroll name for --spec (default: from the table)')
    ap.add_argument('--voxel-um', type=float, help='level-0 voxel size for --spec (default: from the table)')
    return ap


def main(argv=None):
    if sys.stdout.isatty():  # the Scrolls look; plain when piped
        try:
            sys.path.insert(0, os.path.join(HERE, '..', '..'))
            from kit import termstyle
            termstyle.script()
        except ImportError:
            pass
    ap = build_parser()
    a = ap.parse_args(argv)
    if bool(a.scroll) == bool(a.m7 and a.line) or bool(a.m7) != bool(a.line):
        ap.error('give --scroll, or both --m7 and --line')
    if a.planes < 1 or a.workers < 1:
        ap.error('--planes and --workers must be at least 1')
    row = lookup(a.scroll) if a.scroll else {'scroll': '', 'volume': '', 'm7': a.m7, 'center_line': a.line}
    name, voxel = a.name or row['scroll'], a.voxel_um or float(row.get('voxel_um') or 0)
    if a.spec:
        if not name or not voxel:
            ap.error('--spec needs --name and --voxel-um for inputs that are not in the table')
        umb = os.path.join(os.path.dirname(os.path.abspath(a.spec)), 'umbilicus.json')
        for p in (a.spec, umb):
            if os.path.exists(p):
                ap.error(f'{p} exists; --spec does not write over files')
    for p in filter(None, (a.out, a.spec)):  # before the long run, not after it
        if not os.path.isdir(os.path.dirname(os.path.abspath(p))):
            ap.error(f'the folder of {p} does not exist')
    url, line_path = row['m7'].rstrip('/'), row['center_line']
    m = re.match(r'(\d{14})-', url.rsplit('/', 1)[-1])
    volume = row['volume'] or (m.group(1) if m else '')
    if a.z_max is None and row.get('z_max'):
        a.z_max = int(row['z_max'])
    line = parse_line(read(line_path).decode())
    level, scale, meta = open_m7(url)
    zs = plan_z(line, a.planes, meta['shape'][0], scale, a.z_max)
    if not zs:
        raise SystemExit('winddir: the center line and --z-max leave no planes to read')
    t0, rows = time.time(), []
    jobs = [(url, level, scale, meta, line, z, not a.no_control) for z in zs]
    with ProcessPoolExecutor(a.workers) as ex:
        for k, r in enumerate(ex.map(one_plane, jobs), 1):
            rows.append(r)
            if k % 20 == 0 or k == len(jobs):
                print(f'PROGRESS {k}/{len(jobs)}', file=sys.stderr, flush=True)
    res = {'tool': 'winddir 1.1', 'scroll': row['scroll'], 'volume': volume, 'm7': url, 'center_line': line_path,
           **verdict(rows, not a.no_control), 'secs': round(time.time() - t0, 1)}
    print(json.dumps({k: v for k, v in res.items() if k not in ('m7', 'center_line')}))
    if a.out:
        with open(a.out, 'w', encoding='utf-8') as f:
            json.dump({**res, 'rows': rows}, f, indent=1)
    if a.spec:
        if res['call'] == 'abstain':
            print('winddir: no call, so no spec was written', file=sys.stderr)
        else:
            write_spec(a.spec, res['call'], volume, name, voxel, line)
    return 0


def parse_line(text):
    """slicechains' center line formats, from text."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'line')
        with open(p, 'w', encoding='utf-8') as f:
            f.write(text)
        return sc.load_line(p)


if __name__ == '__main__':
    sys.exit(main())
