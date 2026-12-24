"""TEST ONLY: the real worker with a stand-in for Claude, so the browser check needs no API key.

Its "patterns" come from keyword matching and say nothing about real analysis quality.

    cd backend && uv run python ../e2e/stub_worker.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from app.analysis import job  # noqa: E402
from app.opportunity import job as opportunity_job  # noqa: E402
from app.worker import celery  # noqa: E402
from tests.fake_claude import FakeClaude  # noqa: E402

job.make_claude = FakeClaude
opportunity_job.make_claude = FakeClaude
celery.worker_main(["worker", "-Q", "celery,analysis", "--pool", "solo", "--loglevel", "warning"])
