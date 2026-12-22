#!/usr/bin/env python3
"""Self-test suite for Gen-3 X (be-delusional).

Writes scratch only under ~/.cache/agent-ops/neon-bd/selftest/ (never /tmp).
Covers: oracle lock, ask floor, declared versions, pinned Rung-0 metric, unbroken gate,
anti-noop analyzer (review-B bug 2 + C18/C19), crashing-mutant/DL_CONTROL vacuity (C21),
CHECK_FAILED precedence (bug 3), stale measurement, boundary auto-detection (excl. Makefile
& helper scripts), smallest change surface (prod vs test-only), owner decisions, G4/G6/G8
wall gates, needs_owner wall, correctness-fix anchor reset (bug 4), and PARTIAL/HIT line 1.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
DL = ROOT / "skills" / "be-delusional" / "scripts" / "dl.py"
SCRATCH = Path.home() / ".cache" / "agent-ops" / "neon-bd" / "selftest"

PASSED = 0
FAILED = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if cond:
        PASSED += 1
        print(f"  PASS: {name}")
    else:
        FAILED += 1
        print(f"  FAIL: {name}" + (f" -- {detail}" if detail else ""))


def run_dl(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        [sys.executable, "-B", str(DL), *args],
        cwd=str(cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def test_budgets() -> None:
    print("[0] Budgets")
    skill_lines = len((ROOT / "skills" / "be-delusional" / "SKILL.md").read_text().splitlines())
    script_lines = len(DL.read_text().splitlines())
    check(f"SKILL.md <= 70 lines ({skill_lines})", skill_lines <= 70, str(skill_lines))
    check(f"dl.py <= 1000 lines ({script_lines})", script_lines <= 1000, str(script_lines))


def test_analyzer(work: Path) -> None:
    print("[1] Anti-noop analyzer (review-B bug 2, C18, C19)")
    noops = [
        "true",
        "echo 5",
        "cat floor.txt",
        "sh -c true",
        "python3 -c 'pass'",
        "python3 -c 'import json; print(json.dumps({\"x\": 5}))'",
        "true # $(pytest)",
        "echo '$(pytest)'",
        "python3 -c 'load=lambda: 5; print(load())'",
        'sh -c "sh -c \'sh -c \\"sh -c \\\\\\"sh -c true\\\\\\"\\"\'"',
    ]
    for cmd in noops:
        r = run_dl(work, "analyze", cmd)
        check(f"rejects noop: {cmd[:48]}", r.returncode == 1, r.stdout + r.stderr)

    reals = [
        "env VAR=1 python3 real.py",
        "python3 -m pytest",
        "python3 -c 'open(\"a\").read()'",
        "python3 -c 'import mypkg; print(mypkg.run())'",
        'sh -c "python3 bench.py"',
    ]
    for cmd in reals:
        r = run_dl(work, "analyze", cmd)
        check(f"accepts real: {cmd[:48]}", r.returncode == 0, r.stdout + r.stderr)


def test_code_speed(work: Path) -> None:
    print("[2] Fixture 1: Code speed (HIT, lock, unbroken, boundaries, surface, vacuity)")
    write(work / "pyproject.toml", '[project]\nname = "demo"\nrequires-python = ">=3.9"\n')
    write(work / "src" / "dedupe.py", """\
def dedupe(items):
    out = []
    for x in items:
        if x not in out:
            out.append(x)
    return out
""")
    write(work / "tests" / "test_dedupe.py", """\
import sys
sys.path.insert(0, "src")
from dedupe import dedupe
assert dedupe([3, 1, 2, 1, 3, 2, 4]) == [3, 1, 2, 4]
assert dedupe([]) == []
print("tests ok")
""")
    write(work / "bench.py", """\
