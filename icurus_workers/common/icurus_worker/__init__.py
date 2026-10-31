"""Shared runtime for the three ICURUS Kaggle model workers (Terra, Helios, Cosmos).

Implements the worker protocol of ICU-BE-003 Section 11: six endpoints under /v1, Bearer token plus
HMAC request signatures, asynchronous tasks with idempotent submission, lazy model loading with one
lock per GPU, and inputs and outputs passed by reference so imagery never crosses the tunnel.
"""

__version__ = "1.0.0"
PROTOCOL_VERSION = "1"
