"""scrollperf: fast paths for 3D CT inference and data movement.

Three parts, each usable alone:

- scrollperf.kernels: fused Triton kernels for sliding-window 3D segmentation inference (patch gather with CT
  normalization, instance norm with residual add and LeakyReLU, Gaussian-weighted blend, finalize to uint8).
- scrollperf.stream: a streaming reader for chunked OME-Zarr volumes over HTTP, with a sustained-throughput benchmark.
- scrollperf.loader: a sharded data loader whose global sample order is a pure function of (seed, epoch), split exactly
  across nodes, GPUs and workers, and resumable from any step.
"""
__version__ = "0.1.0"