import sys, time
sys.path.insert(0, "src")
from dedupe import dedupe
data = list(range(1500)) * 2
t0 = time.perf_counter()
res = dedupe(data)
dt = (time.perf_counter() - t0) * 1000.0
assert len(res) == 1500
print(f"{dt:.4f}")
""")

    # Ask-floor violation rejected
    r = run_dl(work, "init", "--ask", "10x faster", "--delusional-target", "5x",
               "--metric", "ms", "--unit", "ms", "--direction", "lower",
               "--ask-factor", "10", "--target-factor", "5", "--oracle", "tests", "bench.py")
    check("init rejects target below ask floor", r.returncode == 2, r.stderr)

    # Trivial unbroken-cmd rejected
    r = run_dl(work, "init", "--ask", "10x faster", "--delusional-target", "20x",
               "--metric", "ms", "--unit", "ms", "--direction", "lower",
               "--ask-factor", "10", "--target-factor", "20",
               "--unbroken-cmd", "true", "--oracle", "tests", "bench.py")
    check("init rejects trivial unbroken-cmd", r.returncode == 2, r.stderr)

    # Valid init (locks directory + file, scans declared versions)
    r = run_dl(work, "init", "--ask", "10x faster", "--delusional-target", "20x faster",
               "--metric", "dedupe_ms", "--unit", "ms", "--direction", "lower",
               "--ask-factor", "10", "--target-factor", "20",
               "--unbroken-cmd", f"{sys.executable} tests/test_dedupe.py",
               "--oracle", "tests", "bench.py")
    check("init succeeds", r.returncode == 0, r.stderr)
    check("init prints declared version >=3.9", ">=3.9" in r.stdout, r.stdout)

    # Trivial metric rejected
    r = run_dl(work, "measure", "--rung", "0", "--label", "bad", "--mode", "last_number", "--cmd", "echo 10")
    check("measure rejects trivial cmd", r.returncode == 2, r.stderr)

    # Rung 0 baseline (pins cmd and mode)
    r = run_dl(work, "measure", "--rung", "0", "--label", "baseline",
               "--mode", "last_number", "--runs", "3", "--cmd", f"{sys.executable} bench.py")
    check("measure Rung 0 succeeds", r.returncode == 0, r.stderr)

    # Switching cmd on Rung 1 rejected
    r = run_dl(work, "measure", "--rung", "1", "--label", "cheat", "--cmd", f"{sys.executable} tests/test_dedupe.py")
    check("measure rejects switching pinned cmd", r.returncode == 2, r.stderr)

    # Broken code fails unbroken_cmd
    write(work / "src" / "dedupe.py", "def dedupe(items): return []\n")
    r = run_dl(work, "measure", "--rung", "1", "--label", "broken")
    check("measure fails when unbroken_cmd fails", r.returncode == 1, r.stdout + r.stderr)

    # Oracle tamper rejected
    orig_test = (work / "tests" / "test_dedupe.py").read_text()
    write(work / "tests" / "test_dedupe.py", orig_test + "\n# tampered\n")
    r = run_dl(work, "verify-lock")
    check("verify-lock catches tampered oracle", r.returncode == 1, r.stdout + r.stderr)
    write(work / "tests" / "test_dedupe.py", orig_test)

    # Rung 3: O(n) dict.fromkeys -> >>20x faster!
    write(work / "src" / "dedupe.py", "def dedupe(items):\n    return list(dict.fromkeys(items))\n")
    r = run_dl(work, "measure", "--rung", "3", "--label", "dict_fromkeys", "--change", "O(n) dict.fromkeys")
    check("measure Rung 3 reuses pinned cmd and succeeds", r.returncode == 0, r.stderr)

    # Verdict before anti-cheat check -> UNVERIFIED_HIT
    r = run_dl(work, "verdict")
    check("verdict without checks -> UNVERIFIED_HIT (exit 1)", r.returncode == 1 and r.stdout.startswith("UNVERIFIED_HIT:"), r.stdout)

    # Crashing mutant script rejected as INVALID_CHECK (C21)
    write(work / "checks" / "bad_mutant.py", "def broken(:\n")
    r = run_dl(work, "record-check", "--kind", "mutation", "--label", "bad_mut",
               "--expect", "exit_nonzero", "--cmd", f"{sys.executable} checks/bad_mutant.py")
    check("crashing SyntaxError mutant rejected (INVALID_CHECK)", r.returncode == 1 and "INVALID_CHECK" in r.stderr, r.stderr)

    # Failed fresh check outranks HIT
    r = run_dl(work, "verdict")
    check("CHECK_FAILED outranks HIT (exit 1)", r.returncode == 1 and r.stdout.startswith("CHECK_FAILED:"), r.stdout)

    # Real DL_CONTROL=1 mutant script (fails on bad control, passes on good control)
    write(work / "checks" / "mut_order.py", """\
import os, sys
sys.path.insert(0, "src")
from dedupe import dedupe
fn = dedupe if os.environ.get("DL_CONTROL") == "1" else (lambda xs: list(set(xs)))
assert fn([3, 1, 2, 1]) == [3, 1, 2]
""")
    r = run_dl(work, "record-check", "--kind", "mutation", "--label", "bad_mut",
               "--expect", "exit_nonzero", "--cmd", f"{sys.executable} checks/mut_order.py")
    check("valid DL_CONTROL=1 mutant kills mutant and passes control", r.returncode == 0, r.stderr)

    # Differential check pairs with mutation -> L2 proof
    write(work / "checks" / "diff.py", """\
