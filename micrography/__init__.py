"""
Thin wrapper package.

This project keeps implementation under `src/micrography/` but we want
`python -m micrography` to work when run from `integrations/micrography/`.
"""

from __future__ import annotations

from pathlib import Path

# Allow importing submodules from `src/micrography`.
_src_pkg = Path(__file__).resolve().parents[1] / "src" / "micrography"
__path__.append(str(_src_pkg))

