"""Import villa's autoreg_mesh model and inference code from a villa checkout without its heavy package imports.

villa's ``vesuvius/__init__.py`` and ``autoreg_mesh/__init__.py`` pull in data loaders, zarr readers and training
code. The model and the inference loop need only torch and numpy, so this registers the parent packages as bare
modules that point at the checkout. Three things the check never calls are replaced by functions that refuse to run:
``vc_reader.tifxyz`` (saving), ``autoreg_mesh.dataset`` (collating a single sample) and the DINO backbone. It is for
check.py and the tests; a program that has villa installed needs only autoreg_kv.py.

    import villa_stub; villa_stub.install('/path/to/villa/vesuvius/src')
"""
from __future__ import annotations

import os
import sys
import types


def _pkg(name, path):
    m = types.ModuleType(name)
    m.__path__ = [path]
    sys.modules[name] = m
    return m


def install(src=None):
    """Make ``vesuvius.neural_tracing.autoreg_mesh`` importable from ``src``, a checkout's vesuvius/src folder."""
    src = src or os.environ.get('VILLA_SRC')
    if not src or not os.path.isdir(os.path.join(src, 'vesuvius', 'neural_tracing', 'autoreg_mesh')):
        raise FileNotFoundError('villa source not found: pass the vesuvius/src folder of a villa checkout or set '
                                'VILLA_SRC')
    v = os.path.join(src, 'vesuvius')
    _pkg('vesuvius', v)
    _pkg('vesuvius.neural_tracing', os.path.join(v, 'neural_tracing'))
    _pkg('vesuvius.neural_tracing.autoreg_mesh', os.path.join(v, 'neural_tracing', 'autoreg_mesh'))
    _pkg('vesuvius.models', os.path.join(v, 'models'))
    _pkg('vesuvius.models.build', os.path.join(v, 'models', 'build'))
    _pkg('vesuvius.models.build.pretrained_backbones', os.path.join(v, 'models', 'build', 'pretrained_backbones'))
    if 'vesuvius.models.build.pretrained_backbones.dinov2' not in sys.modules:
        # The DINO backbone pulls in villa's whole network builder. These checks feed vol_tokens (the model's
        # documented alternative input), so the backbone is never built.
        dn = types.ModuleType('vesuvius.models.build.pretrained_backbones.dinov2')

        def build_dinov2_backbone(*_a, **_k):
            raise NotImplementedError('villa_stub: pass vol_tokens, or import villa normally to use the DINO backbone')
        dn.build_dinov2_backbone = build_dinov2_backbone
        sys.modules[dn.__name__] = dn
    ds = types.ModuleType('vesuvius.neural_tracing.autoreg_mesh.dataset')

    def autoreg_mesh_collate(_items):
        raise NotImplementedError('villa_stub: pass a collated batch')
    ds.autoreg_mesh_collate = autoreg_mesh_collate
    sys.modules[ds.__name__] = ds
    if 'vc_reader' not in sys.modules:
        vc = _pkg('vc_reader', os.path.join(src, '_missing_vc_reader'))
        tx = types.ModuleType('vc_reader.tifxyz')

        def _no(*_a, **_k):
            raise NotImplementedError('villa_stub: vc_reader is not installed, so tifxyz saving is unavailable')
        tx.write = _no
        tx.Surface = _no
        vc.tifxyz = tx
        sys.modules['vc_reader.tifxyz'] = tx
    from vesuvius.neural_tracing.autoreg_mesh import infer, model  # noqa: F401
    return src