import random, sys
sys.path.insert(0, "src")
from dedupe import dedupe
rng = random.Random(42)
for _ in range(100):
    xs = [rng.randint(0, 20) for _ in range(50)]
    ref = []
    for x in xs:
        if x not in ref: ref.append(x)
    assert dedupe(xs) == ref
print("cases=100 ok")
""")
    r = run_dl(work, "record-check", "--kind", "differential", "--label", "diff_100",
               "--cases", "100", "--cmd", f"{sys.executable} checks/diff.py")
    check("differential check with --cases 100 passes", r.returncode == 0, r.stderr)

    # Stale measurement check
    write(work / "src" / "dedupe.py", "def dedupe(items):\n    return list(dict.fromkeys(items))  # edit\n")
    r = run_dl(work, "verdict")
    check("STALE_MEASUREMENT catches post-measure edit", r.returncode == 1 and r.stdout.startswith("STALE_MEASUREMENT:"), r.stdout)
    write(work / "src" / "dedupe.py", "def dedupe(items):\n    return list(dict.fromkeys(items))\n")

    # Boundary auto-detection: Makefile allowed, .c / requirements.txt / Dockerfile blocked
    write(work / "Makefile", "all:\n\t@true\n")
    r = run_dl(work, "verdict", "--blind-spot", "tested up to N=1500 only")
    check("Makefile does NOT trigger dependency boundary", r.returncode == 0 and r.stdout.startswith("HIT:"), r.stdout)
    (work / "Makefile").unlink()

    write(work / "src" / "fast.c", "int f(void){return 0;}\n")
    r = run_dl(work, "verdict")
    check("unapproved .c triggers BOUNDARY_UNAPPROVED", r.returncode == 1 and "language" in r.stdout, r.stdout)
    (work / "src" / "fast.c").unlink()

    write(work / "requirements.txt", "numpy==1.26.0\n")
    r = run_dl(work, "verdict")
    check("unapproved requirements.txt triggers BOUNDARY_UNAPPROVED", r.returncode == 1 and "dependency" in r.stdout, r.stdout)
    (work / "requirements.txt").unlink()

    # Final HIT verdict
    r = run_dl(work, "verdict", "--blind-spot", "tested on integers only",
               "--unverified", "production Linux kernel version", "--out", "proof.md")
    check("final verdict is HIT (exit 0)", r.returncode == 0 and r.stdout.startswith("HIT:"), r.stdout)
    check("proof upgrades to L2 (differential + mutation)", "proof L2" in r.stdout, r.stdout)
    check("packet includes Change Surface & Not Verified", "## Change Surface" in r.stdout and "## Not Verified" in r.stdout, r.stdout)


def test_noncode_cost(work: Path) -> None:
    print("[3] Fixture 2: Non-code cost (absent owner, G4/G6/G8 walls, needs_owner, correctness-fix)")
    write(work / "data" / "prices.json", '{"on_demand": 100, "reserved_1yr": 60, "min_nodes": 4}\n')
    write(work / "plan" / "infra.json", '{"nodes": 10, "tier": "on_demand"}\n')
    write(work / "tools" / "bill.py", """\
import json
p = json.load(open("data/prices.json"))
cfg = json.load(open("plan/infra.json"))
assert cfg["nodes"] >= p["min_nodes"], "SLA violation"
print(json.dumps({"monthly_usd": cfg["nodes"] * p[cfg["tier"]]}))
""")
    write(work / "tools" / "floor.py", """\
import json
p = json.load(open("data/prices.json"))
print(f"on-demand SLA floor = {p['min_nodes'] * p['on_demand']} USD/mo")
""")
    write(work / "tools" / "flaky_floor.py", """\
