"""Decode villa's autoreg_mesh model without running it again from the start at every step.

villa's ``vesuvius.neural_tracing.autoreg_mesh.infer.infer_autoreg_mesh`` emits one vertex of the mesh per step. At
every step it runs the whole decoder over the prompt and every vertex so far, and projects the volume memory into keys
and values anew. The mask is causal, and a token's embedding and rotary position depend on that token alone, so what
the decoder computed for earlier tokens never changes. This module computes it once and keeps it:

* the prompt runs through the decoder once, and each layer keeps its self-attention keys and values;
* each new vertex runs through the decoder alone and attends to what was kept;
* the keys and values of the volume memory and the pointer keys are computed once per call.

The ids and offset bins are villa's. The positions can differ by floating point rounding, since sums run over other
array shapes; check.py measures by how much.

    from autoreg_kv import infer_autoreg_mesh_cached
    result = infer_autoreg_mesh_cached(model, batch, max_steps=None, stop_probability_threshold=0.5)

It returns the dict of ``infer_autoreg_mesh`` for one sample, always takes the likeliest id (villa's greedy=True) and
writes no file; its ``saved_tifxyz_path`` is None.

The token loop, the heads and the last step (``generate_cached``, ``CachedDecoder.heads``, ``_result``) follow villa's
infer.py and model.py, https://github.com/ScrollPrize/villa, whose license follows.
"""
# MIT License
#
# Copyright (c) 2024 Vesuvius Challenge
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
from __future__ import annotations

import numpy as np
import torch
import torch.nn.functional as F


def _villa():
    """villa's autoreg_mesh modules (imported lazily so this file loads without villa)."""
    from vesuvius.neural_tracing.autoreg_mesh import infer as vinfer
    from vesuvius.neural_tracing.autoreg_mesh import model as vmodel
    from vesuvius.models.build.pretrained_backbones.rope import apply_rotary_embedding
    return vinfer, vmodel, apply_rotary_embedding


class _Cache:
    """Per-layer self-attention keys and values (B, heads, T, head_dim), the key-valid mask (B, T), and the per-layer
    rotated cross-attention keys and values of the volume memory."""

    def __init__(self, n_layers):
        self.k = [None]*n_layers
        self.v = [None]*n_layers
        self.key_valid = None
        self.mem_k = [None]*n_layers
        self.mem_v = [None]*n_layers


def _self_attn(block_attn, x, coords, cache, layer, new_valid, apply_rope, rope_fn, prefix_causal):
    """One self-attention call over new tokens ``x`` (B, T, D), appending their keys and values to ``cache``.

    ``prefix_causal``: the new tokens are the first ones (the prompt), so they attend causally among themselves;
    otherwise there is exactly one new token, which attends to every kept valid key and itself."""
    B, T, D = x.shape
    H, hd = block_attn.num_heads, block_attn.head_dim
    qkv = block_attn.qkv(x).reshape(B, T, 3, H, hd).permute(2, 0, 3, 1, 4)
    q, k, v = qkv.unbind(0)
    sin, cos = rope_fn(block_attn.rope, coords)
    q = apply_rope(q, (sin, cos)).type_as(v)
    k = apply_rope(k, (sin, cos)).type_as(v)
    q = q*block_attn.scale
    if cache.k[layer] is None:
        cache.k[layer], cache.v[layer] = k, v
    else:
        cache.k[layer] = torch.cat([cache.k[layer], k], 2)
        cache.v[layer] = torch.cat([cache.v[layer], v], 2)
    K, V = cache.k[layer], cache.v[layer]
    valid = cache.key_valid  # already includes the new tokens
    L = K.shape[2]
    if prefix_causal:
        allowed = torch.tril(torch.ones((T, L), dtype=torch.bool, device=x.device))[None, None] & valid[:, None, None, :]
    else:
        allowed = valid[:, None, None, :].expand(B, 1, T, L)
    mask = torch.zeros((B, 1, T, L), dtype=x.dtype, device=x.device).masked_fill(~allowed, float('-inf'))
    out = F.scaled_dot_product_attention(q, K, V, attn_mask=mask, dropout_p=0.0, is_causal=False)
    return block_attn.proj(out.transpose(1, 2).reshape(B, T, D))


def _cross_attn(block_cross, x, coords, mem_k, mem_v, apply_rope, shared_rope_fn, mem_coords):
    B, T, D = x.shape
    H, hd = block_cross.num_heads, block_cross.head_dim
    q = block_cross.q_proj(x).reshape(B, T, H, hd).transpose(1, 2)
    if block_cross.use_rope:
        (q_sin, q_cos), _ = shared_rope_fn(block_cross.rope, coords, mem_coords[:, :1])
        q = apply_rope(q, (q_sin, q_cos)).type_as(mem_v)
    q = q*block_cross.scale
    out = F.scaled_dot_product_attention(q, mem_k, mem_v, attn_mask=None, dropout_p=0.0, is_causal=False)
    return block_cross.out_proj(out.transpose(1, 2).reshape(B, T, D))


