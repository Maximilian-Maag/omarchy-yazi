"""Load `bin/omarchy-yazi` as a module, so the tests can call its functions directly.

The CLI is a script without a `.py` suffix (it is what lands on PATH), so it is loaded by path rather
than imported by name. Importing it must not run anything: `main()` is behind the usual
`if __name__ == "__main__"` guard.
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import pathlib

REPO = pathlib.Path(__file__).resolve().parent.parent
CLI = REPO / "bin" / "omarchy-yazi"

_cached = None


def load():
    """The CLI module, loaded once per process."""
    global _cached
    if _cached is None:
        loader = importlib.machinery.SourceFileLoader("omarchy_yazi", str(CLI))
        spec = importlib.util.spec_from_loader("omarchy_yazi", loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        _cached = module
    return _cached