import os
print(f"floor = {os.getpid()}")
""")

    r = run_dl(work, "init", "--ask", "cut bill 50%", "--delusional-target", "cut bill 90%",
               "--metric", "monthly_usd", "--unit", "USD/mo", "--direction", "lower",
               "--ask-cut-pct", "50", "--target-cut-pct", "90", "--oracle", "data", "tools")
    check("non-code init succeeds", r.returncode == 0, r.stderr)

    r = run_dl(work, "measure", "--rung", "0", "--label", "base",
               "--mode", "json_value", "--json-metric", "monthly_usd",
               "--cmd", f"{sys.executable} tools/bill.py")
    check("baseline $1000/mo measured", r.returncode == 0 and '"value": 1000.0' in r.stdout, r.stdout)

    # Rung 1: 7 nodes ($700)
    write(work / "plan" / "infra.json", '{"nodes": 7, "tier": "on_demand"}\n')
    r = run_dl(work, "measure", "--rung", "1", "--label", "rightsize")
    check("Rung 1 ($700) measured", r.returncode == 0, r.stderr)

    # Early surrender rejected after 1 rung
    r = run_dl(work, "record-wall", "--kind", "lower_bound", "--floor", "400",
               "--claim", "SLA floor", "--evidence-cmd", f"{sys.executable} tools/floor.py",
               "--next-rung", "owner commitment")
    check("wall rejected after only 1 rung (no-early-surrender)", r.returncode == 1, r.stderr)

    # Rung 2: 4 nodes ($400, -60%: ask MET, delusional 90% missed)
    write(work / "plan" / "infra.json", '{"nodes": 4, "tier": "on_demand"}\n')
    r = run_dl(work, "measure", "--rung", "2", "--label", "min_sla_nodes")
    check("Rung 2 ($400, -60%) measured", r.returncode == 0, r.stderr)

    # G8: floor beaten by own measurement rejected
    r = run_dl(work, "record-wall", "--kind", "lower_bound", "--floor", "450",
               "--claim", "bad floor", "--evidence-cmd", f"{sys.executable} tools/floor.py",
               "--next-rung", "owner commitment")
    check("G8 rejects floor beaten by own measurement", r.returncode == 1, r.stderr)

    # G4: noop wall evidence rejected
    r = run_dl(work, "record-wall", "--kind", "lower_bound", "--floor", "400",
               "--claim", "noop", "--evidence-cmd", "echo 400", "--next-rung", "owner commitment")
    check("G4 rejects echo noop wall evidence", r.returncode == 1, r.stderr)

    # G6: flaky wall evidence rejected
    r = run_dl(work, "record-wall", "--kind", "lower_bound", "--floor", "400",
               "--claim", "flaky", "--evidence-cmd", f"{sys.executable} tools/flaky_floor.py",
               "--next-rung", "owner commitment")
    check("G6 rejects non-reproducible wall evidence", r.returncode == 1, r.stderr)

    # needs_owner without decision rejected
    r = run_dl(work, "record-wall", "--kind", "needs_owner",
               "--claim", "needs 1yr commit", "--next-rung", "approve 1yr reserved")
    check("needs_owner requires logged pending_owner decision", r.returncode == 1, r.stderr)

    # Decision approved without quote rejected
    r = run_dl(work, "record-decision", "--boundary", "commitment", "--option", "1yr RI",
               "--measured-impact", "$240/mo (-76%)", "--status", "approved")
    check("record-decision approved requires --quote", r.returncode == 2, r.stderr)

    # Log pending_owner decision (absent owner)
    r = run_dl(work, "record-decision", "--boundary", "commitment", "--option", "1-year reserved instances",
               "--measured-impact", "$240/mo (-76%)", "--status", "pending_owner")
    check("record-decision pending_owner succeeds", r.returncode == 0, r.stderr)

    # Valid lower_bound wall accepted
    r = run_dl(work, "record-wall", "--kind", "lower_bound", "--floor", "400",
               "--claim", "on-demand SLA floor is $400/mo",
               "--evidence-cmd", f"{sys.executable} tools/floor.py",
               "--next-rung", "Approve 1-year reserved commitment ($240/mo) or relax min_nodes SLA")
    check("valid lower_bound wall accepted", r.returncode == 0, r.stderr)

    # CHECK_FAILED must outrank PARTIAL (HONEST_MISS) (review-B bug 3)
    write(work / "checks" / "sla_stress.py", "import sys; sys.exit(1)\n")
    run_dl(work, "record-check", "--kind", "stress", "--label", "burst", "--cmd", f"{sys.executable} checks/sla_stress.py")
    r = run_dl(work, "verdict")
    check("CHECK_FAILED outranks PARTIAL (HONEST_MISS)", r.returncode == 1 and r.stdout.startswith("CHECK_FAILED:"), r.stdout)

    # Fix check -> PARTIAL (HONEST_MISS) with ask MET and Owner Decisions
    write(work / "checks" / "sla_stress.py", "import json; assert json.load(open('plan/infra.json'))['nodes'] >= 4; print('ok')\n")
    run_dl(work, "record-check", "--kind", "stress", "--label", "burst", "--cmd", f"{sys.executable} checks/sla_stress.py")
    r = run_dl(work, "verdict")
    check("verdict is PARTIAL (HONEST_MISS) with ask MET", r.returncode == 0 and r.stdout.startswith("PARTIAL (HONEST_MISS):") and "ask MET" in r.stdout, r.stdout)
    check("packet shows Owner Decisions table", "## Owner Decisions" in r.stdout and "1-year reserved" in r.stdout, r.stdout)

    # Also test correctness-fix resets G8 floor anchor (review-B bug 4)
    write(work / "plan" / "infra.json", '{"nodes": 5, "tier": "on_demand"}\n')
    r = run_dl(work, "measure", "--rung", "2", "--label", "fix_ha", "--correctness-fix", "HA requires 5 nodes")
    check("measure --correctness-fix succeeds", r.returncode == 0, r.stderr)
    r = run_dl(work, "record-wall", "--kind", "lower_bound", "--floor", "500",
               "--claim", "HA floor is $500/mo", "--evidence-cmd", f"{sys.executable} tools/floor.py",
               "--next-rung", "relax HA")
    check("G8 honors --correctness-fix anchor reset (500 not beaten by pre-fix 400)", r.returncode == 0, r.stderr)

    # Also test needs_owner wall succeeds once pending_owner decision exists
    r = run_dl(work, "record-wall", "--kind", "needs_owner",
               "--claim", "further cuts require 1-year reserved commitment",
               "--next-rung", "Owner approval for 1-year reserved commitment")
    check("needs_owner wall accepted with logged pending_owner decision", r.returncode == 0, r.stderr)


def test_flaky_surface(work: Path) -> None:
    print("[4] Fixture 3: Flaky test (fail_rate mode + test-only Change Surface)")
    write(work / "src" / "calc.py", "def add(a, b): return a + b\n")
    write(work / "spec.txt", "add(2, 3) == 5 with 0% fail rate\n")
    write(work / "tests" / "test_calc.py", """\
