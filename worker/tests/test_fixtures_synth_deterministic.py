"""DB-15 (issue #8): the synthetic fixture generator is byte-deterministic, so fixture hashes are stable."""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

GENERATE = Path(__file__).resolve().parents[2] / "fixtures" / "synth" / "generate.py"


def _hashes(out: Path) -> dict[str, str]:
    subprocess.run([sys.executable, str(GENERATE), "--out", str(out)], check=True, capture_output=True)
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.iterdir())}


@pytest.mark.skipif(not (shutil.which("gs") and shutil.which("pdftoppm")), reason="needs ghostscript and poppler")
def test_db15_two_generations_give_identical_sha256(tmp_path):
    first, second = _hashes(tmp_path / "a"), _hashes(tmp_path / "b")
    assert len([n for n in first if n.endswith(".pdf")]) == 7
    assert first == second
