"""Incident #662: the staging load image runs the Playwright that apps/web's lockfile pins.

scripts/load/Dockerfile starts from mcr.microsoft.com/playwright:v<version>-noble, whose /ms-playwright holds the
browsers of that one Playwright release. When the lockfile moves on (a Dependabot group bump) and the image does not,
every browser test in the Render job fails with "Executable doesn't exist" (#639, #656, #662). This fails that bump's
pull request instead of the nightly.

Run by `make verify-fast` and CI's protocol job: python -m unittest discover -s scripts/load -p 'test_*.py'.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def lockfile_playwright() -> str:
    text = (ROOT / "apps/web/pnpm-lock.yaml").read_text()
    versions = set(re.findall(r"^  '@playwright/test@([0-9][^':]*)':", text, re.M))
    if len(versions) != 1:
        raise AssertionError(f"expected one @playwright/test in apps/web/pnpm-lock.yaml, found {sorted(versions)}")
    return versions.pop()


def image_playwright() -> tuple[str, str]:
    text = (ROOT / "scripts/load/Dockerfile").read_text()
    m = re.search(r"^FROM mcr\.microsoft\.com/playwright:v([0-9][^-@\s]*)-noble@(sha256:[0-9a-f]{64})\s*$", text, re.M)
    if not m:
        raise AssertionError("scripts/load/Dockerfile no longer starts FROM mcr.microsoft.com/playwright:v<x>-noble@sha256:<digest>")
    return m.group(1), m.group(2)


class LoadImage(unittest.TestCase):
    def test_load_image_matches_the_lockfiles_playwright(self):
        image, _ = image_playwright()
        locked = lockfile_playwright()
        self.assertEqual(
            image, locked,
            f"scripts/load/Dockerfile uses the Playwright {image} image but apps/web/pnpm-lock.yaml pins @playwright/test "
            f"{locked}: bump the image tag and its index digest (mcr.microsoft.com/v2/playwright/manifests/v{locked}-noble)",
        )

    def test_load_image_comment_names_the_same_version(self):
        image, _ = image_playwright()
        text = (ROOT / "scripts/load/Dockerfile").read_text()
        self.assertIn(f"@playwright/test {image}", text)
        self.assertIn(f"manifests/v{image}-noble", text)


if __name__ == "__main__":
    unittest.main()