def _memory_kv(block_cross, memory, mem_coords, apply_rope, shared_rope_fn):
    B, M, D = memory.shape
    H, hd = block_cross.num_heads, block_cross.head_dim
    k = block_cross.k_proj(memory).reshape(B, M, H, hd).transpose(1, 2)
    v = block_cross.v_proj(memory).reshape(B, M, H, hd).transpose(1, 2)
    if block_cross.use_rope:
        # In eval the shared rope applies no augmentation, so key rotations depend on the memory coordinates only.
        _, (k_sin, k_cos) = shared_rope_fn(block_cross.rope, mem_coords[:, :1], mem_coords)
        k = apply_rope(k, (k_sin, k_cos)).type_as(v)
    return k, v


class CachedDecoder:
    """Incremental decoder over one encoded volume. ``model`` must be in eval mode."""

    def __init__(self, model, memory_tokens, memory_patch_centers):
        if model.training:
            raise ValueError('CachedDecoder needs model.eval(): in training mode the rotary positions are random')
        _, vmodel, apply_rope = _villa()
        self.vmodel, self.apply_rope = vmodel, apply_rope
        self.model = model
        self.memory = memory_tokens
        self.mem_coords = memory_patch_centers
        self.cache = _Cache(len(model.blocks))
        for i, block in enumerate(model.blocks):
            if block.cross_attn is not None:
                self.cache.mem_k[i], self.cache.mem_v[i] = _memory_kv(
                    block.cross_attn, memory_tokens, memory_patch_centers, apply_rope,
                    vmodel._batched_shared_rope_from_coords)
        m = model
        if m.coarse_prediction_mode == 'joint_pointer':
            self.pointer_k = F.normalize(m.pointer_key(memory_tokens), dim=-1)
        else:
            zm, ym, xm = m._factorized_axis_memory(memory_tokens)
            self.pointer_kz = F.normalize(m.pointer_key_z(zm), dim=-1)
            self.pointer_ky = F.normalize(m.pointer_key_y(ym), dim=-1)
            self.pointer_kx = F.normalize(m.pointer_key_x(xm), dim=-1)

    def feed(self, emb, coords, valid, prefix=False):
        """Run new tokens (B, T, D) through every block; returns their final-norm hidden states."""
        c = self.cache
        c.key_valid = valid if c.key_valid is None else torch.cat([c.key_valid, valid], 1)
        x = emb
        vm = self.vmodel
        for i, block in enumerate(self.model.blocks):
            x = x+_self_attn(block.self_attn, block.norm1(x), coords, c, i, valid, self.apply_rope,
                             vm._batched_rope_from_coords, prefix)
            if block.cross_attn is not None:
                x = x+_cross_attn(block.cross_attn, block.norm2(x), coords, c.mem_k[i], c.mem_v[i], self.apply_rope,
                                  vm._batched_shared_rope_from_coords, self.mem_coords)
            x = x+block.ffn(block.norm3(x))
            x = x*valid.unsqueeze(-1).to(dtype=x.dtype)
        return self.model.final_norm(x)

    def heads(self, hidden):
        """The model's prediction heads on hidden states (B, T, D), as in ``forward_from_encoded``."""
        m = self.model
        T = m.pointer_temperature
        if m.coarse_prediction_mode == 'joint_pointer':
            q = F.normalize(m.pointer_query(hidden), dim=-1)
            coarse_logits = torch.einsum('btd,bnd->btn', q, self.pointer_k)/T
            pred = coarse_logits.argmax(-1)
            z, y, x = m._unflatten_coarse_ids(pred)
            coarse = dict(coarse_logits=coarse_logits, coarse_axis_logits=None, pred_coarse_ids=pred,
                          pred_coarse_axis_ids=dict(z=z, y=y, x=x))
        else:
            zl = torch.einsum('btd,bzd->btz', F.normalize(m.pointer_query_z(hidden), dim=-1), self.pointer_kz)/T
            yl = torch.einsum('btd,byd->bty', F.normalize(m.pointer_query_y(hidden), dim=-1), self.pointer_ky)/T
            xl = torch.einsum('btd,bxd->btx', F.normalize(m.pointer_query_x(hidden), dim=-1), self.pointer_kx)/T
            z, y, x = zl.argmax(-1), yl.argmax(-1), xl.argmax(-1)
            coarse = dict(coarse_logits=None, coarse_axis_logits=dict(z=zl, y=yl, x=xl),
                          pred_coarse_ids=m._flatten_coarse_axis_ids(z, y, x), pred_coarse_axis_ids=dict(z=z, y=y, x=x))
        max_bins = max(m.offset_num_bins)
        offset_logits = m.offset_head(hidden).reshape(hidden.shape[0], hidden.shape[1], 3, max_bins)
        return dict(coarse, offset_logits=offset_logits, stop_logits=m.stop_head(hidden).squeeze(-1),
                    pred_refine_residual=m.position_refine_head(hidden))


