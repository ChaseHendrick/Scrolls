"""Tests for scrollperf.loader. CPU only."""
import itertools
import os

import numpy as np
import pytest

from scrollperf.loader import (
    FeistelPermutation,
    GlobalOrder,
    PatchDataset,
    ShardedLoader,
    detect_rank_world,
    order_digest,
)


def _volume(shape=(20, 24, 28), dtype=np.uint16):
    size = int(np.prod(shape))
    v = (np.arange(size, dtype=np.uint64) * np.uint64(2654435761)) >> np.uint64(13)
    return (v % np.uint64(np.iinfo(dtype).max)).astype(dtype).reshape(shape)


def _collect(it):
    batches, idx = [], []
    for b, i in it:
        batches.append(np.asarray(b).copy())
        idx.append(np.asarray(i).copy())
    return batches, idx


# Permutation.

SIZES = [1, 2, 3, 4, 5, 7, 8, 13, 16, 17, 31, 32, 61, 64, 97, 127, 128, 255, 256, 257, 1000, 1024, 4099, 65536]


@pytest.mark.parametrize("n", SIZES)
def test_feistel_is_bijection(n):
    for seed, epoch in [(0, 0), (12345, 7)]:
        p = FeistelPermutation(n, seed, epoch)
        vec = p.take(np.arange(n))
        assert sorted(vec.tolist()) == list(range(n))
        sample = range(n) if n <= 300 else range(0, n, max(1, n // 300))
        for i in sample:
            j = p.index_at(i)
            assert j == vec[i]
            assert p.position_of(j) == i


def test_feistel_pinned_values():
    # These values fix the order. If a change alters them, every saved run order changes too: bump ORDER_VERSION.
    assert [FeistelPermutation(10, 0, 0)[i] for i in range(10)] == [8, 1, 4, 9, 2, 6, 0, 5, 7, 3]
    assert [FeistelPermutation(10, 0, 1)[i] for i in range(10)] == [3, 5, 0, 8, 4, 2, 1, 7, 6, 9]
    assert [FeistelPermutation(10, 1, 0)[i] for i in range(10)] == [8, 6, 5, 1, 3, 0, 9, 2, 7, 4]
    big = FeistelPermutation(10**10, 42, 3)
    assert [big[i] for i in range(5)] == [5152785456, 1166504612, 1809198192, 5774308050, 5746029612]
    assert big.take(np.arange(5)).tolist() == [5152785456, 1166504612, 1809198192, 5774308050, 5746029612]


def test_feistel_seed_and_epoch_change_order():
    n = 1000
    a = FeistelPermutation(n, 0, 0).take(np.arange(n))
    assert not np.array_equal(a, FeistelPermutation(n, 1, 0).take(np.arange(n)))
    assert not np.array_equal(a, FeistelPermutation(n, 0, 1).take(np.arange(n)))
    assert not np.array_equal(a, np.arange(n))
    huge = FeistelPermutation(1 << 70 >> 6, 5)  # 2**64, the largest domain
    j = huge.index_at(123)
    assert huge.position_of(j) == 123


# Sharding.

@pytest.mark.parametrize("policy", ["drop_last", "pad"])
def test_sharding_exact(policy):
    for n, world, mult in itertools.product([1, 2, 3, 7, 10, 33, 64, 100], [1, 2, 3, 4, 8], [1, 2, 3]):
        gb = world * mult
        order = GlobalOrder(n, gb, seed=n * 31 + world, policy=policy)
        if policy == "drop_last":
            assert order.steps_per_epoch == n // gb
        else:
            assert order.steps_per_epoch == -(-n // gb)
        seen = []
        for step in range(order.steps_per_epoch):
            full = order.global_batch_indices(1, step)
            # Independent scalar path.
            expect = [order.index_at(1, step * gb + j) for j in range(gb)]
            assert full.tolist() == expect
            parts = [order.rank_indices(1, step, r, world) for r in range(world)]
            assert all(len(p) == gb // world for p in parts)
            merged = np.empty(gb, dtype=np.int64)
            for r, p in enumerate(parts):
                merged[r::world] = p
            assert merged.tolist() == expect
            seen.extend(expect)
        if policy == "drop_last":
            assert len(set(seen)) == len(seen) == (n // gb) * gb
        else:
            assert set(seen) == set(range(n)) and len(seen) == order.steps_per_epoch * gb
            assert len(set(seen[:n])) == n
            assert order.padded_per_epoch == len(seen) - n


def test_sharding_rejects_uneven_world():
    order = GlobalOrder(100, 10, policy="drop_last")
    with pytest.raises(ValueError):
        order.rank_indices(0, 0, 0, 3)
    with pytest.raises(ValueError):
        ShardedLoader(PatchDataset(_volume(), 4), 10, rank=0, world=4)


def test_index_at_global():
    order = GlobalOrder(23, 5, seed=9, policy="pad")
    assert order.epoch_positions == 25
    for g in [0, 24, 25, 60]:
        e, s = order.index_at_global(g)
        assert e == g // 25 and s == order.index_at(e, g % 25)


# Dataset.

def test_patch_grid_decode_matches_enumeration():
    vols = [_volume((10, 12, 14)), _volume((9, 9, 9), np.uint8)]
    ds = PatchDataset(vols, (4, 5, 3), stride=(3, 4, 5))
    brute = []
    for v, vol in enumerate(vols):
        for z in range(0, vol.shape[0] - 4 + 1, 3):
            for y in range(0, vol.shape[1] - 5 + 1, 4):
                for x in range(0, vol.shape[2] - 3 + 1, 5):
                    brute.append((v, z, y, x))
    assert len(ds) == len(brute)
    assert [tuple(o) for o in ds.origins(np.arange(len(ds))).tolist()] == brute
    v, z, y, x = brute[-1]
    np.testing.assert_array_equal(ds.sample(len(ds) - 1).astype(np.uint16), vols[v][z:z + 4, y:y + 5, x:x + 3])


def test_patch_dataset_memmap_and_zarr(tmp_path):
    vol = _volume((16, 16, 16))
    mm = np.memmap(tmp_path / "v.raw", dtype=vol.dtype, mode="w+", shape=vol.shape)
    mm[:] = vol
    mm.flush()
    ref = PatchDataset(vol, 8).get_batch(np.arange(8))
    ro = np.memmap(tmp_path / "v.raw", dtype=vol.dtype, mode="r", shape=vol.shape)
    np.testing.assert_array_equal(PatchDataset(ro, 8).get_batch(np.arange(8)), ref)
    zarr = pytest.importorskip("zarr")
    z = zarr.create_array(store=str(tmp_path / "v.zarr"), shape=vol.shape, chunks=(8, 8, 8), dtype=vol.dtype)
    z[:] = vol
    np.testing.assert_array_equal(PatchDataset(zarr.open_array(str(tmp_path / "v.zarr"), mode="r"), 8)
                                  .get_batch(np.arange(8)), ref)


def test_augmentation_deterministic_and_valid():
    vol = _volume((24, 24, 24))
    ds = PatchDataset(vol, (8, 8, 8), stride=4, augment=True)
    raw = PatchDataset(vol, (8, 8, 8), stride=4)
    idx = np.arange(0, len(ds), 7)
    a = ds.get_batch(idx, epoch=2, seed=5)
    b = ds.get_batch(idx[::-1], epoch=2, seed=5)[::-1]
    np.testing.assert_array_equal(a, b)
    for j, i in enumerate(idx):
        np.testing.assert_array_equal(ds.sample(int(i), epoch=2, seed=5), a[j])
        r = raw.sample(int(i))
        # The patch is one of the 48 cube symmetries of the raw patch.
        cands = []
        for k, plane in itertools.product(range(4), [(1, 2), (0, 2), (0, 1)]):
            q = np.rot90(r, k, plane)
            for flips in itertools.product([0, 1], repeat=3):
                cands.append(np.flip(q, [ax for ax in range(3) if flips[ax]]) if any(flips) else q)
        assert any(np.array_equal(a[j], c) for c in cands)
    assert not np.array_equal(a, ds.get_batch(idx, epoch=3, seed=5))
    assert not np.array_equal(a, ds.get_batch(idx, epoch=2, seed=6))
    codes = {ds.aug_code(int(i), 2, 5) & 0x1F for i in range(len(ds))}
    assert len(codes) > 8
    flat = PatchDataset(vol, (4, 8, 6), augment=True)
    assert flat.get_batch(np.arange(len(flat)), epoch=1, seed=1).shape == (len(flat), 4, 8, 6)


# Loader: resume and elasticity.

def _ds():
    return PatchDataset(_volume((20, 24, 28)), (4, 6, 7), stride=(3, 4, 5), augment=True)


@pytest.mark.parametrize("policy", ["drop_last", "pad"])
def test_resume_equivalence(policy):
    ds = _ds()
    full_b, full_i = _collect(ShardedLoader(ds, 12, seed=3, epochs=3, policy=policy, rank=1, world=3))
    steps = GlobalOrder(len(ds), 12, policy=policy).steps_per_epoch
    assert len(full_i) == 3 * steps
    for k in [0, 1, steps - 1, steps, steps + 2, 3 * steps - 1]:
        first = ShardedLoader(ds, 12, seed=3, epochs=3, policy=policy, rank=1, world=3, max_batches=k)
        got = _collect(first)
        assert len(got[1]) == k
        state = first.state_dict()
        assert (state["epoch"], state["step"]) == divmod(k, steps)
        second = ShardedLoader(ds, 12, seed=0, epochs=3, policy=policy, rank=1, world=3, num_threads=3)
        second.load_state_dict(state)
        tail_b, tail_i = _collect(second)
        assert len(tail_i) == len(full_i) - k
        for x, y in zip(tail_i, full_i[k:]):
            np.testing.assert_array_equal(x, y)
        for x, y in zip(tail_b, full_b[k:]):
            np.testing.assert_array_equal(x, y)


def test_thread_count_does_not_change_order():
    ds = _ds()
    ref = _collect(ShardedLoader(ds, 8, seed=1, epochs=2, rank=0, world=2, num_threads=0))
    for nt, pf in [(1, 1), (3, 2), (5, 4)]:
        got = _collect(ShardedLoader(ds, 8, seed=1, epochs=2, rank=0, world=2, num_threads=nt, prefetch=pf))
        assert order_digest(got[1]) == order_digest(ref[1])
        assert all(np.array_equal(a, b) for a, b in zip(got[0], ref[0]))


def test_resume_after_gpu_count_change():
    ds = _ds()
    gb, k = 12, 5
    ref = [GlobalOrder(len(ds), gb, seed=4).global_batch_indices(0, s) for s in range(k, len(ds) // gb)]
    saver = ShardedLoader(ds, gb, seed=4, rank=0, world=2, max_batches=k)
    _collect(saver)
    state = saver.state_dict()
    per_rank = []
    for r in range(4):
        ld = ShardedLoader(ds, gb, seed=4, rank=r, world=4)
        ld.load_state_dict(state)
        per_rank.append(_collect(ld)[1])
    for s, want in enumerate(ref):
        merged = np.empty(gb, dtype=np.int64)
        for r in range(4):
            merged[r::4] = per_rank[r][s]
        np.testing.assert_array_equal(merged, want)
    with pytest.raises(ValueError):
        ShardedLoader(ds, 24, seed=4, rank=0, world=4).load_state_dict(state)


def test_detect_rank_world_env(monkeypatch):
    monkeypatch.setenv("RANK", "3")
    monkeypatch.setenv("WORLD_SIZE", "4")
    monkeypatch.setenv("LOCAL_RANK", "1")
    assert detect_rank_world() == (3, 4, 1)
    monkeypatch.delenv("RANK")
    assert detect_rank_world() == (0, 1, 0)


# Torch.

torch = pytest.importorskip("torch")
from scrollperf.loader import ShardedTorchLoader  # noqa: E402


def test_torch_dataloader_matches_pure_iterator():
    ds = _ds()
    ref_b, ref_i = _collect(ShardedLoader(ds, 8, seed=7, epochs=2, rank=1, world=2, num_threads=0))
    tl = ShardedTorchLoader(ds, 8, seed=7, epochs=2, rank=1, world=2, num_workers=2, prefetch_factor=2)
    got_b, got_i = _collect(tl)
    assert len(got_i) == len(ref_i)
    assert order_digest(got_i) == order_digest(ref_i)
    assert all(np.array_equal(a, b) for a, b in zip(got_b, ref_b))
    assert sorted(np.concatenate(got_i).tolist()) == sorted(np.concatenate(ref_i).tolist())


def test_torch_resume_with_different_worker_count():
    ds = _ds()
    ref = _collect(ShardedLoader(ds, 8, seed=2, epochs=2, rank=0, world=2, num_threads=0))[1]
    first = ShardedTorchLoader(ds, 8, seed=2, epochs=2, rank=0, world=2, num_workers=2, max_batches=7)
    head = _collect(first)[1]
    second = ShardedTorchLoader(ds, 8, seed=2, epochs=2, rank=0, world=2, num_workers=3)
    second.load_state_dict(first.state_dict())
    tail = _collect(second)[1]
    assert order_digest(head + tail) == order_digest(ref)


def _gloo_worker(rank, world, init_file, out_dir):
    import torch.distributed as dist
    dist.init_process_group("gloo", init_method=f"file://{init_file}", rank=rank, world_size=world)
    try:
        loader = ShardedTorchLoader(_ds(), 8, seed=11, epochs=1, num_workers=1, prefetch_factor=2)
        assert (loader.rank, loader.world) == (rank, world)
        idx = [i.numpy() for _, i in loader]
        np.save(os.path.join(out_dir, f"rank{rank}.npy"), np.stack(idx))
        dist.barrier()
    finally:
        dist.destroy_process_group()


def test_two_process_gloo(tmp_path):
    import torch.distributed as dist
    import torch.multiprocessing as mp
    if not dist.is_available():
        pytest.skip("torch.distributed unavailable")
    mp.spawn(_gloo_worker, args=(2, str(tmp_path / "init"), str(tmp_path)), nprocs=2, join=True)
    r0, r1 = np.load(tmp_path / "rank0.npy"), np.load(tmp_path / "rank1.npy")
    order = GlobalOrder(len(_ds()), 8, seed=11)
    assert r0.shape == r1.shape == (order.steps_per_epoch, 4)
    assert not set(r0.ravel().tolist()) & set(r1.ravel().tolist())
    for s in range(order.steps_per_epoch):
        merged = np.empty(8, dtype=np.int64)
        merged[0::2], merged[1::2] = r0[s], r1[s]
        np.testing.assert_array_equal(merged, order.global_batch_indices(0, s))
