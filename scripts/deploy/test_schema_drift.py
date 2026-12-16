"""Tests for schema-drift.sh (#616), with the supabase CLI replaced by a fake that answers from files: no network, no
Docker. Run: python3 -m unittest discover -s scripts/deploy -p 'test_*.py'"""
import os, stat, subprocess, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "schema-drift.sh")

# `migration list --linked` prints $FAKE_DIR/list; `db diff` records the migrations in its --workdir and prints
# $FAKE_DIR/diff. A file fail-<command> makes that command exit 1.
FAKE = r"""#!/usr/bin/env bash
case "$1 $2" in
  "migration list") [ -f "$FAKE_DIR/fail-list" ] && exit 1; cat "$FAKE_DIR/list";;
  "db diff")
    [ -f "$FAKE_DIR/fail-diff" ] && exit 1
    while [ "$#" -gt 0 ]; do [ "$1" = --workdir ] && wd="$2"; shift; done
    ls "$wd/supabase/migrations" > "$FAKE_DIR/diffed"
    cat "$FAKE_DIR/diff";;
  *) echo "unexpected supabase $*" >&2; exit 2;;
esac
"""

V1, V2, V3 = "20261214231846", "20261215091753", "20261216000000"


def table(rows):
    lines = ["", "   Local          | Remote         | Time (UTC)          ",
             "  ----------------|----------------|---------------------"]
    lines += [f"   {loc:<14} | {rem:<14} | 2026-12-15 00:00:00 " for loc, rem in rows]
    return "\n".join(lines) + "\n"


class SchemaDrift(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp()
        self.fake = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.repo, "supabase", "migrations"))
        for v in (V1, V2):
            open(os.path.join(self.repo, "supabase", "migrations", f"{v}_m.sql"), "w").write("select 1;\n")
        cli = os.path.join(self.fake, "supabase")
        open(cli, "w").write(FAKE)
        os.chmod(cli, os.stat(cli).st_mode | stat.S_IEXEC)
        self.write("diff", "-- no schema changes found\n\n")

    def write(self, name, text):
        open(os.path.join(self.fake, name), "w").write(text)

    def run_script(self):
        env = dict(os.environ, FAKE_DIR=self.fake, SUPABASE=os.path.join(self.fake, "supabase"))
        return subprocess.run(["bash", SCRIPT], cwd=self.repo, env=env, capture_output=True, text=True)

    def diffed(self):
        return open(os.path.join(self.fake, "diffed")).read().split()

    def test_all_applied_and_no_diff_passes(self):
        self.write("list", table([(V1, V1), (V2, V2)]))
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.diffed(), [f"{V1}_m.sql", f"{V2}_m.sql"])

    def test_pending_migration_warns_and_is_left_out_of_the_diff(self):
        # 15 Dec: T-218's migration was on main but never deployed; that is not drift.
        self.write("list", table([(V1, V1), (V2, "")]))
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(f"::warning::migrations on main not yet applied to staging (deploy pending or skipped): {V2}",
                      r.stdout)
        self.assertEqual(self.diffed(), [f"{V1}_m.sql"])
        self.assertTrue(os.path.exists(os.path.join(self.repo, "supabase", "migrations", f"{V2}_m.sql")))

    def test_cli_2_120_backticked_table_is_read(self):
        # CLI 2.120.0 (as pinned in nightly.yml) wraps each value in backticks; checked against the real CLI, 16 Dec.
        rows = "\n".join(f"   `{v}` | `{v}` | `2026-12-15 00:00:00` " for v in (V1, V2))
        self.write("list", "\n   Local            | Remote           | Time (UTC)\n  ---|---|---\n" + rows + "\n")
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.diffed(), [f"{V1}_m.sql", f"{V2}_m.sql"])

    def test_cli_json_output_is_read(self):
        # CLI 2.120.0 prints JSON when it detects an agent; a migration with no remote is pending.
        self.write("list", '{"migrations":[{"local":"%s","remote":"%s","time":"t"},{"local":"%s","remote":"","time":""}],'
                           '"message":"Migrations listed"}\n' % (V1, V1, V2))
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(f"deploy pending or skipped): {V2}", r.stdout)
        self.assertEqual(self.diffed(), [f"{V1}_m.sql"])

    def test_real_drift_fails(self):
        self.write("list", table([(V1, V1), (V2, V2)]))
        self.write("diff", "-- generated\ncreate table app.x (id int);\n")
        r = self.run_script()
        self.assertEqual(r.returncode, 1)
        self.assertIn("::error::staging schema differs", r.stdout)
        self.assertIn("create table app.x", r.stdout)

    def test_version_applied_on_staging_but_missing_on_main_fails(self):
        self.write("list", table([(V1, V1), (V2, V2), ("", V3)]))
        r = self.run_script()
        self.assertEqual(r.returncode, 1)
        self.assertIn(f"main does not have: {V3}", r.stdout)

    def test_nothing_read_from_the_list_fails(self):
        self.write("list", "\n")
        r = self.run_script()
        self.assertEqual(r.returncode, 1)
        self.assertIn("no applied migrations", r.stdout)

    def test_failed_list_or_diff_fails(self):
        self.write("list", table([(V1, V1), (V2, V2)]))
        for name in ("fail-list", "fail-diff"):
            with self.subTest(name):
                self.write(name, "")
                self.assertNotEqual(self.run_script().returncode, 0)
                os.remove(os.path.join(self.fake, name))


APT = os.path.join(os.path.dirname(HERE), "ci", "apt-install.sh")

# apt-get fails `update` while $FAKE_DIR/update-fails-left > 0 (counting down), and `install` likewise.
FAKE_APT = r"""#!/usr/bin/env bash
echo "$*" >> "$FAKE_DIR/calls.log"
f="$FAKE_DIR/$1-fails-left"; n=$(cat "$f" 2>/dev/null || echo 0)
if [ "$n" -gt 0 ]; then echo $((n-1)) > "$f"; exit 100; fi
"""


class AptInstall(unittest.TestCase):
    def setUp(self):
        self.fake = tempfile.mkdtemp()
        for name, body in (("apt-get", FAKE_APT), ("sudo", '#!/usr/bin/env bash\nexec "$@"\n')):
            p = os.path.join(self.fake, name)
            open(p, "w").write(body)
            os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)

    def run_apt(self, update_fails=0, install_fails=0):
        open(os.path.join(self.fake, "update-fails-left"), "w").write(str(update_fails))
        open(os.path.join(self.fake, "install-fails-left"), "w").write(str(install_fails))
        env = dict(os.environ, FAKE_DIR=self.fake, PATH=self.fake + os.pathsep + os.environ["PATH"], APT_PAUSE="0")
        r = subprocess.run(["bash", APT, "ghostscript"], env=env, capture_output=True, text=True)
        calls = open(os.path.join(self.fake, "calls.log")).read().splitlines()
        return r, calls

    def test_a_third_party_source_failing_update_does_not_fail_the_install(self):
        r, calls = self.run_apt(update_fails=5)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("::warning::apt-get update failed 3 times", r.stdout)
        self.assertEqual(calls, ["update"] * 3 + ["install -y ghostscript"])

    def test_install_is_retried_then_fails_the_step(self):
        r, calls = self.run_apt(install_fails=1)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(calls, ["update", "install -y ghostscript", "install -y ghostscript"])
        r, _ = self.run_apt(install_fails=5)
        self.assertEqual(r.returncode, 1)
        self.assertIn("::error::apt-get install ghostscript failed 3 times", r.stdout)


if __name__ == "__main__":
    unittest.main()