def _gen_token(model, memory_tokens, direction_id, coarse_id, offset_bins, xyz, strip_coord, start, device):
    """Embedding (1, 1, D) and rotary coordinates (1, 1, 3) of one generation-side token, as
    ``_build_teacher_forced_generation_inputs`` builds it (the start token carries the prompt anchor)."""
    vmodel = _villa()[1]
    token_type = torch.tensor([[vmodel.START_TOKEN_TYPE if start else vmodel.GENERATED_TOKEN_TYPE]], device=device)
    emb, coords = model._build_input_embeddings(
        coarse_ids=torch.tensor([[coarse_id]], dtype=torch.long, device=device),
        offset_bins=torch.tensor([[offset_bins]], dtype=torch.long, device=device),
        xyz=xyz.reshape(1, 1, 3).to(device=device, dtype=torch.float32),
        strip_coords=strip_coord.reshape(1, 1, -1),
        direction_id=direction_id,
        token_type=token_type,
        sequence_mask=torch.ones((1, 1), dtype=torch.bool, device=device),
        geometry_valid_mask=torch.ones((1, 1), dtype=torch.bool, device=device),
        memory_tokens=memory_tokens,
    )
    return emb, coords


@torch.no_grad()
def generate_cached(model, batch, *, max_steps=None, stop_probability_threshold=0.5):
    """The token loop of ``infer_autoreg_mesh``, keeping keys and values. ``batch``: a collated batch of size 1.

    Returns lists: coarse ids, coarse ids per axis, offset bins, xyz, bin center xyz and stop probabilities."""
    vinfer, vmodel, _ = _villa()
    device = next(model.parameters()).device
    volume = batch['volume'].to(device)
    vol_tokens = batch.get('vol_tokens')
    vol_tokens = None if vol_tokens is None else vol_tokens.to(device)
    prompt = {k: v.to(device) for k, v in batch['prompt_tokens'].items()}
    anchor = batch['prompt_anchor_xyz'].to(device)
    direction_id = batch['direction_id'].to(device)
    direction = batch['direction'][0]
    grid_shape = tuple(int(v) for v in batch['target_grid_shape'][0].tolist())
    total = int(grid_shape[0]*grid_shape[1])
    max_steps = total if max_steps is None else min(int(max_steps), total)
    if max_steps <= 0:
        raise ValueError('max_steps must be positive or None')

    encoded = model.encode_conditioning(volume, vol_tokens=vol_tokens)
    memory = encoded['memory_tokens']
    strip_coords = vinfer._build_target_strip_coords(direction, grid_shape, device=device)
    dec = CachedDecoder(model, memory, encoded['memory_patch_centers'])

    prompt_emb, prompt_coords = model._build_input_embeddings(
        coarse_ids=prompt['coarse_ids'], offset_bins=prompt['offset_bins'], xyz=prompt['xyz'],
        strip_coords=prompt['strip_coords'], direction_id=direction_id,
        token_type=torch.full_like(prompt['coarse_ids'], vmodel.PROMPT_TOKEN_TYPE), sequence_mask=prompt['mask'],
        geometry_valid_mask=prompt['valid_mask'], memory_tokens=memory)
    dec.feed(prompt_emb, prompt_coords, prompt['mask'].bool(), prefix=True)

    ignore = vmodel.IGNORE_INDEX
    out = dict(coarse=[], axes=dict(z=[], y=[], x=[]), offsets=[], xyz=[], bin_xyz=[], stop=[])
    prev = None  # (coarse_id, offset_bins, sampled_xyz) of the last generated vertex
    for step in range(max_steps):
        if prev is None:
            emb, coords = _gen_token(model, memory, direction_id, ignore, [ignore]*3, anchor[0], strip_coords[0],
                                     True, device)
        else:
            emb, coords = _gen_token(model, memory, direction_id, prev[0], prev[1], torch.as_tensor(prev[2]),
                                     strip_coords[step], False, device)
        hidden = dec.feed(emb, coords, torch.ones((1, 1), dtype=torch.bool, device=device))
        h = dec.heads(hidden)
        if model.coarse_prediction_mode == 'axis_factorized':
            ax = {a: int(vinfer._sample_from_logits(h['coarse_axis_logits'][a][0, 0], greedy=True).item())
                  for a in ('z', 'y', 'x')}
            coarse_id = int(model._flatten_coarse_axis_ids(*(torch.tensor(ax[a], device=device)
                                                             for a in ('z', 'y', 'x'))).item())
        else:
            coarse_id = int(vinfer._sample_from_logits(h['coarse_logits'][0, 0], greedy=True).item())
            ax = {a: int(h['pred_coarse_axis_ids'][a][0, 0].item()) for a in ('z', 'y', 'x')}
        bins = [int(vinfer._sample_from_logits(h['offset_logits'][0, 0, a, :nb], greedy=True).item())
                for a, nb in enumerate(model.offset_num_bins)]
        bin_xyz = model.decode_local_xyz(torch.tensor([[coarse_id]], device=device),
                                         torch.tensor(bins, device=device).view(1, 1, 3))[0, 0].cpu().numpy()
        xyz = bin_xyz+h['pred_refine_residual'][0, 0].cpu().numpy()
        stop = float(torch.sigmoid(h['stop_logits'][0, 0]).item())
        out['coarse'].append(coarse_id)
        for a in ('z', 'y', 'x'):
            out['axes'][a].append(ax[a])
        out['offsets'].append(bins)
        out['xyz'].append(xyz.astype(np.float32, copy=False))
        out['bin_xyz'].append(bin_xyz.astype(np.float32, copy=False))
        out['stop'].append(stop)
        prev = (coarse_id, bins, out['xyz'][-1])
        if stop_probability_threshold is not None and stop >= float(stop_probability_threshold):
            break
    return out


