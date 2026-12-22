"""Sharded, exactly repeatable data loading for 3D patch training and inference.

The global sample order of an epoch is a pure function of (n, seed, epoch). It comes from a keyed Feistel network
over a power of four domain with cycle walking, written in fixed width 64 bit integer arithmetic. Looking up the
sample at any position costs O(1) time and memory, so an index space of 10**10 samples never needs a materialized
permutation, and the order is the same on every machine, operating system and numpy version. No random number
generator stream is used for the order or for augmentation.

Layout of an epoch. With n samples and a global batch of B, the epoch has steps_per_epoch steps. Under the
"drop_last" policy that is n // B steps and the last n % B samples of the permutation are skipped. Under the "pad"
policy it is ceil(n / B) steps and the missing positions wrap around to the start of the same permutation, so
position p >= n holds the sample at position (p - n) % n.

Sharding. The world has nodes x gpus_per_node GPU ranks and each rank has some workers. Rank r of W takes global
positions r, r + W, r + 2W, ... of every global batch, so the union over ranks at each step is exactly the global
batch. Workers of one rank split the work by step: worker w of K builds whole rank batches for the steps
w, w + K, w + 2K, ... of that rank's step sequence, and the consumer receives them in step order. The order therefore
does not depend on the number of workers, and when B is unchanged it does not depend on W either: only which rank
sees which part of each global batch changes.

Resuming. Loader state is (seed, epoch, step), where step is the next step to be yielded. Restoring it reproduces
exactly the batches an uninterrupted run would yield from that step on.
"""
from __future__ import annotations

import hashlib
import os
import sys
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Iterator, Sequence

import numpy as np

__all__ = [
    "FeistelPermutation",
    "GlobalOrder",
    "PatchDataset",
    "ShardedLoader",
    "ShardedTorchLoader",
    "TorchShardedIterable",
    "detect_rank_world",
    "order_digest",
    "mix64",
    "POLICIES",
    "ORDER_VERSION",
]

ORDER_VERSION = 1
POLICIES = ("drop_last", "pad")

_M64 = (1 << 64) - 1
_GOLDEN = 0x9E3779B97F4A7C15
_C1 = 0xBF58476D1CE4E5B9
_C2 = 0x94D049BB133111EB


# Integer mixing. Python ints masked to 64 bits for scalars, uint64 arrays (which wrap modulo 2**64) for vectors.


def mix64(x: int) -> int:
    """SplitMix64 finalizer on a Python int, masked to 64 bits."""
    z = x & _M64
    z = ((z ^ (z >> 30)) * _C1) & _M64
    z = ((z ^ (z >> 27)) * _C2) & _M64
    return z ^ (z >> 31)


def _mix64_np(z: np.ndarray) -> np.ndarray:
    z = z.astype(np.uint64, copy=True)
    z ^= z >> np.uint64(30)
    z *= np.uint64(_C1)
    z ^= z >> np.uint64(27)
    z *= np.uint64(_C2)
    z ^= z >> np.uint64(31)
    return z


def _fold_seed(seed: int) -> int:
    if seed < 0:
        raise ValueError("seed must be a nonnegative integer")
    s = mix64(0x5C5011F5)
    while True:
        s = mix64(s ^ (seed & _M64))
        seed >>= 64
        if seed == 0:
            return s


def _key(seed: int, epoch: int, domain: int) -> int:
    """64 bit key for one (seed, epoch) and one purpose (domain 1 for the order, 2 for augmentation)."""
    return mix64(_fold_seed(seed) ^ mix64((epoch & _M64) + domain * _GOLDEN))


