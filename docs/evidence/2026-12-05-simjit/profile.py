"""Profile of a kit.scrollfast block and a kit.simfarm item (run: KIT_SIM_JIT=0|1 python profile.py REPO_ROOT)."""
import cProfile, pstats, sys, io, os, time, json
sys.path.insert(0, sys.argv[1])
from kit.scrollfast import FastScroll2
from kit import simfarm as sf
def top(pr, n=12):
    st = pstats.Stats(pr); st.sort_stats("tottime")
    rows = []
    tot = st.total_tt
    for (f, l, name), (cc, nc, tt, ct, _) in sorted(st.stats.items(), key=lambda kv: -kv[1][2])[:n]:
        rows.append({"function": f"{os.path.basename(f)}:{l}({name})", "calls": nc, "tottime_s": round(tt, 3), "share": round(tt / tot, 3)})
    return round(tot, 3), rows
out = {}
sc = FastScroll2({"shape": [64, 320, 320], "seed": 3}); sc.prepare(); sc.textures(); sc.scan_block(0, 8, 100, 116, 100, 116)
pr = cProfile.Profile(); pr.enable(); sc.scan_block(0, 64, 64, 192, 64, 192, with_ink=True); pr.disable()
out["scrollfast_block_64x128x128"] = dict(zip(("total_s", "top"), top(pr)))
spec = {"name": "p", "kind": "patches", "items": 1, "seed": 2, "format": "npz", "set": {"shape": [64, 256, 256]},
        "patch": {"size": 32, "per_item": 8, "truth": ["contact", "uvw"]}}
s = sf.load_spec(spec)
it = {"id": "i000000", "index": 0, "over": sf.draw(s, 0)}
pr = cProfile.Profile(); pr.enable(); sf.render_patches(s, it); pr.disable()
out["simfarm_item_8_patches_32"] = dict(zip(("total_s", "top"), top(pr)))
out["jit"] = os.environ.get("KIT_SIM_JIT", "1")
print(json.dumps(out, indent=1))