def infer_autoreg_mesh_cached(model, sample_or_batch, *, max_steps=None, stop_probability_threshold=0.5):
    """villa's ``infer_autoreg_mesh`` with greedy=True and no save_path: the same result dict."""
    vinfer, _, _ = _villa()
    was_training = bool(model.training)
    model.eval()
    try:
        batch = vinfer._to_single_batch(sample_or_batch)
        if int(batch['volume'].shape[0]) != 1:
            raise ValueError('infer_autoreg_mesh_cached expects a batch size of 1')
        g = generate_cached(model, batch, max_steps=max_steps, stop_probability_threshold=stop_probability_threshold)
        return _result(model, batch, g)
    finally:
        model.train(was_training)


def _result(model, batch, g):
    """The last part of villa's ``infer_autoreg_mesh``: the grids and the result dict."""
    vinfer, _, _ = _villa()
    direction = batch['direction'][0]
    grid_shape = tuple(int(v) for v in batch['target_grid_shape'][0].tolist())
    total = int(grid_shape[0]*grid_shape[1])
    local = np.asarray(g['xyz'], dtype=np.float32)
    cont = vinfer.deserialize_continuation_grid(vinfer._pad_predicted_xyz(local, total_vertices=total),
                                                direction=direction, grid_shape=grid_shape)
    cond = batch['conditioning_grid_local'][0].detach().cpu().numpy().astype(np.float32, copy=False)
    full = vinfer.deserialize_full_grid(cond, cont, direction=direction)
    mn = batch['min_corner'][0].detach().cpu().numpy().astype(np.float32, copy=False)
    bin_local = np.asarray(g['bin_xyz'], dtype=np.float32)
    cont_w, full_w = cont.copy(), full.copy()
    fc = np.isfinite(cont_w).all(-1)
    cont_w[fc] += mn
    ff = np.isfinite(full_w).all(-1)
    full_w[ff] += mn
    result = dict(
        predicted_coarse_ids=np.asarray(g['coarse'], dtype=np.int64),
        predicted_offset_bins=np.asarray(g['offsets'], dtype=np.int64),
        predicted_continuation_vertices_local=local, predicted_continuation_vertices_world=local+mn[None, :],
        predicted_bin_center_vertices_local=bin_local, predicted_bin_center_vertices_world=bin_local+mn[None, :],
        continuation_grid_local=cont, continuation_grid_world=cont_w, full_grid_local=full, full_grid_world=full_w,
        stop_probabilities=np.asarray(g['stop'], dtype=np.float32),
        saved_tifxyz_path=None)
    if str(getattr(model, 'coarse_prediction_mode', 'joint_pointer')) == 'axis_factorized':
        result['predicted_coarse_axis_ids'] = {a: np.asarray(v, dtype=np.int64) for a, v in g['axes'].items()}
    return result
