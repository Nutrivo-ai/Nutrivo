"""The public Edge Functions' rate-limit key (supabase/functions/_shared/client.js) under Node's test runner, so it runs
in CI's worker job with the functions' own tests. Node 20 or later: Request, Web Crypto."""
import shutil
import subprocess
from pathlib import Path

from pgtest import skip_no_service

SHARED = Path(__file__).resolve().parents[2] / "supabase" / "functions" / "_shared"


def test_visitor_key_a_valid_web_server_proof_alone_gives_a_visitor_its_own_budget():
    """[visitor-key] verify, share and supplier-upload key a request on the visitor the web server names only with a
    valid VISITOR_KEY_SECRET proof for that function, at most five minutes old; anything else keys on the address."""
    node = shutil.which("node")
    if node is None:
        skip_no_service("node", "install Node 20 or later")
    run = subprocess.run([node, "--test", "client.test.mjs"], cwd=SHARED, capture_output=True, text=True, check=False,
                         timeout=120)
    assert run.returncode == 0, run.stdout[-4000:] + run.stderr[-2000:]
    assert "# fail 0" in run.stdout and "# pass 6" in run.stdout