class FeistelPermutation:
    """A keyed bijection of [0, n) with O(1) lookups in both directions.

    It is a balanced Feistel network on 2h bits (the smallest even width with 2**(2h) >= n, at least 2 bits), so
    the domain is at most four times n, and cycle walking maps it onto [0, n). The expected number of network
    evaluations per lookup is below four.
    """

    def __init__(self, n: int, seed: int, epoch: int = 0, rounds: int = 8):
        n = int(n)
        if n < 1:
            raise ValueError("n must be at least 1")
        if n > (1 << 64):
            raise ValueError("n must be at most 2**64")
        if rounds < 4:
            raise ValueError("use at least 4 rounds")
        self.n = n
        self.seed = int(seed)
        self.epoch = int(epoch)
        bits = max(2, (n - 1).bit_length())
        bits += bits & 1
        self.half = bits // 2
        self.mask = (1 << self.half) - 1
        base = _key(self.seed, self.epoch, 1)
        self.keys = [mix64(base + (r + 1) * _GOLDEN) for r in range(rounds)]
        self._keys_np = [np.uint64(k) for k in self.keys]

    def __len__(self) -> int:
        return self.n

    def _enc(self, x: int) -> int:
        h, m = self.half, self.mask
        left, right = x >> h, x & m
        for k in self.keys:
            left, right = right, left ^ (mix64(right ^ k) & m)
        return (left << h) | right

    def _dec(self, y: int) -> int:
        h, m = self.half, self.mask
        left, right = y >> h, y & m
        for k in reversed(self.keys):
            left, right = right ^ (mix64(left ^ k) & m), left
        return (left << h) | right

    def index_at(self, i: int) -> int:
        """The sample at permutation position i (scalar, pure Python)."""
        i = int(i)
        if not 0 <= i < self.n:
            raise IndexError(i)
        y = self._enc(i)
        while y >= self.n:
            y = self._enc(y)
        return y

    __getitem__ = index_at

    def position_of(self, j: int) -> int:
        """Inverse lookup: the position at which sample j appears."""
        j = int(j)
        if not 0 <= j < self.n:
            raise IndexError(j)
        x = self._dec(j)
        while x >= self.n:
            x = self._dec(x)
        return x

    def _enc_np(self, x: np.ndarray) -> np.ndarray:
        h = np.uint64(self.half)
        m = np.uint64(self.mask)
        left, right = x >> h, x & m
        for k in self._keys_np:
            left, right = right, left ^ (_mix64_np(right ^ k) & m)
        return (left << h) | right

    def take(self, positions: Any) -> np.ndarray:
        """Vectorized index_at for an array of positions. Returns int64."""
        pos = np.asarray(positions, dtype=np.int64)
        if pos.size and (pos.min() < 0 or pos.max() >= self.n):
            raise IndexError("position out of range")
        y = self._enc_np(pos.astype(np.uint64).ravel())
        n = np.uint64(self.n)
        todo = np.nonzero(y >= n)[0]
        while todo.size:
            y[todo] = self._enc_np(y[todo])
            todo = todo[y[todo] >= n]
        return y.astype(np.int64).reshape(pos.shape)


