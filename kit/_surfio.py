"""File rules shared by the surface checks (kit meshqa, meshqa certify, flatcheck, windrules, windstack) and by
traceqa, predaudit and cubescore.

check_outputs   called before any work: an output may not be a file of the input (by any name or link), may not be
                given twice, and may not replace an existing file unless the caller says overwrite.
blocks_cut      whether a TIFF's strips or tiles run past the end of the file: a reader that fills the missing part
                with zeros would have it measured as part of the surface.
"""

import os
from pathlib import Path

SURFACE_FILES = ("x.tif", "y.tif", "z.tif", "meta.json", "mask.tif")
CUT = "a strip or tile runs past the end of the file (cut file?)"


class OutputError(ValueError):
    """An output path that must not be written."""


def same_file(a, b):
    """True when two paths are one file: the same inode when both exist, else the same place with links resolved
    (letter case is ignored in the name of a file that does not exist yet)."""
    if os.path.exists(a) and os.path.exists(b):
        return os.path.samefile(a, b)
    a, b = os.path.realpath(a), os.path.realpath(b)
    if a == b:
        return True
    # a file still to be made: one folder can have two paths, and some disks take MASK.TIF for mask.tif
    (da, na), (db, nb) = os.path.split(a), os.path.split(b)
    return na.casefold() == nb.casefold() and os.path.isdir(da) and os.path.isdir(db) and os.path.samefile(da, db)


def _inside(path, folder):
    top, p = os.path.realpath(folder), os.path.realpath(path)
    return p == top or p.startswith(os.path.join(top, ""))


def check_outputs(outputs, inputs, overwrite=False):
    """Raise OutputError unless every path in `outputs` may be written. Empty outputs and inputs are skipped, and so
    are inputs that are URLs. An input folder that is a tifxyz (it has x.tif, y.tif or z.tif) protects its x, y, z and
    mask TIFFs and meta.json, whether they exist or not (a new mask.tif would change the surface); any other input
    folder, such as a zarr, protects everything in it."""
    outputs = [str(o) for o in outputs if o]
    inputs = [str(i) for i in inputs if i and "://" not in str(i)]
    for n, o in enumerate(outputs):
        for i in inputs:
            if os.path.isdir(i):
                surface = any(os.path.exists(os.path.join(i, f)) for f in SURFACE_FILES[:3])
                hit = any(same_file(o, os.path.join(i, f)) for f in SURFACE_FILES) if surface else _inside(o, i)
            else:
                hit = same_file(o, i)
            if hit:
                raise OutputError(f"{o}: an output may not replace a file of the input")
        if any(same_file(o, e) for e in outputs[:n]):
            raise OutputError(f"{o}: given for two outputs")
        if os.path.isdir(o):
            raise OutputError(f"{o}: is a folder, not a file to write")
        if os.path.islink(o):
            raise OutputError(f"{o}: is a link; give the file itself")
        if not os.path.isdir(os.path.dirname(os.path.abspath(o))):
            raise OutputError(f"{o}: its folder does not exist")
        if os.path.lexists(o) and not overwrite:
            raise OutputError(f"{o}: exists; pass --overwrite to replace it")


def blocks_cut(path, offsets, counts):
    """True when a strip or tile (offset, byte count) ends past the end of the file."""
    size = Path(path).stat().st_size
    return any(int(off) + int(cnt) > size for off, cnt in zip(offsets, counts))
