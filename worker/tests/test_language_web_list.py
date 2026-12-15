"""T-307: the web's DETECTABLE_LANGUAGES (apps/web/src/lib/artwork/describe.ts) is exactly what the detector can name.

A market language the detector cannot name is never listed as Missing from file, so a language added to CANDIDATES
without the web list would withhold that market, and one dropped from CANDIDATES but kept on the web would let the
screen call a file's panel missing when the detector simply cannot see it."""
import re
from pathlib import Path

from nutrivo_worker.extraction.language import CANDIDATES

DESCRIBE = Path(__file__).resolve().parents[2] / "apps/web/src/lib/artwork/describe.ts"


def test_T307_web_detectable_languages_match_the_detector():
    from lingua import Language

    source = DESCRIBE.read_text()
    block = re.search(r"DETECTABLE_LANGUAGES[^=]*=\s*new Set\(\[(.*?)\]\)", source, re.DOTALL)
    assert block, "DETECTABLE_LANGUAGES not found in describe.ts"
    web = set(re.findall(r'"([a-z]{2})"', block[1]))
    detector = {getattr(Language, n).iso_code_639_1.name.lower() for n in CANDIDATES}
    assert web == detector
    assert "mt" not in web