class GlobalOrder:
    """The epoch layout: which sample sits at each (epoch, step, slot), and how it splits over ranks."""

    def __init__(self, n: int, global_batch: int, seed: int = 0, policy: str = "drop_last", rounds: int = 8):
        if policy not in POLICIES:
            raise ValueError(f"policy must be one of {POLICIES}")
        if global_batch < 1:
            raise ValueError("global_batch must be at least 1")
        if n < 1:
            raise ValueError("n must be at least 1")
        self.n = int(n)
        self.global_batch = int(global_batch)
        self.seed = int(seed)
        self.policy = policy
        self.rounds = rounds
        if policy == "drop_last":
            self.steps_per_epoch = self.n // self.global_batch
        else:
            self.steps_per_epoch = -(-self.n // self.global_batch)
        self.epoch_positions = self.steps_per_epoch * self.global_batch
        self.dropped_per_epoch = max(0, self.n - self.epoch_positions)
        self.padded_per_epoch = max(0, self.epoch_positions - self.n)
        self._perm_cache: dict[int, FeistelPermutation] = {}
        self._lock = threading.Lock()

    def __getstate__(self) -> dict:
        state = self.__dict__.copy()
        state["_perm_cache"] = {}
        del state["_lock"]
        return state

    def __setstate__(self, state: dict) -> None:
        self.__dict__.update(state)
        self._lock = threading.Lock()

    def perm(self, epoch: int) -> FeistelPermutation:
        with self._lock:
            p = self._perm_cache.get(epoch)
            if p is None:
                if len(self._perm_cache) > 4:
                    self._perm_cache.clear()
                p = FeistelPermutation(self.n, self.seed, epoch, self.rounds)
                self._perm_cache[epoch] = p
            return p

    def index_at(self, epoch: int, position: int) -> int:
        """Scalar lookup of the sample at an epoch position, including the pad wrap."""
        if not 0 <= position < self.epoch_positions:
            raise IndexError(position)
        if position >= self.n:
            position = (position - self.n) % self.n
        return self.perm(epoch).index_at(position)

    def index_at_global(self, global_position: int) -> tuple[int, int]:
        """(epoch, sample) for a position counted from the start of epoch 0."""
        if self.epoch_positions == 0:
            raise IndexError("empty epoch")
        epoch, pos = divmod(int(global_position), self.epoch_positions)
        return epoch, self.index_at(epoch, pos)

    def batch_positions(self, step: int, rank: int = 0, world: int = 1) -> np.ndarray:
        self._check(step, rank, world)
        start = step * self.global_batch
        return np.arange(start + rank, start + self.global_batch, world, dtype=np.int64)

    def global_batch_indices(self, epoch: int, step: int) -> np.ndarray:
        """All samples of one global step, in slot order."""
        return self.rank_indices(epoch, step, 0, 1)

    def rank_indices(self, epoch: int, step: int, rank: int, world: int) -> np.ndarray:
        """Samples for rank `rank` of `world` at one step: slots rank, rank + world, ... of the global batch."""
        pos = self.batch_positions(step, rank, world)
        wrap = pos >= self.n
        if wrap.any():
            pos = pos.copy()
            pos[wrap] = (pos[wrap] - self.n) % self.n
        return self.perm(epoch).take(pos)

    def _check(self, step: int, rank: int, world: int) -> None:
        if world < 1 or not 0 <= rank < world:
            raise ValueError("need 0 <= rank < world")
        if self.global_batch % world:
            raise ValueError(f"global_batch {self.global_batch} is not divisible by world {world}")
        if not 0 <= step < self.steps_per_epoch:
            raise IndexError(f"step {step} outside [0, {self.steps_per_epoch})")

    def iter_steps(self, epoch: int, step: int, end_epoch: int | None, max_batches: int | None = None
                   ) -> Iterator[tuple[int, int]]:
        """(epoch, step) pairs from a start state until end_epoch (exclusive; None runs forever)."""
        if self.steps_per_epoch == 0:
            return
        count = 0
        while end_epoch is None or epoch < end_epoch:
            if max_batches is not None and count >= max_batches:
                return
            yield epoch, step
            count += 1
            step += 1
            if step >= self.steps_per_epoch:
                epoch, step = epoch + 1, 0

    def describe(self) -> dict:
        return {
            "order_version": ORDER_VERSION,
            "n": self.n,
            "global_batch": self.global_batch,
            "seed": self.seed,
            "policy": self.policy,
            "rounds": self.rounds,
            "steps_per_epoch": self.steps_per_epoch,
            "dropped_per_epoch": self.dropped_per_epoch,
            "padded_per_epoch": self.padded_per_epoch,
        }


def order_digest(index_batches: Sequence[Any]) -> str:
    """sha256 of the concatenated indices (as little endian int64) in the given order."""
    h = hashlib.sha256()
    for b in index_batches:
        h.update(np.asarray(b, dtype="<i8").tobytes())
    return h.hexdigest()


def detect_rank_world() -> tuple[int, int, int]:
    """(rank, world, local_rank): torch.distributed if initialized, else RANK/WORLD_SIZE/LOCAL_RANK, else (0, 1, 0)."""
    torch = sys.modules.get("torch")
    if torch is not None:
        dist = getattr(torch, "distributed", None)
        if dist is not None and dist.is_available() and dist.is_initialized():
            rank, world = dist.get_rank(), dist.get_world_size()
            return rank, world, int(os.environ.get("LOCAL_RANK", rank))
    if "RANK" in os.environ and "WORLD_SIZE" in os.environ:
        rank, world = int(os.environ["RANK"]), int(os.environ["WORLD_SIZE"])
        return rank, world, int(os.environ.get("LOCAL_RANK", rank))
    return 0, 1, 0


# Datasets.


def _triple(v: Any) -> tuple[int, int, int]:
    if np.isscalar(v):
        return (int(v),) * 3
    t = tuple(int(a) for a in v)
    if len(t) != 3:
        raise ValueError("need one or three values")
    return t  # type: ignore[return-value]


class PatchDataset:
    """Patches of fixed size from one or more 3D volumes.

    Samples are patch origins (volume_id, z, y, x) on a regular grid with the given stride (default: the patch
    size), or an explicit origin array of shape (N, 4). The grid is decoded arithmetically, so it never needs to be
    materialized. A volume is anything with a 3D `shape` and numpy style slicing: a numpy array, a numpy memmap or a
    zarr array.

    With augment=True each sample gets flips and a rot90 chosen from a hash of (seed, epoch, global index) only,
    so the result does not depend on the worker, rank or thread that builds it. rot90 is used only in planes where
    the two patch sides are equal, so the patch shape never changes.
    """

    def __init__(self, volumes: Any, patch_size: Any, stride: Any = None, origins: Any = None,
                 augment: bool = False, dtype: Any = None):
        if hasattr(volumes, "shape") and len(volumes.shape) == 3:
            volumes = [volumes]
        self.volumes = list(volumes)
        if not self.volumes:
            raise ValueError("need at least one volume")
        for v in self.volumes:
            if len(v.shape) != 3:
                raise ValueError("volumes must be 3D")
        self.patch_size = _triple(patch_size)
        self.stride = _triple(stride if stride is not None else self.patch_size)
        self.augment = bool(augment)
        self.dtype = np.dtype(dtype) if dtype is not None else np.dtype(self.volumes[0].dtype)
        p = self.patch_size
        self._square_planes = [pl for pl in ((1, 2), (0, 2), (0, 1)) if p[pl[0]] == p[pl[1]]]
        if origins is not None:
            o = np.asarray(origins, dtype=np.int64)
            if o.ndim != 2 or o.shape[1] != 4:
                raise ValueError("origins must have shape (N, 4)")
            self._origins = o
            self._grid = None
            self._n = len(o)
        else:
            self._origins = None
            grids = []
            for v in self.volumes:
                g = tuple(max(0, (int(d) - pp) // s + 1) for d, pp, s in zip(v.shape, p, self.stride))
                grids.append(g)
            self._grid = np.asarray(grids, dtype=np.int64)
            counts = [int(g[0]) * int(g[1]) * int(g[2]) for g in grids]
            self._starts = np.cumsum([0] + counts, dtype=np.int64)
            self._n = int(sum(counts))

    def __len__(self) -> int:
        return self._n

    @property
    def patch_nbytes(self) -> int:
        return int(np.prod(self.patch_size)) * self.dtype.itemsize

    def origins(self, indices: Any) -> np.ndarray:
        """(len, 4) int64 array of (volume_id, z, y, x) for the given sample indices."""
        idx = np.asarray(indices, dtype=np.int64).ravel()
        if idx.size and (idx.min() < 0 or idx.max() >= self._n):
            raise IndexError("sample index out of range")
        if self._origins is not None:
            return self._origins[idx]
        vol = np.searchsorted(self._starts, idx, side="right") - 1
        local = idx - self._starts[vol]
        g = self._grid[vol]
        x = local % g[:, 2]
        rest = local // g[:, 2]
        y = rest % g[:, 1]
        z = rest // g[:, 1]
        s = self.stride
        return np.stack([vol, z * s[0], y * s[1], x * s[2]], axis=1)

    def origin(self, index: int) -> tuple[int, int, int, int]:
        return tuple(int(a) for a in self.origins([index])[0])  # type: ignore[return-value]

    def aug_code(self, index: int, epoch: int, seed: int) -> int:
        """64 bit hash that fixes the augmentation of one sample in one epoch."""
        return mix64(_key(seed, epoch, 2) ^ mix64(int(index) & _M64))

    def _apply_aug(self, patch: np.ndarray, code: int) -> np.ndarray:
        if self._square_planes:
            k = (code >> 3) & 3
            plane = self._square_planes[(code >> 5) % len(self._square_planes)]
            if k:
                patch = np.rot90(patch, k=k, axes=plane)
        for ax in range(3):
            if (code >> ax) & 1:
                patch = np.flip(patch, axis=ax)
        return patch

    def read(self, origin: Sequence[int]) -> np.ndarray:
        v, z, y, x = (int(a) for a in origin)
        pz, py, px = self.patch_size
        return np.asarray(self.volumes[v][z:z + pz, y:y + py, x:x + px])

    def sample(self, index: int, epoch: int = 0, seed: int = 0) -> np.ndarray:
        """One patch, augmented when augment=True."""
        out = np.empty(self.patch_size, dtype=self.dtype)
        self._fill(out, int(index), self.origin(index), epoch, seed)
        return out

    def _fill(self, out: np.ndarray, index: int, origin: Sequence[int], epoch: int, seed: int) -> None:
        patch = self.read(origin)
        if patch.shape != self.patch_size:
            raise ValueError(f"patch at {tuple(origin)} has shape {patch.shape}, expected {self.patch_size}")
        if self.augment:
            patch = self._apply_aug(patch, self.aug_code(index, epoch, seed))
        out[...] = patch

    def get_batch(self, indices: Any, epoch: int = 0, seed: int = 0) -> np.ndarray:
        """(len, pz, py, px) array of patches for the given sample indices."""
        idx = np.asarray(indices, dtype=np.int64).ravel()
        out = np.empty((len(idx),) + self.patch_size, dtype=self.dtype)
        orgs = self.origins(idx)
        for j, (i, o) in enumerate(zip(idx, orgs)):
            self._fill(out[j], int(i), o, epoch, seed)
        return out

    def __getitem__(self, index: int) -> np.ndarray:
        return self.sample(index)


def build_batch(dataset: Any, indices: np.ndarray, epoch: int, seed: int) -> np.ndarray:
    """Patches for one batch: dataset.get_batch if present, else dataset.sample, else dataset[i]."""
    if hasattr(dataset, "get_batch"):
        return dataset.get_batch(indices, epoch=epoch, seed=seed)
    if hasattr(dataset, "sample"):
        return np.stack([np.asarray(dataset.sample(int(i), epoch=epoch, seed=seed)) for i in indices])
    return np.stack([np.asarray(dataset[int(i)]) for i in indices])


# Loaders.


class _Stateful:
    order: GlobalOrder

    def _init_state(self, dataset: Any, global_batch: int, seed: int, epochs: int | None, policy: str,
                    rank: int | None, world: int | None) -> None:
        self.dataset = dataset
        self.order = GlobalOrder(len(dataset), global_batch, seed, policy)
        if rank is None or world is None:
            r, w, _ = detect_rank_world()
            rank = r if rank is None else rank
            world = w if world is None else world
        if global_batch % world:
            raise ValueError(f"global_batch {global_batch} is not divisible by world {world}")
        if not 0 <= rank < world:
            raise ValueError("need 0 <= rank < world")
        self.rank, self.world = int(rank), int(world)
        self.epochs = epochs
        self.epoch = 0
        self.step = 0

    @property
    def seed(self) -> int:
        return self.order.seed

    @property
    def rank_batch(self) -> int:
        return self.order.global_batch // self.world

    def state_dict(self) -> dict:
        """Resumable state. step is the next step to be yielded."""
        return {
            "order_version": ORDER_VERSION,
            "seed": self.order.seed,
            "epoch": self.epoch,
            "step": self.step,
            "n": self.order.n,
            "global_batch": self.order.global_batch,
            "policy": self.order.policy,
        }

    def load_state_dict(self, state: dict) -> None:
        """Restore state. World size and worker count may differ from the run that saved it."""
        mine = self.state_dict()
        for key in ("order_version", "n", "global_batch", "policy"):
            if key in state and state[key] != mine[key]:
                raise ValueError(f"state {key}={state[key]!r} does not match this loader ({mine[key]!r})")
        if int(state["seed"]) != self.order.seed:
            self.order = GlobalOrder(self.order.n, self.order.global_batch, int(state["seed"]), self.order.policy)
        self.epoch = int(state["epoch"])
        self.step = int(state["step"])
        if self.order.steps_per_epoch and self.step >= self.order.steps_per_epoch:
            self.epoch, self.step = self.epoch + 1, 0

    def _advance(self, epoch: int, step: int) -> None:
        step += 1
        if step >= self.order.steps_per_epoch:
            epoch, step = epoch + 1, 0
        self.epoch, self.step = epoch, step


class ShardedLoader(_Stateful):
    """Pure numpy loader: yields (batch, indices) for this rank, in step order, using a thread pool.

    num_threads threads build whole rank batches; up to num_threads * prefetch batches are in flight. rank and
    world default to detect_rank_world(). epochs is the epoch to stop before (None runs forever).
    """

    def __init__(self, dataset: Any, global_batch: int, *, seed: int = 0, epochs: int | None = 1,
                 policy: str = "drop_last", rank: int | None = None, world: int | None = None,
                 num_threads: int = 2, prefetch: int = 2, max_batches: int | None = None):
        self._init_state(dataset, global_batch, seed, epochs, policy, rank, world)
        self.num_threads = max(0, int(num_threads))
        self.prefetch = max(1, int(prefetch))
        self.max_batches = max_batches

    def _make(self, epoch: int, step: int) -> tuple[np.ndarray, np.ndarray]:
        idx = self.order.rank_indices(epoch, step, self.rank, self.world)
        return build_batch(self.dataset, idx, epoch, self.order.seed), idx

    def __iter__(self) -> Iterator[tuple[np.ndarray, np.ndarray]]:
        steps = self.order.iter_steps(self.epoch, self.step, self.epochs, self.max_batches)
        if self.num_threads == 0:
            for e, s in steps:
                item = self._make(e, s)
                self._advance(e, s)
                yield item
            return
        depth = self.num_threads * self.prefetch
        with ThreadPoolExecutor(self.num_threads, thread_name_prefix="scrollperf-loader") as pool:
            pending: deque = deque()
            try:
                for e, s in steps:
                    pending.append((e, s, pool.submit(self._make, e, s)))
                    if len(pending) >= depth:
                        pe, ps, fut = pending.popleft()
                        item = fut.result()
                        self._advance(pe, ps)
                        yield item
                while pending:
                    pe, ps, fut = pending.popleft()
                    item = fut.result()
                    self._advance(pe, ps)
                    yield item
            finally:
                for _, _, fut in pending:
                    fut.cancel()


# Torch integration. torch is imported only when one of these names is used.

_torch_iterable_cls = None


def _make_torch_iterable_cls():
    global _torch_iterable_cls
    if _torch_iterable_cls is not None:
        return _torch_iterable_cls
    import torch
    from torch.utils.data import IterableDataset, get_worker_info

    class TorchShardedIterable(IterableDataset):
        """IterableDataset yielding (tensor batch, int64 index tensor) for one rank.

        Inside a DataLoader worker it takes every num_workers-th step of the rank's step sequence, starting at its
        worker id. With DataLoader(batch_size=None) the main process receives the batches in step order.
        """

        def __init__(self, dataset: Any, order: GlobalOrder, rank: int, world: int, epoch: int, step: int,
                     epochs: int | None, max_batches: int | None = None):
            self.dataset = dataset
            self.order = order
            self.rank, self.world = rank, world
            self.start = (epoch, step)
            self.epochs = epochs
            self.max_batches = max_batches

        def __iter__(self):
            info = get_worker_info()
            wid, nw = (info.id, info.num_workers) if info is not None else (0, 1)
            steps = self.order.iter_steps(self.start[0], self.start[1], self.epochs, self.max_batches)
            for k, (e, s) in enumerate(steps):
                if k % nw != wid:
                    continue
                idx = self.order.rank_indices(e, s, self.rank, self.world)
                batch = build_batch(self.dataset, idx, e, self.order.seed)
                yield torch.from_numpy(np.ascontiguousarray(batch)), torch.from_numpy(idx)

    TorchShardedIterable.__module__ = __name__
    TorchShardedIterable.__qualname__ = "TorchShardedIterable"
    _torch_iterable_cls = TorchShardedIterable
    globals()["TorchShardedIterable"] = TorchShardedIterable
    return TorchShardedIterable


def __getattr__(name: str):
    if name == "TorchShardedIterable":
        return _make_torch_iterable_cls()
    raise AttributeError(name)


class ShardedTorchLoader(_Stateful):
    """torch DataLoader over TorchShardedIterable, with state_dict / load_state_dict.

    Yields (tensor batch, int64 index tensor). pin_memory is applied when CUDA is available (pin_memory_effective
    records it). Worker count may change between save and resume; so may world size if global_batch is unchanged.
    """

    def __init__(self, dataset: Any, global_batch: int, *, seed: int = 0, epochs: int | None = 1,
                 policy: str = "drop_last", rank: int | None = None, world: int | None = None,
                 num_workers: int = 2, pin_memory: bool = True, prefetch_factor: int | None = 2,
                 max_batches: int | None = None, multiprocessing_context: Any = None):
        self._init_state(dataset, global_batch, seed, epochs, policy, rank, world)
        import torch
        self.num_workers = int(num_workers)
        self.pin_memory_effective = bool(pin_memory and torch.cuda.is_available())
        self.prefetch_factor = prefetch_factor
        self.max_batches = max_batches
        self.multiprocessing_context = multiprocessing_context

    def dataloader(self):
        from torch.utils.data import DataLoader
        cls = _make_torch_iterable_cls()
        it = cls(self.dataset, self.order, self.rank, self.world, self.epoch, self.step, self.epochs,
                 self.max_batches)
        kw: dict = {"batch_size": None, "num_workers": self.num_workers, "pin_memory": self.pin_memory_effective}
        if self.num_workers > 0:
            kw["prefetch_factor"] = self.prefetch_factor
            if self.multiprocessing_context is not None:
                kw["multiprocessing_context"] = self.multiprocessing_context
        return DataLoader(it, **kw)

    def __iter__(self):
        steps = self.order.iter_steps(self.epoch, self.step, self.epochs, self.max_batches)
        for (e, s), item in zip(steps, self.dataloader()):
            self._advance(e, s)
            yield item
