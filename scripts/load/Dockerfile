# The staging load test's image (founder decision in session, 6 Dec 2026): render.yaml's cron job nutrivo-load-staging,
# in Frankfurt, which nightly.yml's staging-load runs as a one-off job (scripts/load/render_run.py). Built from the
# repository root (dockerContext .), the same set-up as the GitHub job: the web's packages with the Chromium of the
# exact Playwright the lockfile pins, the worker's environment for the synthetic artworks, ghostscript and poppler.
#
# The official Playwright image at the version apps/web/pnpm-lock.yaml resolves (@playwright/test 1.66.0), pinned by
# its index digest (mcr.microsoft.com/v2/playwright/manifests/v1.66.0-noble, 20 Dec 2026): its browsers are the ones
# that Playwright expects, in /ms-playwright. Bump the tag and the digest together with @playwright/test:
# scripts/load/test_dockerfile.py fails while they differ (incident #662: a Dependabot bump to 1.66.0 left this at
# 1.65.2, and every staging load from Render failed with "Executable doesn't exist").
FROM mcr.microsoft.com/playwright:v1.66.0-noble@sha256:34fd38488e4367bb217f88795119f8f07eb2822ee8684d7f24d3430945319bbe
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/bin/python3.12 UV_CACHE_DIR=/home/pwuser/.cache/uv
# python3 is Ubuntu noble's 3.12 (worker/pyproject.toml: >=3.12); pdfunite (poppler) joins the ten-page artwork;
# ghostscript and pdftoppm build the synthetic labels (fixtures/synth/generate.py).
RUN apt-get update && apt-get install -y --no-install-recommends \
      python3 ghostscript poppler-utils fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
# Pinned, never latest: uv as the worker image has it, pnpm as apps/web/package.json's packageManager names it.
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv
RUN npm install -g pnpm@10.28.0 && pnpm --version
WORKDIR /repo
RUN chown pwuser:pwuser /repo
USER pwuser
# Dependencies first, so a change to the code alone reuses these layers.
COPY --chown=pwuser:pwuser apps/web/package.json apps/web/pnpm-lock.yaml apps/web/pnpm-workspace.yaml apps/web/
RUN pnpm --dir apps/web install --frozen-lockfile
COPY --chown=pwuser:pwuser worker/pyproject.toml worker/uv.lock worker/
RUN cd worker && uv sync --frozen --no-install-project
COPY --chown=pwuser:pwuser . .
# The synthetic artworks the load uploads, made here as the GitHub job makes them before each run; and the PyYAML that
# run.sh's budgets report runs with, cached so the job resolves it from the cache.
RUN cd worker && uv sync --frozen \
    && uv run python ../fixtures/synth/generate.py --out ../fixtures/synth/out && touch ../fixtures/synth/out/.built \
    && cd .. && uv run --no-project --with pyyaml python -c "import yaml"
# The cron job's own schedule runs this with no nonce, which does nothing; the nightly's one-off job passes one.
CMD ["/repo/scripts/load/render-job.sh"]