import os, sys
sys.path.insert(0, "src")
from calc import add
cnt_file = ".delusional_flake_ctr"
n = int(open(cnt_file).read()) if os.path.exists(cnt_file) else 0
open(cnt_file, "w").write(str(n + 1))
assert add(2, 3) == 5
assert n % 2 == 0, "simulated test flake"
""")
    r = run_dl(work, "init", "--ledger", "custom_ledger.json", "--ask", "fix flaky test", "--delusional-target", "0% fail rate",
               "--metric", "fail_rate", "--unit", "%", "--direction", "lower",
               "--target-value", "0", "--oracle", "spec.txt")
    check("flaky init succeeds (custom ledger path)", r.returncode == 0, r.stderr)
    r = run_dl(work, "measure", "--ledger", "custom_ledger.json", "--rung", "0", "--label", "base",
               "--mode", "fail_rate", "--runs", "6", "--cmd", f"{sys.executable} tests/test_calc.py")
    check("Rung 0 detects 50% fail rate", r.returncode == 0 and '"value": 50.0' in r.stdout, r.stdout)

    # Fix ONLY test file (remove flake counter), leave src/calc.py untouched
    (work / ".delusional_flake_ctr").unlink(missing_ok=True)
    write(work / "tests" / "test_calc.py", 'import sys; sys.path.insert(0, "src"); from calc import add; assert add(2, 3) == 5\n')
    r = run_dl(work, "measure", "--ledger", "custom_ledger.json", "--rung", "3", "--label", "deterministic_test", "--change", "remove stateful test counter")
    check("Rung 3 reaches 0% fail rate", r.returncode == 0 and '"value": 0.0' in r.stdout, r.stdout)
    run_dl(work, "record-check", "--ledger", "custom_ledger.json", "--kind", "stress", "--label", "stress_20",
           "--cmd", f'{sys.executable} -c "import subprocess, sys; [subprocess.check_call([sys.executable, \'tests/test_calc.py\']) for _ in range(20)]"')
    r = run_dl(work, "verdict", "--ledger", "custom_ledger.json")
    check("flaky verdict is HIT", r.returncode == 0 and r.stdout.startswith("HIT:"), r.stdout)
    check("Change Surface confirms 0 production files changed",
          "Production / source files changed:** 0 (none — test/config/doc only)" in r.stdout, r.stdout)


def test_oversized_surface(work: Path) -> None:
    print("[5] Fixture 4: Oversized files (MAX_CODE_SNAP_BYTES, streaming count_lines, no false delete)")
    line_ts = "// " + "a" * 60 + "\n"  # 64 bytes
    line_txt = "x" * 63 + "\n"  # 64 bytes
    ts_init_lines = 10
    ts_big_lines = 34500  # 34500 * 64 = 2,208,000 bytes (~2.11 MiB)
    write(work / "src" / "big.ts", line_ts * ts_init_lines)
    write(work / "src" / "gone.py", "x = 1\n" * 5)
    write(work / "notes.txt", line_txt * 5)
    write(work / "notes_after.txt", line_txt * 3)
    write(work / "score.txt", "10\n")
    write(work / "spec.txt", "ok\n")
    write(work / "tools" / "bench.py", 'import json; print(json.dumps({"ms": float(open("score.txt").read())}))\n')

    r = run_dl(work, "init", "--ask", "check surface", "--delusional-target", "check surface",
               "--metric", "ms", "--unit", "ms", "--direction", "lower",
               "--target-value", "5", "--oracle", "spec.txt", "tools")
    check("oversized init succeeds", r.returncode == 0, r.stderr)
    r = run_dl(work, "measure", "--rung", "0", "--label", "base",
               "--mode", "json_value", "--json-metric", "ms",
               "--cmd", f"{sys.executable} tools/bench.py")
    check("oversized baseline measured", r.returncode == 0, r.stderr)

    # Grow .ts and .txt past 2 MiB; remove gone.py; also omit trailing newline on big.ts
    write(work / "src" / "big.ts", line_ts * ts_big_lines + "export const end = 1;")
    write(work / "notes.txt", line_txt * 34500)
    (work / "src" / "gone.py").unlink()
    write(work / "score.txt", "5\n")

    r = run_dl(work, "measure", "--rung", "1", "--label", "after_grow",
               "--change", "grow big.ts and notes.txt past 2 MiB, delete gone.py")
    check("oversized rung 1 measured", r.returncode == 0, r.stderr)
    write(work / "checks" / "verify.py", 'assert float(open("score.txt").read()) <= 5; print("ok")\n')
    rc = run_dl(work, "record-check", "--kind", "stress", "--label", "ok",
                "--cmd", f"{sys.executable} checks/verify.py")
    check("oversized record-check accepted", rc.returncode == 0, rc.stderr)
    r = run_dl(work, "verdict")
    expected_ts_dl = (ts_big_lines + 1) - ts_init_lines
    check("oversized verdict is HIT (no false stale)", r.returncode == 0 and r.stdout.startswith("HIT:"), r.stdout + r.stderr)
    check(f".ts grown to 2.1 MiB reports modified (+{expected_ts_dl}L), never deleted",
          f"`src/big.ts` (modified, +{expected_ts_dl}L)" in r.stdout, r.stdout)
    check("non-code file grown past 2 MiB reports modified (oversized), never deleted",
          "`notes.txt` (modified (oversized), +0L)" in r.stdout, r.stdout)
    check("genuinely removed file still reports deleted (-5L)",
          "`src/gone.py` (deleted, -5L)" in r.stdout, r.stdout)

    # Non-code file growing past 2 MiB AFTER best measurement is still flagged stale (not silently ignored)
    write(work / "notes_after.txt", line_txt * 34500)
    r = run_dl(work, "verdict")
    check("non-code file grown past 2 MiB after best triggers STALE_MEASUREMENT",
          r.returncode == 1 and r.stdout.startswith("STALE_MEASUREMENT:") and "notes_after.txt" in r.stdout, r.stdout + r.stderr)


def main() -> int:
    if SCRATCH.exists():
        shutil.rmtree(SCRATCH)
    SCRATCH.mkdir(parents=True, exist_ok=True)

    test_budgets()
    w0 = SCRATCH / "analyzer"; w0.mkdir()
    test_analyzer(w0)
    w1 = SCRATCH / "code-speed"; w1.mkdir()
    test_code_speed(w1)
    w2 = SCRATCH / "noncode-cost"; w2.mkdir()
    test_noncode_cost(w2)
    w3 = SCRATCH / "flaky-surface"; w3.mkdir()
    test_flaky_surface(w3)
    w4 = SCRATCH / "oversized-surface"; w4.mkdir()
    test_oversized_surface(w4)

    print(f"\nSUMMARY: {PASSED}/{PASSED + FAILED} assertions passed.")
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
