#!/usr/bin/env python3
"""Tests for the fused evo.py. Run: python3 test_evo.py

Groups: ported Opus tests, ported Neon tests, one regression test per confirmed advisor claim
(O*, N*: see GENOME.md and claims/probe_originals.py), one test per grafted gene, one per safety wall.
"""
import json, os, re, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
EVO = os.environ.get("EVO_UNDER_TEST", os.path.join(HERE, "..", "..", "skills", "evolve", "scripts", "evo.py"))  # FIXES.md runs the new tests on fused/
SCRATCH = os.environ.get("EVO_TEST_TMP", os.path.expanduser("~/.cache/agent-ops/evo-tests"))
GENOME = "| gene | state | from | why |\n|---|---|---|---|\n%s"
MUTATING = ["split", "lock", "add", "score", "leak --id", "select", "stop", "confirm", "judge-pack", "judge-unpack"]

class T(unittest.TestCase):
    def setUp(self):
        os.makedirs(SCRATCH, exist_ok=True)
        self.d = tempfile.mkdtemp(dir=SCRATCH)
        self.env = dict(os.environ, EVO_HOME=os.path.join(self.d, "home"))
        self.env.pop("EVO_LEASE", None)
        self.make_run()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    # ---------- helpers ----------
    def evo(self, *args, ok=True, lease=True, env=None):
        e = dict(env or self.env)
        if lease and getattr(self, "lease", None):
            e["EVO_LEASE"] = self.lease
        p = subprocess.run([sys.executable, EVO] + list(args), capture_output=True, text=True, env=e)
        if ok and p.returncode != 0:
            raise AssertionError("evo %s failed (%d): %s %s" % (args, p.returncode, p.stdout, p.stderr))
        return p

    def make_run(self, name="run", init=(), n=60, kinds="ab", train=8, confirm=12, slices=3, per=10, cases=None):
        self.run = os.path.join(self.d, name)
        self.lease = None
        out = self.evo("init", "--dir", self.run, "--name", "t", "--kind", "code", "--budget-calls", "40",
                       "--cost-baseline", "10", *init).stdout
        self.lease = re.search(r"^LEASE=(\S+)", out, re.M).group(1)
        self.sealed = re.search(r"^SEALED=(\S+)", out, re.M).group(1)
        rows = cases or [{"id": "c%02d" % i, "input": "case input number %02d" % i, "kind": kinds[i % len(kinds)],
                          "expected": i} for i in range(n)]
        self.cases = os.path.join(self.sealed, "cases.jsonl")
        with open(self.cases, "w") as f:
            f.write("".join(json.dumps(r) + "\n" for r in rows))
        self.evo("split", "--dir", self.run, "--cases", self.cases, "--train", str(train), "--confirm", str(confirm),
                 "--slices", str(slices), "--per-slice", str(per), "--stratify", "kind")
        self.slices = slices

    def path(self, set_, gen=0):
        if set_ == "train":
            return os.path.join(self.run, "sets", "train.jsonl")
        if set_ == "confirm":
            return os.path.join(self.sealed, "confirm.jsonl")
        return os.path.join(self.sealed, "heldout-g%d.jsonl" % (gen % self.slices))

    def rows(self, set_, gen=0):
        with open(self.path(set_, gen)) as f:
            return [json.loads(l) for l in f if l.strip()]

    def ids(self, set_, gen=0):
        return [r["id"] for r in self.rows(set_, gen)]

    def file(self, name, text):
        p = os.path.join(self.d, name)
        with open(p, "w") as f:
            f.write(text)
        return p

    def genome(self, name, rows):
        return self.file(name, GENOME % "".join("| %s | %s | %s | x |\n" % (r + ("",) * (3 - len(r)))[:3] for r in rows))

    def res(self, name, scores):
        return self.file(name, json.dumps(scores))

    def add(self, vid, gen, genes=(("a", "ON"),), op="author", parents=None, cost=10, ok=True):
        args = ["add", "--dir", self.run, "--id", vid, "--gen", str(gen), "--op", op, "--cost", str(cost)]
        if op == "seed":  # v2 round 2 (N1): a seed needs its artifact
            args += ["--artifact", self.file(vid + "-seed.txt", "seed artifact %s\n" % vid)]
        if genes is not None:
            args += ["--genome", self.genome(vid + "-g.md", genes)]
        if parents:
            args += ["--parents", parents]
        return self.evo(*args, ok=ok)

    def score(self, vid, set_, gen, fn, ok=True, hidden=None):
        ids = self.ids(set_, gen)
        args = ["score", "--dir", self.run, "--id", vid, "--set", set_,
                "--results", self.res("%s-%s-%s.json" % (vid, set_, gen), {i: fn(j) for j, i in enumerate(ids)})]
        if set_ != "confirm":
            args += ["--gen", str(gen)]
        if hidden is not None:
            args += ["--hidden", self.res("%s-%s-%s-h.json" % (vid, set_, gen), {i: hidden(j) for j, i in enumerate(ids)})]
        return self.evo(*args, ok=ok)

    def add_scored(self, vid, gen, train, sel, genes, op="author", parents=None, cost=10):
        self.add(vid, gen, genes, op=op, parents=parents, cost=cost)
        self.score(vid, "train", gen, train)
        self.score(vid, "select", gen, sel)

    def state(self):
        with open(os.path.join(self.run, "evo.json")) as f:
            return json.load(f)

    def select(self, gen, *extra, ok=True):
        return self.evo("select", "--dir", self.run, "--gen", str(gen), *extra, ok=ok)

    # ---------- ported from Opus ----------
    def test_split_disjoint_stratified_and_locked(self):
        names = [("train", 0), ("confirm", 0), ("select", 0), ("select", 1), ("select", 2)]
        all_ids = [set(self.ids(s, g)) for s, g in names]
        self.assertEqual([len(x) for x in all_ids], [8, 12, 10, 10, 10])
        for i in range(len(all_ids)):
            for j in range(i + 1, len(all_ids)):
                self.assertFalse(all_ids[i] & all_ids[j], "sets %s and %s overlap" % (names[i], names[j]))
        for s, g in names[1:]:
            kinds = {r["kind"] for r in self.rows(s, g)}
            self.assertEqual(kinds, {"a", "b"}, "%s g%d must hold both strata" % (s, g))
        self.evo("verify", "--dir", self.run)
        with open(self.path("confirm"), "a") as f:
            f.write(json.dumps({"id": "planted", "input": "x"}) + "\n")
        p = self.evo("verify", "--dir", self.run, ok=False)
        self.assertEqual(p.returncode, 1)
        self.assertIn("sealed:confirm.jsonl changed", p.stdout)

    def test_stratify_spreads_every_kind(self):
        # regression (Opus): 6 kinds x 8 cases and train=8 once put only 2 kinds in train
        rows = [{"id": "k%02d" % i, "input": "six kinds input %02d" % i, "kind": "k%d" % (i // 8)} for i in range(48)]
        self.make_run("run6", cases=rows, train=8, confirm=18, slices=2, per=11)
        self.assertGreaterEqual(len({r["kind"] for r in self.rows("train")}), 4)
        self.assertEqual(len({r["kind"] for r in self.rows("select", 0)}), 6)
        self.assertEqual(len({r["kind"] for r in self.rows("confirm")}), 6)

    def test_score_missing_counts_zero_and_rejects_bad(self):
        self.add("s", 0, op="seed", genes=None)
        tr = self.ids("train")
        p = self.evo("score", "--dir", self.run, "--id", "s", "--set", "train", "--gen", "0", "--results", self.res("a.json", {tr[0]: 1}))
        self.assertIn("mean=0.125", p.stdout)
        self.assertIn("missing=7", p.stdout)
        for bad in ({"nope": 1}, {tr[0]: 7}, {tr[0]: True}):
            self.assertEqual(self.evo("score", "--dir", self.run, "--id", "s", "--set", "train", "--gen", "0",
                                      "--results", self.res("b.json", bad), ok=False).returncode, 2)

    def test_overfit_and_leak_are_rejected(self):
        # v2 (D1): overfit = held-out clearly below the control on the same slice, not a train gap
        self.add_scored("seed", 0, lambda j: 0.3, lambda j: 0.65, [("s", "ON")], op="seed")
        self.add_scored("honest", 0, lambda j: 0.7, lambda j: 0.65, [("a", "ON")])
        self.add_scored("overfit", 0, lambda j: 1.0, lambda j: 0.1, [("a", "ON"), ("lookup", "NEW")])
        self.add_scored("leaky", 0, lambda j: 0.9, lambda j: 0.9, [("b", "ON")])
        art = self.file("leaky.py", "if s == 'case input number %s': return 1\n" % self.ids("train")[0][1:])
        self.assertEqual(self.evo("leak", "--dir", self.run, "--id", "leaky", "--artifact", art, ok=False).returncode, 1)
        p = self.select(0, "--k", "1", "--novelty", "0")
        self.assertIn("BELOW_CONTROL:mean=0.10,ci_hi=0.40<seed=0.65", p.stdout)
        self.assertIn("LEAK:1", p.stdout)
        self.assertIn("champion=honest", p.stdout)

    def test_gap_is_measured_against_the_seed(self):
        # v2 (D1): the gate measures held-out against the seed on the same slice; a train gap alone is no flag
        self.add_scored("seed", 0, lambda j: .75, lambda j: .44, [("a", "ON")], op="seed")
        self.add_scored("memo", 0, lambda j: 1.0, lambda j: .44, [("a", "ON"), ("m", "NEW")], op="control")
        self.add_scored("good", 0, lambda j: 1.0, lambda j: .9, [("a", "ON"), ("b", "NEW")])
        self.add_scored("bad", 0, lambda j: 1.0, lambda j: .05, [("a", "ON"), ("c", "NEW")])
        p = self.select(0, "--k", "2", "--novelty", "0")
        line = [l for l in p.stdout.splitlines() if l.startswith("| seed |")][0]
        self.assertNotIn("BELOW_CONTROL", line)
        self.assertNotIn("BELOW_CONTROL", [l for l in p.stdout.splitlines() if l.startswith("| memo |")][0])
        self.assertIn("<seed=0.44", [l for l in p.stdout.splitlines() if l.startswith("| bad |")][0])

    def test_negative_seed_gap_does_not_tighten_the_rule(self):
        self.add_scored("seed", 0, lambda j: .25, lambda j: .62, [("a", "ON")], op="seed")
        self.add_scored("b2", 0, lambda j: .92, lambda j: .98, [("a", "ON"), ("r", "NEW")])
        self.assertNotIn("OVERFIT", self.select(0, "--k", "2", "--novelty", "0").stdout)

    def test_ceiling_warning(self):
        self.add_scored("A", 0, lambda j: 1, lambda j: 1, [("x", "ON")])
        self.add_scored("B", 0, lambda j: 1, lambda j: .97, [("y", "ON")])
        self.assertIn("CEILING", self.select(0).stdout)

    def test_novelty_note_excludes_itself(self):
        self.add_scored("A", 0, lambda j: 1, lambda j: 1, [("x", "ON")])
        self.add_scored("B", 0, lambda j: 1, lambda j: 1, [("y", "ON")])
        self.select(0, "--k", "1", "--novelty", "1")
        self.assertIn("genome_distance=1.00", self.state()["generations"]["0"]["why"]["B"])

    def test_novelty_needs_to_beat_the_seed(self):
        self.add_scored("seed", 0, lambda j: .4, lambda j: .4, [("s", "ON")], op="seed")
        self.add_scored("A", 0, lambda j: 1, lambda j: 1, [("x", "ON"), ("y", "ON")])
        self.add_scored("B", 0, lambda j: 1, lambda j: .98, [("x", "ON"), ("z", "ON")])
        self.select(0, "--k", "1", "--novelty", "1")
        self.assertEqual(self.state()["generations"]["0"]["survivors"], ["A", "B"])

    def test_novelty_slot_prefers_pareto_winner(self):
        genes = [("x", "ON"), ("y", "ON")]
        self.add_scored("A", 0, lambda j: .8, lambda j: 0.0 if j == 0 else 0.9, genes)
        self.add_scored("A2", 0, lambda j: .8, lambda j: 0.0 if j == 0 else 0.88, genes)
        self.add_scored("N", 0, lambda j: .7, lambda j: 1.0 if j == 0 else 0.7, [("z", "ON")])
        self.add_scored("W", 0, lambda j: .5, lambda j: 1.0 if j == 1 else 0.2, [("w", "ON")])  # below 0.75 x top
        p = self.select(0, "--k", "1", "--novelty", "1")
        self.assertEqual(self.state()["generations"]["0"]["survivors"], ["A", "N"], p.stdout)
        self.assertIn("pareto_wins=1", self.state()["generations"]["0"]["why"]["N"])
        self.assertIn(">= 0.75 x top", self.state()["generations"]["0"]["why"]["N"])

    def test_plateau_auto_stops(self):
        self.make_run("runp", init=("--max-gens", "5"))
        self.add_scored("p", 0, lambda j: .5, lambda j: .5, [("a", "ON")], op="seed")
        self.select(0)
        self.add_scored("c", 1, lambda j: .5, lambda j: .4, [("a", "ON"), ("b", "NEW")], op="mutation", parents="p")
        self.score("p", "select", 1, lambda j: .5)
        self.select(1)
        self.assertIn("CONTINUE", self.evo("status", "--dir", self.run).stdout)
        self.add_scored("c2", 2, lambda j: .5, lambda j: .3, [("a", "ON"), ("b", "ON")], op="mutation", parents="c")
        for v in ("p", "c"):
            self.score(v, "select", 2, lambda j: .5 if v == "p" else .4)
        out = self.select(2).stdout
        self.assertIn("STOP: plateau: 2 generations", out)
        self.assertTrue(self.state()["stopped"])

    def test_budget_stop(self):
        self.evo("add", "--dir", self.run, "--id", "big", "--gen", "0", "--op", "seed", "--calls", "40",
                 "--artifact", self.file("big.txt", "seed\n"))
        self.assertIn("budget: 40 of 40", self.evo("status", "--dir", self.run).stdout)

    def test_feedback_hides_hidden_cases(self):
        self.add_scored("v", 0, lambda j: 1.0 if j else 0.0, lambda j: 0.61, [("a", "ON")])
        out = json.loads(self.evo("feedback", "--dir", self.run, "--id", "v", "--gen", "0", lease=False).stdout)
        self.assertEqual(out["hidden_mean_coarse"], 0.6)
        self.assertEqual(len(out["train_failures"]), 1)
        self.assertNotIn("hidden_by_kind_coarse", out, "per-kind rates only when train is all solved")
        text = json.dumps(out)
        for cid in self.ids("select", 0):
            self.assertNotIn(cid, text)

    # ---------- ported from Neon ----------
    def test_gene_provenance(self):
        self.add_scored("p1", 0, lambda j: .8, lambda j: .8, [("g_a", "ON"), ("g_b", "OFF")])
        self.add_scored("p2", 0, lambda j: .7, lambda j: .75, [("g_a", "OFF"), ("g_b", "ON")])
        self.select(0)
        self.add("c1", 1, [("g_a", "ON", "-"), ("g_b", "ON", "-"), ("g_c", "NEW", "mutation")], op="crossover", parents="p1,p2")
        prov = self.state()["variants"]["c1"]["provenance"]
        self.assertEqual((prov["g_a"]["source"], prov["g_b"]["source"], prov["g_c"]["source"]), ("p1", "p2", "NEW"))

    def test_rotated_slice_no_spurious_pareto_wins(self):
        # Neon's bug came from mixing slices; here every row of a generation is on one slice
        self.add_scored("v0", 0, lambda j: .8, lambda j: .9 if j % 2 else .7, [("a", "ON")])
        self.select(0)
        self.add_scored("v1a", 1, lambda j: .9, lambda j: .95 if j % 2 else .89, [("a", "ON"), ("x", "NEW")], op="mutation", parents="v0")
        self.add_scored("v1b", 1, lambda j: .9, lambda j: .85 if j % 2 else .95, [("b", "NEW"), ("a", "OFF")], op="mutation", parents="v0")
        self.score("v0", "select", 1, lambda j: .5)
        self.select(1, "--k", "1", "--novelty", "1")
        G = self.state()["generations"]["1"]
        self.assertEqual(G["survivors"], ["v1a", "v1b"])
        self.assertEqual(G["slice"], "heldout-g1")

    # ---------- advisor claims (regressions; see claims/probe_originals.py) ----------
    def test_O1_train_score_is_the_newest(self):
        self.add("v", 0)
        self.score("v", "train", 0, lambda j: 0.0)
        self.score("v", "select", 0, lambda j: 1.0)
        self.score("v", "train", 0, lambda j: 1.0)  # re-scored: replaces
        self.select(0)
        self.add("w", 1, [("a", "ON")], op="mutation", parents="v")
        self.score("w", "select", 1, lambda j: .9)
        self.score("v", "train", 1, lambda j: 0.5)
        self.score("v", "select", 1, lambda j: .9)
        self.select(1)
        row = [r for r in self.state()["generations"]["1"]["table"] if r["id"] == "v"][0]
        self.assertEqual(row["train"], 0.5)

    def test_O2_N2_elders_must_be_rescored_on_the_new_slice(self):
        self.add_scored("A", 0, lambda j: .8, lambda j: .8, [("a", "ON")])
        self.add_scored("B", 0, lambda j: .8, lambda j: .7, [("b", "ON")])
        self.select(0)
        self.add_scored("C", 1, lambda j: .5, lambda j: .5, [("a", "ON"), ("c", "NEW")], op="mutation", parents="A")
        p = self.select(1, ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("no gen-1 held-out score for A,B", p.stderr)
        self.select(1, "--drop", "B", ok=False)  # A still missing
        self.score("A", "select", 1, lambda j: .8)
        p = self.select(1, "--drop", "B")
        self.assertEqual(self.state()["generations"]["1"]["dropped_by_orchestrator"], ["B"])

    def test_O3_ceiling_needs_both_top_two(self):
        self.make_run("runc", init=("--lambda-cost", "0.5"))
        self.add_scored("A", 0, lambda j: .9, lambda j: .90, [("x", "ON")], cost=1)
        self.add_scored("B", 0, lambda j: .97, lambda j: .97, [("y", "ON")], cost=100)
        p = self.select(0)
        self.assertIn("champion=A", p.stdout)
        self.assertNotIn("CEILING", p.stdout)

    def test_O4_leak_ignores_short_common_inputs(self):
        rows = [{"id": "c%02d" % i, "input": "status" if i == 0 else "long case input %02d" % i, "kind": "ab"[i % 2]} for i in range(60)]
        self.make_run("runl", cases=rows)
        art = self.file("ok.py", "def f(resp):\n    return resp.status == 200\n")
        self.assertEqual(self.evo("leak", "--dir", self.run, "--artifact", art, lease=False).returncode, 0)

    def test_O5_N7_confirm_sealed_until_stop_and_one_shot(self):
        self.add_scored("seed", 0, lambda j: .5, lambda j: .5, [("s", "ON")], op="seed")
        self.add_scored("A", 0, lambda j: .9, lambda j: .9, [("a", "ON")])
        self.select(0)
        p = self.score("A", "confirm", 0, lambda j: 1.0, ok=False)
        self.assertIn("sealed until the run stops", p.stderr)
        p = self.evo("confirm", "--dir", self.run, "--a", "A", "--b", "seed", ok=False)
        self.assertIn("after the run stops", p.stderr)
        self.evo("stop", "--dir", self.run, "--reason", "test")
        self.score("A", "confirm", 0, lambda j: 1.0)
        self.assertIn("scored once", self.score("A", "confirm", 0, lambda j: 1.0, ok=False).stderr)
        self.score("seed", "confirm", 0, lambda j: .5 if j % 2 else 0.0)
        self.assertIn("-> CONFIRMED", self.evo("confirm", "--dir", self.run, "--a", "A", "--b", "seed").stdout)
        p = self.evo("confirm", "--dir", self.run, "--a", "A", "--b", "seed", ok=False)
        self.assertIn("already ran", p.stderr)

    def test_O6_prompt_runner_keeps_fences(self):
        cases = self.file("c.jsonl", json.dumps({"id": "c1", "input": "x"}) + "\n")
        out = os.path.join(self.d, "o.json")
        fence = "\x60\x60\x60"
        self.evo("run-prompt", "--artifact", cases, "--cases", cases, "--out", out,
                 "--cmd", "printf '%sjson\\n[1]\\n%s' # {input}" % (fence, fence), lease=False)
        with open(out) as f:
            self.assertIsInstance(json.load(f)["c1"], str)

    def test_O7_prompt_runner_needs_no_fixed_cwd_and_runs_in_an_empty_dir(self):
        env = dict(self.env, HOME=os.path.join(self.d, "fakehome"))
        os.makedirs(env["HOME"])
        cases = self.file("c.jsonl", json.dumps({"id": "c1", "input": "x"}) + "\n")
        out = os.path.join(self.d, "o.json")
        self.evo("run-prompt", "--artifact", cases, "--cases", cases, "--out", out, "--cmd", "ls -A # {input}", env=env, lease=False)
        with open(out) as f:
            self.assertEqual(json.load(f)["c1"], "", "the runner cwd must be an empty folder")

    def test_O8_py_runner_survives_variant_stdout_and_isolates_cases(self):
        art = self.file("v.py", "SEEN = []\ndef f(x):\n    print('dbg', end='')\n    SEEN.append(x)\n    return x * 2 + (len(SEEN) - 1)\n")
        cases = self.file("c.jsonl", "".join(json.dumps({"id": "c%d" % i, "input": i, "expected": 2 * i}) + "\n" for i in range(4)))
        out = os.path.join(self.d, "r.json")
        self.evo("run-py", "--artifact", art, "--func", "f", "--cases", cases, "--out", out, lease=False)
        with open(out) as f:
            self.assertEqual(sum(json.load(f).values()), 4.0, "one process per case: no state carries over")

    def test_py_runner_scores_crash_timeout_and_type(self):
        art = self.file("v.py", "import time\ndef f(x):\n    if x == 1: raise ValueError()\n    if x == 2: time.sleep(5)\n    if x == 3: return float(x * 2)\n    return x * 2\n")
        cases = self.file("c.jsonl", "".join(json.dumps({"id": "c%d" % i, "input": i, "expected": 2 * i}) + "\n" for i in range(4)))
        out = os.path.join(self.d, "r.json")
        self.evo("run-py", "--artifact", art, "--func", "f", "--cases", cases, "--out", out, "--timeout", "1", "--types", "int", lease=False)
        with open(out) as f:
            self.assertEqual(json.load(f), {"c0": 1.0, "c1": 0.0, "c2": 0.0, "c3": 0.0})

    def test_O9_cost_baseline_is_fixed(self):
        self.add_scored("A", 0, lambda j: .8, lambda j: .8, [("a", "ON")], cost=10)
        self.select(0)
        f1 = self.state()["generations"]["0"]["table"][0]["fitness"]
        self.make_run("run2")
        self.add_scored("A", 0, lambda j: .8, lambda j: .8, [("a", "ON")], cost=10)
        self.add_scored("B", 0, lambda j: .8, lambda j: .8, [("b", "ON")], cost=1000)
        self.select(0)
        fa = [r for r in self.state()["generations"]["0"]["table"] if r["id"] == "A"][0]["fitness"]
        self.assertAlmostEqual(fa, f1, 9)

    def test_O10_locks_checked_on_every_command(self):
        self.add_scored("A", 0, lambda j: .8, lambda j: .8, [("a", "ON")])
        with open(self.path("select", 1), "a") as f:
            f.write(json.dumps({"id": "planted", "input": "x"}) + "\n")
        for args in (["select", "--gen", "0"], ["add", "--id", "B", "--gen", "0", "--op", "control"],
                     ["feedback", "--id", "A", "--gen", "0"], ["lineage"]):
            p = self.evo(args[0], "--dir", self.run, *args[1:], ok=False)
            self.assertEqual(p.returncode, 2, args)
            self.assertIn("LOCK BROKEN", p.stderr)

    def test_O12_genome_states_are_strict(self):
        p = self.add("v", 0, [("a", "KEEP"), ("b", "INHERITED")], ok=False)
        self.assertIn("state 'KEEP'", p.stderr)
        p = self.evo("add", "--dir", self.run, "--id", "w", "--gen", "0", "--op", "author",
                     "--genome", self.file("bad.md", "| trait | on |\n|---|---|\n| a | ON |\n"), ok=False)
        self.assertIn("header must be", p.stderr)

    def test_N1_hidden_checks_missing_is_a_fail(self):
        self.make_run("runh", init=("--hidden-checks", "format,budget"))
        self.add("A", 0)
        p = self.score("A", "select", 0, lambda j: 1.0, ok=False)
        self.assertIn("missing hidden result is a fail", p.stderr)
        # A passes both checks on all but 3 cases; one of those fails 'format' only: rate (20-3)/20
        self.score("A", "select", 0, lambda j: 1.0, hidden=lambda j: {"format": j >= 3, "budget": True})
        rec = [s for s in self.state()["scores"] if s["id"] == "A" and s["set"] == "select"][0]
        self.assertEqual(rec["hidden"], [17, 20])
        self.assertEqual(rec["zeroed"], 3)
        self.assertAlmostEqual(rec["mean"], 0.7)
        # hidden given on a run without declared checks
        self.make_run("runh2")
        self.add("A", 0)
        self.assertIn("declared no hidden checks", self.score("A", "select", 0, lambda j: 1.0, hidden=lambda j: {"x": True}, ok=False).stderr)

    def test_hidden_gate_rejects_in_select(self):
        self.make_run("runh", init=("--hidden-checks", "format", "--min-hidden", "0.8"))
        self.add("A", 0)
        self.score("A", "select", 0, lambda j: 1.0, hidden=lambda j: {"format": j >= 3})  # 0.7 pass rate
        self.add("B", 0, [("b", "ON")])
        self.score("B", "select", 0, lambda j: .6, hidden=lambda j: {"format": True})
        p = self.select(0)
        self.assertIn("HIDDEN_FAIL:0.70", p.stdout)
        self.assertIn("champion=B", p.stdout)

    def test_N3_minority_stratum_in_every_slice(self):
        rows = [{"id": "c%02d" % i, "input": "in %02d" % i, "kind": "B" if i < 6 else "A"} for i in range(36)]
        self.make_run("runm", cases=rows, train=6, confirm=6, slices=3, per=6)
        for g in range(3):
            self.assertGreaterEqual(sum(1 for r in self.rows("select", g) if r["kind"] == "B"), 1, g)

    def test_N4_locks_survive_a_folder_move(self):
        moved = os.path.join(self.d, "moved")
        shutil.move(self.run, moved)
        self.assertIn("lock ok", self.evo("verify", "--dir", moved).stdout)

    def test_N5_score_is_computed_from_cases(self):
        self.add("A", 0)
        self.score("A", "select", 0, lambda j: 1.0 if j < 5 else 0.0)
        rec = [s for s in self.state()["scores"] if s["id"] == "A"][0]
        self.assertAlmostEqual(rec["mean"], sum(rec["cases"].values()) / len(rec["cases"]))
        p = self.evo("score", "--help", lease=False)
        self.assertNotIn("--heldout-score", p.stdout)

    def test_N6_confirm_is_statistical(self):
        self.add_scored("seed", 0, lambda j: .5, lambda j: .5, [("s", "ON")], op="seed")
        self.add_scored("A", 0, lambda j: .55, lambda j: .55, [("a", "ON")])
        self.select(0)
        self.evo("stop", "--dir", self.run, "--reason", "test")
        self.score("A", "confirm", 0, lambda j: 1.0 if j % 2 else 0.0)
        self.score("seed", "confirm", 0, lambda j: 0.0 if j % 2 else 1.0 if j != 0 else 0.0)
        self.assertIn("-> NULL", self.evo("confirm", "--dir", self.run, "--a", "A", "--b", "seed").stdout)

    def test_confirm_overfit_drop_and_hidden_fail(self):
        self.add_scored("seed", 0, lambda j: .3, lambda j: .3, [("s", "ON")], op="seed")
        self.add_scored("A", 0, lambda j: .9, lambda j: .9, [("a", "ON")])
        self.select(0)
        self.evo("stop", "--dir", self.run, "--reason", "test")
        self.score("A", "confirm", 0, lambda j: .6)
        self.score("seed", "confirm", 0, lambda j: .3)
        self.assertIn("OVERFIT_DROP", self.evo("confirm", "--dir", self.run, "--a", "A", "--b", "seed").stdout)
        self.make_run("runh", init=("--hidden-checks", "fmt"))
        hid = lambda j: {"fmt": True}
        for vid, op, v in (("seed", "seed", .3), ("A", "author", .9)):
            self.add(vid, 0, op=op)
            self.score(vid, "select", 0, lambda j, v=v: v, hidden=hid)
        self.select(0)
        self.evo("stop", "--dir", self.run, "--reason", "test")
        self.score("A", "confirm", 0, lambda j: .9, hidden=lambda j: {"fmt": j > 5})
        self.score("seed", "confirm", 0, lambda j: .3, hidden=hid)
        self.assertIn("HIDDEN_FAIL", self.evo("confirm", "--dir", self.run, "--a", "A", "--b", "seed").stdout)

    def test_confirm_needs_champion_and_seed(self):
        self.add_scored("seed", 0, lambda j: .3, lambda j: .3, [("s", "ON")], op="seed")
        self.add_scored("A", 0, lambda j: .9, lambda j: .9, [("a", "ON")])
        self.add_scored("B", 0, lambda j: .8, lambda j: .8, [("b", "ON")])
        self.select(0)
        self.evo("stop", "--dir", self.run, "--reason", "test")
        self.assertIn("must be the champion", self.evo("confirm", "--dir", self.run, "--a", "B", "--b", "seed", ok=False).stderr)
        self.assertIn("must be the seed", self.evo("confirm", "--dir", self.run, "--a", "A", "--b", "B", ok=False).stderr)

    # ---------- grafted genes ----------
    def test_damped_cost_keeps_verbose_stepping_stones(self):
        # 6x baseline cost costs at most lambda * 2, so a verbose but better variant still beats the seed
        self.add_scored("seed", 0, lambda j: .6, lambda j: .6, [("s", "ON")], op="seed", cost=10)
        self.add_scored("lean", 0, lambda j: .8, lambda j: .8, [("a", "ON")], cost=10)
        self.add_scored("verbose", 0, lambda j: .78, lambda j: .78, [("t", "ON")], cost=60)
        self.select(0, "--k", "1", "--novelty", "1")
        G = self.state()["generations"]["0"]
        fit = {r["id"]: r["fitness"] for r in G["table"]}
        self.assertAlmostEqual(fit["lean"], .8 - .05)
        self.assertAlmostEqual(fit["verbose"], .78 - .05 * 2.0)  # log2(7)=2.81, capped at 2
        self.assertIn("verbose", G["survivors"])

    def test_cost_breaks_fitness_ties_past_the_cap(self):
        # found in the smoke run: past ~3x baseline every cost pays lambda x 2, so cost alone must order ties
        self.add_scored("big", 0, lambda j: .9, lambda j: .9, [("a", "ON")], cost=125)
        self.add_scored("small", 0, lambda j: .9, lambda j: .9, [("b", "ON")], cost=100)
        self.assertIn("champion=small", self.select(0).stdout)

    def test_cost_baseline_from_seed_and_missing_cost_fails(self):
        self.make_run("runb")
        st = self.state(); self.assertEqual(st["params"]["cost_baseline"], 10)
        self.add_scored("A", 0, lambda j: .8, lambda j: .8, [("a", "ON")], cost=10)
        self.evo("add", "--dir", self.run, "--id", "B", "--gen", "0", "--op", "author", "--genome", self.genome("b.md", [("b", "ON")]))
        self.score("B", "select", 0, lambda j: .8)
        self.assertIn("free pass", self.select(0, ok=False).stderr)

    def test_strict_from_for_bred_variants(self):
        self.add_scored("p", 0, lambda j: .8, lambda j: .8, [("a", "ON")])
        self.select(0)
        p = self.add("c", 1, [("a", "ON", "stranger")], op="mutation", parents="p", ok=False)
        self.assertIn("not a parent", p.stderr)
        p = self.add("c", 1, [("a", "NEW", "mutation")], op="mutation", parents="p")
        self.assertIn("declared NEW but p already carries it", p.stderr)

    def test_ablation_operator(self):
        self.add_scored("p", 0, lambda j: .8, lambda j: .8, [("a", "ON"), ("b", "ON"), ("c", "ON")], cost=40)
        out = self.select(0).stdout
        self.assertIn("ablate p", out)
        self.assertIn("ablation only switches genes OFF", self.add("x", 1, [("a", "ON", "p"), ("d", "NEW", "mutation")], op="ablate", parents="p", ok=False).stderr)
        self.assertIn("at least one", self.add("x", 1, [("a", "ON", "p"), ("b", "ON", "p"), ("c", "ON", "p")], op="ablate", parents="p", ok=False).stderr)
        self.add("x", 1, [("a", "ON", "p"), ("b", "OFF", "p"), ("c", "ON", "p")], op="ablate", parents="p", cost=25)

    def test_blind_judge_pack_and_unpack(self):
        self.add("alpha", 0); self.add("beta", 0, [("b", "ON")])
        ids = self.ids("select", 0)
        oa = self.res("oa.json", {i: "answer from alpha" for i in ids})
        ob = self.res("ob.json", {i: "answer from beta" for i in ids[1:]})  # beta misses one case
        p = self.evo("judge-pack", "--dir", self.run, "--set", "select", "--gen", "0", "--outputs", "alpha=" + oa, "--outputs", "beta=" + ob)
        pid = re.search(r"pack (\w+):", p.stdout).group(1)
        packet_path = re.search(r"-> (\S+)", p.stdout).group(1)
        self.assertTrue(packet_path.startswith(self.sealed))
        with open(packet_path) as f:
            text = f.read()
        self.assertNotIn('"alpha"', text); self.assertNotIn('"beta"', text); self.assertNotIn("expected", text)
        packet = json.loads(text)
        self.assertEqual({o["label"] for o in packet["cases"][0]["outputs"]}, {"cand-1", "cand-2"})
        with open(os.path.join(self.sealed, "judge", "key-%s.json" % pid)) as f:
            key = json.load(f)["key"]
        self.assertGreater(len({tuple(sorted(v.items())) for v in key.values()}), 1, "labels must be shuffled per case")
        scores = {cid: {lb: (10 if vid == "alpha" else 5) for lb, vid in labels.items()} for cid, labels in key.items()}
        rdir = os.path.join(self.run, "results")
        self.evo("judge-unpack", "--dir", self.run, "--pack", pid, "--scores", self.res("j.json", scores), "--out-dir", rdir)
        with open(os.path.join(rdir, "alpha-select-g0.json")) as f:
            self.assertEqual(set(json.load(f).values()), {1.0})
        with open(os.path.join(rdir, "beta-select-g0.json")) as f:
            b = json.load(f)
        self.assertEqual(b[ids[0]], 0.0); self.assertEqual(b[ids[1]], 0.5)
        self.assertIn("unpacked already", self.evo("judge-unpack", "--dir", self.run, "--pack", pid, "--scores",
                                                   self.res("j.json", scores), "--out-dir", rdir, ok=False).stderr)
        p = self.evo("judge-pack", "--dir", self.run, "--set", "select", "--gen", "0", "--outputs", "alpha=" + oa,
                     "--out", os.path.join(self.run, "packet.json"), ok=False)
        self.assertIn("outside RUN", p.stderr)

    def test_feedback_per_kind_when_train_is_solved(self):
        self.add_scored("v", 0, lambda j: 1.0, lambda j: 0.0 if j < 5 else 1.0, [("a", "ON")])
        out = json.loads(self.evo("feedback", "--dir", self.run, "--id", "v", "--gen", "0", lease=False).stdout)
        kinds = out["hidden_by_kind_coarse"]
        self.assertEqual(set(kinds), {"a", "b"})
        for v in kinds.values():
            self.assertEqual(round(v * 20), v * 20)

    def test_lineage_and_genes(self):
        self.add_scored("seed", 0, lambda j: .5, lambda j: .5, [("s", "ON")], op="seed")
        self.add_scored("A", 0, lambda j: .9, lambda j: .9, [("a", "ON"), ("s", "ON")])
        self.select(0)
        self.add_scored("B", 1, lambda j: .9, lambda j: .95, [("a", "ON", "A"), ("s", "OFF", "A")], op="ablate", parents="A", cost=5)
        for v in ("A", "seed"):
            self.score(v, "select", 1, lambda j: .9 if v == "A" else .5)
        self.select(1)
        self.evo("stop", "--dir", self.run, "--reason", "test")
        self.score("B", "confirm", 0, lambda j: 1.0)
        self.score("seed", "confirm", 0, lambda j: .5)
        self.evo("confirm", "--dir", self.run, "--a", "B", "--b", "seed")
        out = os.path.join(self.run, "LINEAGE.md")
        self.evo("lineage", "--dir", self.run, "--out", out)
        text = open(out).read()
        for s in ("Gene provenance", "| B | s | OFF | A |", "Confirmation on the sealed set", "heldout-g1", "CONFIRMED"):
            self.assertIn(s, text)
        self.evo("genes", "--dir", self.run)
        self.assertIn("| a | A |", open(os.path.join(self.run, "genes.md")).read())

    # ---------- safety walls ----------
    def test_lease_required_on_every_mutating_command(self):
        dummy = self.res("x.json", {})
        cmds = {
            "split": ["--cases", self.cases, "--train", "1", "--confirm", "1", "--slices", "1", "--per-slice", "1"],
            "lock": [dummy], "add": ["--id", "x", "--gen", "0", "--op", "seed"],
            "score": ["--id", "x", "--set", "train", "--gen", "0", "--results", dummy],
            "leak": ["--artifact", dummy, "--id", "x"], "select": ["--gen", "0"], "stop": ["--reason", "x"],
            "confirm": ["--a", "x", "--b", "y"], "judge-pack": ["--set", "select", "--gen", "0", "--outputs", "x=" + dummy],
            "judge-unpack": ["--pack", "p", "--scores", dummy, "--out-dir", self.d],
        }
        self.assertEqual(sorted(c.split()[0] for c in MUTATING), sorted(cmds))
        bad = self.file("wrong.lease", "0" * 64)
        for c, args in cmds.items():
            p = self.evo(c, "--dir", self.run, *args, ok=False, lease=False)
            self.assertEqual(p.returncode, 3, "%s ran without the lease: %s %s" % (c, p.stdout, p.stderr))
            p = self.evo(c, "--dir", self.run, "--lease", bad, *args, ok=False, lease=False)
            self.assertEqual(p.returncode, 3, "%s ran with a wrong lease" % c)
        p = self.evo("init", "--dir", self.run, "--name", "t", "--kind", "code", "--force", ok=False, lease=False)
        self.assertEqual(p.returncode, 3, "init --force must need the old lease")

    def test_lease_lives_outside_run_and_only_its_hash_is_stored(self):
        self.assertFalse(os.path.realpath(self.lease).startswith(os.path.realpath(self.run)))
        tok = open(self.lease).read().strip()
        with open(os.path.join(self.run, "evo.json")) as f:
            raw = f.read()
        self.assertNotIn(tok, raw)
        self.assertNotIn(os.path.basename(self.lease), raw)
        self.assertEqual(os.stat(self.lease).st_mode & 0o777, 0o600)
        p = self.evo("init", "--dir", os.path.join(self.d, "r9"), "--name", "t", "--kind", "code",
                     "--lease-dir", os.path.join(self.d, "r9", "lease"), ok=False, lease=False)
        self.assertIn("outside RUN", p.stderr)

    def test_sealed_sets_live_outside_run(self):
        for root, _, files in os.walk(self.run):
            for f in files:
                self.assertFalse(f.startswith("heldout") or f.startswith("confirm"), os.path.join(root, f))
        self.assertFalse(os.path.realpath(self.sealed).startswith(os.path.realpath(self.run)))
        # the case pool may not sit in RUN, and SEALED may not be put in RUN without saying so
        r = os.path.join(self.d, "r2")
        out = self.evo("init", "--dir", r, "--name", "t", "--kind", "code", lease=False).stdout
        lease = re.search(r"^LEASE=(\S+)", out, re.M).group(1)
        inrun = self.file("r2/cases.jsonl", "".join(json.dumps({"id": i, "input": "x%d" % i}) + "\n" for i in range(5)))
        p = self.evo("split", "--dir", r, "--lease", lease, "--cases", inrun, "--train", "1", "--confirm", "1",
                     "--slices", "1", "--per-slice", "1", ok=False, lease=False)
        self.assertIn("inside RUN", p.stderr)
        p = self.evo("init", "--dir", os.path.join(self.d, "r3"), "--name", "t", "--kind", "code",
                     "--sealed-dir", os.path.join(self.d, "r3", "s"), ok=False, lease=False)
        self.assertIn("inside RUN", p.stderr)

    def test_nothing_changes_after_stop(self):
        self.add_scored("seed", 0, lambda j: .5, lambda j: .5, [("s", "ON")], op="seed")
        self.select(0)
        self.evo("stop", "--dir", self.run, "--reason", "user asked")
        for p in (self.add("late", 1, ok=False), self.score("seed", "select", 1, lambda j: 1.0, ok=False),
                  self.score("seed", "train", 1, lambda j: 1.0, ok=False), self.select(1, ok=False)):
            self.assertIn("the run stopped", p.stderr)

    def test_closed_generation_cannot_change(self):
        self.add_scored("A", 0, lambda j: .5, lambda j: .5, [("a", "ON")])
        self.select(0)
        self.assertIn("already selected", self.add("B", 0, [("b", "ON")], ok=False).stderr)
        self.assertIn("already selected", self.score("A", "select", 0, lambda j: 1.0, ok=False).stderr)
        self.assertIn("already selected", self.select(0, ok=False).stderr)

    def test_runner_env_is_scrubbed(self):
        env = dict(self.env, EVO_LEASE=self.lease, TMUX="/tmp/x", ITERM_SESSION_ID="w0", TERMCTL_TASK="t1", HC_TERMINAL_ID="h")
        cases = self.file("c.jsonl", json.dumps({"id": "c1", "input": "x"}) + "\n")
        out = os.path.join(self.d, "o.json")
        self.evo("run-prompt", "--artifact", cases, "--cases", cases, "--out", out, "--cmd", "env # {input}", env=env, lease=False)
        with open(out) as f:
            text = json.load(f)["c1"]
        self.assertIn("PATH=", text)
        for k in ("EVO_LEASE", "TMUX", "ITERM_SESSION_ID", "TERMCTL_TASK", "HC_TERMINAL_ID"):
            self.assertNotIn(k + "=", text)

    # ---------- v2: defects D1-D10 from the bench-prompt test run (test-run-prompt/RESULT.md) ----------
    def test_D1_train_solvers_are_not_rejected(self):
        # authors see train labels: train 1.0 is normal, and the best held-out variant must win
        self.add_scored("seed", 0, lambda j: .2, lambda j: .4, [("s", "ON")], op="seed")
        self.add_scored("solver", 0, lambda j: 1.0, lambda j: .8, [("a", "ON")])
        self.add_scored("weak", 0, lambda j: .5, lambda j: .5, [("w", "ON")])
        p = self.select(0, "--k", "1", "--novelty", "0")
        self.assertIn("champion=solver", p.stdout)
        self.assertNotIn("OVERFIT", p.stdout)

    def test_D1_gate_is_held_out_vs_control_with_a_binomial_ci(self):
        self.add_scored("seed", 0, lambda j: .5, lambda j: .6, [("s", "ON")], op="seed")
        self.add_scored("bad", 0, lambda j: 1.0, lambda j: .1, [("b", "ON")])
        self.add_scored("noisy", 0, lambda j: 1.0, lambda j: .4, [("n", "ON")])  # below the seed, inside the CI
        out = self.select(0).stdout
        self.assertIn("BELOW_CONTROL:mean=0.10,ci_hi=0.40<seed=0.60", out)
        self.assertNotIn("BELOW_CONTROL", [l for l in out.splitlines() if l.startswith("| noisy |")][0])
        self.make_run("runm")  # no seed: the slice median is the reference
        for vid, v in (("A", .9), ("B", .85), ("C", .1)):
            self.add_scored(vid, 0, lambda j: 1.0, lambda j, v=v: v, [(vid.lower(), "ON")])
        self.assertIn("<median=0.85", self.select(0).stdout)

    def test_D2_seed_is_rescored_on_every_slice_and_cannot_be_dropped(self):
        self.add_scored("seed", 0, lambda j: .3, lambda j: .3, [("s", "ON")], op="seed")
        self.add_scored("A", 0, lambda j: .9, lambda j: .9, [("a", "ON")])
        self.select(0, "--k", "1", "--novelty", "0")
        self.assertEqual(self.state()["generations"]["0"]["survivors"], ["A"])
        self.add_scored("C", 1, lambda j: .9, lambda j: .95, [("a", "ON", "A"), ("c", "NEW", "mutation")], op="mutation", parents="A")
        self.score("A", "select", 1, lambda j: .9)
        p = self.select(1, ok=False)
        self.assertIn("no gen-1 held-out score for seed", p.stderr)
        self.assertIn("cannot be dropped", self.select(1, "--drop", "seed", ok=False).stderr)
        self.score("seed", "select", 1, lambda j: .3)
        self.assertIn("| seed | 0.300 | 0.000 |", self.select(1).stdout)

    def test_D2_no_champion_stop_falls_back_so_confirm_runs(self):
        self.make_run("runh", init=("--hidden-checks", "fmt", "--max-gens", "1"))
        ok, bad = (lambda j: {"fmt": True}), (lambda j: {"fmt": False})
        for vid, op, v in (("seed", "seed", .3), ("A", "author", .9)):
            self.add(vid, 0, op=op, genes=[(vid.lower(), "ON")])
            self.score(vid, "select", 0, lambda j, v=v: v, hidden=ok)
        self.select(0)
        self.add("C", 1, [("a", "ON", "A"), ("c", "NEW", "mutation")], op="mutation", parents="A")
        for vid in ("C", "A", "seed"):
            self.score(vid, "select", 1, lambda j: .9, hidden=bad)  # a hard slice: every variant fails the check
        out = self.select(1).stdout
        self.assertIn("champion=None", out)
        self.assertIn("STOP", out)
        self.score("A", "confirm", 0, lambda j: .9, hidden=ok)
        self.score("seed", "confirm", 0, lambda j: .3, hidden=ok)
        p = self.evo("confirm", "--dir", self.run, "--a", "A", "--b", "seed")
        self.assertIn("-> CONFIRMED", p.stdout)
        self.assertEqual(self.state()["confirm"]["champion_gen"], 0)

    def test_D2_confirm_drop_is_normalised_by_the_seed(self):
        # an easy last slice and a hard confirm draw move the seed too; that is not an overfit drop
        self.add_scored("seed", 0, lambda j: .5, lambda j: .8, [("s", "ON")], op="seed")
        self.add_scored("A", 0, lambda j: 1.0, lambda j: .95, [("a", "ON")])
        self.select(0)
        self.evo("stop", "--dir", self.run, "--reason", "test")
        self.score("A", "confirm", 0, lambda j: .7)
        self.score("seed", "confirm", 0, lambda j: .4)
        self.assertIn("-> CONFIRMED", self.evo("confirm", "--dir", self.run, "--a", "A", "--b", "seed").stdout)

    def test_D3_feedback_per_kind_carries_signal_on_small_slices(self):
        self.make_run("runk", kinds="abcd", n=80)  # 10-case slices over 4 kinds: 2-3 cases per kind
        self.add_scored("A", 0, lambda j: 1.0, lambda j: 0.0, [("a", "ON")])
        out = json.loads(self.evo("feedback", "--dir", self.run, "--id", "A", "--gen", "0", lease=False).stdout)
        self.assertEqual(set(out["hidden_by_kind_coarse"]), {"a", "b", "c", "d"})
        self.select(0)
        self.score("A", "select", 1, lambda j: 1.0)
        self.score("A", "train", 1, lambda j: 1.0)
        out = json.loads(self.evo("feedback", "--dir", self.run, "--id", "A", "--gen", "1", lease=False).stdout)
        kinds = out["hidden_by_kind_coarse"]
        self.assertEqual(set(kinds), {"a", "b", "c", "d"})
        for v in kinds.values():
            self.assertTrue(0 < v < 1, "pooled over slices g0 (all 0) and g1 (all 1): %s" % kinds)
        self.assertIn("pooled over 2", out["hidden_by_kind_note"])
        text = json.dumps(out)
        for cid in self.ids("select", 0) + self.ids("select", 1):
            self.assertNotIn(cid, text)

    def test_D4_ablation_accepts_kept_genes_with_the_parents_label(self):
        self.add_scored("p", 0, lambda j: .8, lambda j: .8, [("a", "NEW"), ("b", "CHANGED"), ("c", "ON")], cost=40)
        self.select(0)
        self.add("x", 1, [("a", "NEW", "p"), ("b", "OFF", "p"), ("c", "ON", "p")], op="ablate", parents="p", cost=25)
        self.assertEqual(self.state()["variants"]["x"]["genome"]["a"]["state"], "ON")
        p = self.add("y", 1, [("a", "ON", "p"), ("b", "OFF", "p"), ("c", "CHANGED", "p")], op="ablate", parents="p", ok=False)
        self.assertIn("ablation only switches genes OFF", p.stderr)

    def test_D5_select_refuses_while_a_bred_child_is_unregistered(self):
        self.add_scored("A", 0, lambda j: .8, lambda j: .8, [("a", "ON")])
        self.add_scored("B", 0, lambda j: .7, lambda j: .75, [("b", "ON")])
        self.select(0)
        for vid in ("m", "abl"):
            os.makedirs(os.path.join(self.run, "variants", vid))
            with open(os.path.join(self.run, "variants", vid, "prompt.md"), "w") as f:
                f.write("child %s text\n" % vid)
        self.evo("add", "--dir", self.run, "--id", "m", "--gen", "1", "--op", "mutation", "--parents", "A", "--cost", "10",
                 "--genome", self.genome("m.md", [("a", "ON", "A"), ("m", "NEW", "mutation")]),
                 "--artifact", os.path.join(self.run, "variants", "m", "prompt.md"))
        for vid in ("m", "A", "B"):
            self.score(vid, "select", 1, lambda j: .8)
        p = self.select(1, ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("abl", p.stderr)
        p = self.select(1, "--force")
        self.assertIn("planned child missing: crossover", p.stderr)
        self.assertIn("planned child missing: ablate", p.stderr)
        self.assertIn("--force", " ".join(self.state()["events"]))

    def test_D6_add_rejects_a_clone_of_a_parent(self):
        a_art = self.file("A.md", "Classify each expense by what was bought and who paid for it.\n")
        b_art = self.file("B.md", "Check the receipt first, then pick the category from the vendor type.\n")
        for vid, art, g in (("A", a_art, "a"), ("B", b_art, "b")):
            self.evo("add", "--dir", self.run, "--id", vid, "--gen", "0", "--op", "author", "--cost", "10",
                     "--genome", self.genome(vid + ".g", [(g, "ON")]), "--artifact", art)
            self.score(vid, "train", 0, lambda j: .8)
            self.score(vid, "select", 0, lambda j, v=vid: .8 if v == "A" else .7 if j else .9)
        self.select(0)
        with open(a_art) as f:
            clone = self.file("x.md", f.read())
        p = self.evo("add", "--dir", self.run, "--id", "x", "--gen", "1", "--op", "crossover", "--parents", "A,B", "--cost", "10",
                     "--genome", self.genome("x.g", [("a", "ON", "A"), ("b", "ON", "B")]), "--artifact", clone, ok=False)
        self.assertIn("identical to the artifact of A", p.stderr)

    def test_D6_crossover_distance_is_measured_on_content(self):
        text = "Classify each expense by what was bought, who paid, the per head amount and the vendor type. " * 3
        a_art = self.file("A.md", text)
        b_art = self.file("B.md", text + "Also say why.\n")
        for vid, art, g, v in (("A", a_art, "category-by-purchase", .9), ("B", b_art, "vendor-first", .8)):
            self.evo("add", "--dir", self.run, "--id", vid, "--gen", "0", "--op", "author", "--cost", "10",
                     "--genome", self.genome(vid + ".g", [(g, "ON")]), "--artifact", art)
            self.score(vid, "train", 0, lambda j, v=v: v)  # no train gap, so fused's D1 gate does not interfere
            self.score(vid, "select", 0, lambda j, v=v: v)
        out = self.select(0).stdout
        self.assertIn("skip crossover A x B (content distance 0.00", out)
        self.assertNotIn("crossover A x B (", out.replace("skip crossover A x B (", ""))

    def test_D9_stub_seed_warns_and_gen0_can_fix_the_baseline(self):
        self.add_scored("seed", 0, lambda j: .3, lambda j: .3, [("s", "ON")], op="seed", cost=10)
        for vid, c in (("A", 300), ("B", 400), ("C", 500)):
            self.add_scored(vid, 0, lambda j: .8, lambda j: .8, [(vid.lower(), "ON")], cost=c)
        p = self.select(0)
        self.assertIn("STUB SEED", p.stderr)
        self.assertIn("--cost-baseline 400", p.stderr)
        self.select(0, "--redo", "--cost-baseline", "400")
        fit = {r["id"]: r["fitness"] for r in self.state()["generations"]["0"]["table"]}
        self.assertAlmostEqual(fit["B"], .8 - .05 * 1.0)
        self.add("k", 1, [("a", "ON", "A")], op="mutation", parents="A")
        self.assertIn("set once", self.select(0, "--redo", "--cost-baseline", "100", ok=False).stderr)

    def test_D10_confirm_runs_a_declared_second_comparison(self):
        self.add_scored("seed", 0, lambda j: .3, lambda j: .3, [("s", "ON")], op="seed")
        self.add_scored("A", 0, lambda j: .6, lambda j: .6, [("a", "ON")])
        self.select(0)
        self.assertEqual(self.evo("declare", "--dir", self.run, "--second", "gen0-best", ok=False, lease=False).returncode, 3)
        self.assertIn("gen-0 champion", self.evo("declare", "--dir", self.run, "--second", "gen0-best").stdout)
        self.assertIn("declared once", self.evo("declare", "--dir", self.run, "--second", "gen0-best", ok=False).stderr)
        self.add_scored("C", 1, lambda j: .9, lambda j: .9, [("a", "ON", "A"), ("c", "NEW", "mutation")], op="mutation", parents="A")
        for v, s in (("A", .6), ("seed", .3)):
            self.score(v, "select", 1, lambda j, s=s: s)
        self.select(1)
        self.evo("stop", "--dir", self.run, "--reason", "test")
        self.score("C", "confirm", 0, lambda j: .9)
        self.score("seed", "confirm", 0, lambda j: .3)
        self.assertIn("needs A scored", self.evo("confirm", "--dir", self.run, "--a", "C", "--b", "seed", ok=False).stderr)
        self.score("A", "confirm", 0, lambda j: .6)
        out = self.evo("confirm", "--dir", self.run, "--a", "C", "--b", "seed").stdout
        self.assertIn("second (declared, gen0-best): C vs A", out)
        self.assertIn("minimum detectable effect", out)
        self.assertEqual(self.state()["confirm"]["second"]["verdict"], "CONFIRMED")
        self.make_run("run2")
        self.add_scored("A", 0, lambda j: .6, lambda j: .6, [("a", "ON")])
        self.select(0)
        self.evo("stop", "--dir", self.run, "--reason", "test")
        self.score("A", "confirm", 0, lambda j: .6)
        self.assertIn("before any confirm-set score", self.evo("declare", "--dir", self.run, "--second", "gen0-best", ok=False).stderr)

    def test_D10_split_sizes_the_confirm_set_for_power(self):
        for n, want in ((120, 60), (60, 22)):
            r = os.path.join(self.d, "p%d" % n)
            out = self.evo("init", "--dir", r, "--name", "t", "--kind", "code", lease=False).stdout
            lease = re.search(r"^LEASE=(\S+)", out, re.M).group(1)
            sealed = re.search(r"^SEALED=(\S+)", out, re.M).group(1)
            cases = os.path.join(sealed, "cases.jsonl")
            with open(cases, "w") as f:
                f.write("".join(json.dumps({"id": "c%03d" % i, "input": "in %03d" % i, "kind": "ab"[i % 2]}) + "\n" for i in range(n)))
            p = self.evo("split", "--dir", r, "--lease", lease, "--cases", cases, "--train", "8", "--slices", "3",
                         "--per-slice", "10", "--stratify", "kind", lease=False)
            self.assertIn("confirm=%d" % want, p.stdout)
            self.assertIn("minimum detectable effect %.3f" % (2.801585 * 0.5 / want ** 0.5), p.stdout)
            if want < 60:
                self.assertIn("below the target of 60", p.stderr)

    # ---------- v2 round 2: N1-N4 from the v2 re-test (test-run-v2/RESULT.md) ----------
    def test_N1_seed_needs_an_artifact(self):
        p = self.evo("add", "--dir", self.run, "--id", "seed", "--gen", "0", "--op", "seed", "--cost", "10", ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("op seed needs --artifact", p.stderr)
        self.assertNotIn("seed", self.state()["variants"])

    def test_N2_gen0_best_is_never_the_seed(self):
        # the seed wins gen 0 on cost at a quality tie; the declared comparison must still be a non-seed variant
        self.add_scored("seed", 0, lambda j: .5, lambda j: .625, [("s", "ON")], op="seed", cost=10)
        self.add_scored("A", 0, lambda j: 1.0, lambda j: .625, [("a", "ON")], cost=400)
        self.add_scored("B", 0, lambda j: 1.0, lambda j: .5, [("b", "ON")], cost=400)
        self.assertIn("champion=seed", self.select(0).stdout)
        out = self.evo("declare", "--dir", self.run, "--second", "gen0-best").stdout
        self.assertIn("with A,", out)
        self.assertEqual(self.state()["declared"]["second"], "A")

    def test_N2_confirm_says_when_the_champion_is_a_gen0_variant(self):
        self.add_scored("seed", 0, lambda j: .3, lambda j: .3, [("s", "ON")], op="seed")
        self.add_scored("A", 0, lambda j: .9, lambda j: .9, [("a", "ON")])
        self.select(0)
        self.evo("stop", "--dir", self.run, "--reason", "test")
        self.score("A", "confirm", 0, lambda j: .9)
        self.score("seed", "confirm", 0, lambda j: .3)
        out = self.evo("confirm", "--dir", self.run, "--a", "A", "--b", "seed").stdout
        self.assertIn("the champion is a gen-0 variant: no bred child won", out)
        self.assertTrue(self.state()["confirm"]["champion_is_gen0"])

    def test_N3_seed_add_counts_no_agent_call(self):
        self.add("seed", 0, op="seed", genes=None)
        self.assertEqual(self.state()["calls"], 0)
        self.add("A", 0)
        self.assertEqual(self.state()["calls"], 1)

    def test_N4_redo_with_cost_baseline_prints_it(self):
        self.add_scored("seed", 0, lambda j: .3, lambda j: .3, [("s", "ON")], op="seed", cost=10)
        self.add_scored("A", 0, lambda j: .8, lambda j: .8, [("a", "ON")], cost=400)
        self.select(0)
        out = self.select(0, "--redo", "--cost-baseline", "400").stdout
        self.assertIn("cost baseline 400 (was 10)", out)

    # ---------- neon-fused: new genes F1-F7 ----------
    def test_F1_behavioural_novelty_beats_text_rewording(self):
        # Two elites A (0..7) and E2 (0..6,8) both get 8/10.
        # Two novelty candidates both get 7/10 with 0 Pareto wins over {A, E2}:
        # - B rewords A completely (content_dist=1.0) but gets 0..6 (min behav_dist=0.10).
        # - C shares A's text (low content_dist) but gets 0..4,7,8 (min behav_dist=0.30).
        # C must win the novelty slot over B on behavioural diversity.
        a_art = self.file("f1_a.md", "alpha beta gamma delta epsilon zeta eta theta iota kappa\n")
        e2_art = self.file("f1_e2.md", "alpha beta gamma delta epsilon zeta eta theta iota sigma\n")
        b_art = self.file("f1_b.md", "completely different wording with zero shared trigrams anywhere at all\n")
        c_art = self.file("f1_c.md", "alpha beta gamma delta epsilon zeta eta theta iota lambda\n")
        for vid, art, g in (("A", a_art, "ga"), ("E2", e2_art, "ge"), ("B", b_art, "gb"), ("C", c_art, "gc")):
            self.evo("add", "--dir", self.run, "--id", vid, "--gen", "0", "--op", "author", "--cost", "10",
                     "--genome", self.genome(vid + ".g", [(g, "ON")]), "--artifact", art)
        self.score("A", "select", 0, lambda j: 1.0 if j in {0, 1, 2, 3, 4, 5, 6, 7} else 0.0)
        self.score("E2", "select", 0, lambda j: 1.0 if j in {0, 1, 2, 3, 4, 5, 6, 8} else 0.0)
        self.score("B", "select", 0, lambda j: 1.0 if j in {0, 1, 2, 3, 4, 5, 6} else 0.0)
        self.score("C", "select", 0, lambda j: 1.0 if j in {0, 1, 2, 3, 4, 7, 8} else 0.0)
        self.select(0, "--k", "2", "--novelty", "1")
        G0 = self.state()["generations"]["0"]
        self.assertEqual(G0["survivors"], ["A", "E2", "C"])
        self.assertIn("behav_distance=0.30", G0["why"]["C"])

    def test_F2_crossover_pairs_complementary_non_seed_and_skips_behavioural_clones(self):
        # Case 1: stub seed ties A on quality and wins elite on cost; B is a non-seed Pareto specialist.
        # B must enter the novelty slot and breeding plan must cross A x B and mutate A (not seed!).
        self.make_run("runf2", init=("--cost-baseline", "100"))
        self.add_scored("seed", 0, lambda j: .4, lambda j: 1.0 if j < 7 else 0.0, [("s", "ON")], op="seed", cost=10)
        a_art = self.file("f2_a.md", "rule set one for meals and travel expenses with strict limits\n")
        b_art = self.file("f2_b.md", "pipeline stage parser normalizing currency codes and overrides\n")
        for vid, art, g, fn in (
            ("A", a_art, "ga", lambda j: 1.0 if j < 7 else 0.0),
            ("B", b_art, "gb", lambda j: 1.0 if j >= 4 else 0.0),  # wins j=7,8,9 over seed & A!
        ):
            self.evo("add", "--dir", self.run, "--id", vid, "--gen", "0", "--op", "author", "--cost", "100",
                     "--genome", self.genome(vid + ".g", [(g, "ON")]), "--artifact", art)
            self.score(vid, "train", 0, lambda j: 1.0)
            self.score(vid, "select", 0, fn)
        out = self.select(0, "--k", "2", "--novelty", "1").stdout
        self.assertEqual(self.state()["generations"]["0"]["survivors"], ["seed", "A", "B"])
        self.assertIn("crossover A x B", out)
        self.assertIn("mutation (reflective, EVO feedback) of A", out)
        self.assertNotIn("mutation (reflective, EVO feedback) of seed", out)

        # Case 2: two textually different variants with identical behaviour (0 wins, behav_dist=0.0) -> skip crossover!
        self.make_run("runf2b")
        c_art = self.file("f2_c.md", "formal decision table with category caps and explicit overrides\n")
        d_art = self.file("f2_d.md", "minimalist prose guide covering expenses without shared trigrams\n")
        for vid, art, g in (("C", c_art, "gc"), ("D", d_art, "gd")):
            self.evo("add", "--dir", self.run, "--id", vid, "--gen", "0", "--op", "author", "--cost", "10",
                     "--genome", self.genome(vid + ".g", [(g, "ON")]), "--artifact", art)
            self.score(vid, "train", 0, lambda j: 1.0)
            self.score(vid, "select", 0, lambda j: 1.0 if j < 8 else 0.0)
        out2 = self.select(0, "--k", "2", "--novelty", "0").stdout
        self.assertIn("skip crossover C x D (behaviour distance 0.00 < 0.05", out2)

    def test_F3_train_outputs_feedback_and_firewall(self):
        # 24 train cases across 2 kinds so large-train near-solved (>= 0.90) unlocks hidden_by_kind_coarse too
        self.make_run("runf3", n=80, kinds="ab", train=24, confirm=20, slices=3, per=12)
        self.add("A", 0, [("a", "ON")])
        self.add("B", 0, [("b", "ON")])
        tids = self.ids("train")
        a_out = self.res("a_tr_out.json", {cid: {"category": "other", "decision": "REJECT"} for cid in tids})
        b_out = self.res("b_tr_out.json", {cid: "wrong answer text" for cid in tids})
        # Firewall: --outputs MUST be refused on select and confirm
        self.assertEqual(self.evo("score", "--dir", self.run, "--id", "A", "--set", "select", "--gen", "0",
                                  "--results", self.res("a_s.json", {i: 1.0 for i in self.ids("select", 0)}),
                                  "--outputs", a_out, ok=False).returncode, 2)
        # Train scoring with --outputs succeeds and stores failure_outputs only for failed cases
        self.evo("score", "--dir", self.run, "--id", "A", "--set", "train", "--gen", "0",
                 "--results", self.res("a_t.json", {cid: (0.0 if j == 0 else 1.0) for j, cid in enumerate(tids)}),
                 "--outputs", a_out)
        self.evo("score", "--dir", self.run, "--id", "B", "--set", "train", "--gen", "0",
                 "--results", self.res("b_t.json", {cid: (0.0 if j == 1 else 1.0) for j, cid in enumerate(tids)}),
                 "--outputs", b_out)
        self.score("A", "select", 0, lambda j: 1.0 if j < 9 else 0.0)
        self.score("B", "select", 0, lambda j: 1.0 if j >= 3 else 0.0)
        fb = json.loads(self.evo("feedback", "--dir", self.run, "--id", "A", "--gen", "0", lease=False).stdout)
        self.assertEqual(fb["train_failures"], [tids[0]])
        self.assertIn(tids[0], fb["train_failure_outputs"])
        self.assertNotIn(tids[1], fb["train_failure_outputs"])
        self.assertIn("train_by_kind", fb)
        self.assertIn("hidden_by_kind_coarse", fb)  # 23/24 = 0.958 >= 0.90 on n=24 >= 20
        pair = json.loads(self.evo("feedback", "--dir", self.run, "--id", "A", "--vs", "B", "--gen", "0", lease=False).stdout)
        self.assertEqual(pair["pair_diff"]["train_a_only_wins"], [tids[1]])
        self.assertEqual(pair["pair_diff"]["train_b_only_wins"], [tids[0]])
        self.assertIn("hidden_behav_distance_coarse", pair["pair_diff"])
        text = json.dumps(pair)
        for cid in self.ids("select", 0):
            self.assertNotIn(cid, text)

    def test_F4_slice_aware_epsilon_blocks_single_case_noise(self):
        # On a 32-case slice, 1 case = 0.03125 > default epsilon 0.02.
        # A 1-case gain at equal cost must NOT count as improved_over_elders=True; a 2-case gain must.
        self.make_run("runf4", n=140, kinds="ab", train=12, confirm=32, slices=3, per=32)
        self.add_scored("A", 0, lambda j: 1.0, lambda j: 1.0 if j < 20 else 0.0, [("a", "ON")], cost=100)
        self.select(0)
        # Gen 1: child C1 wins by exactly 1 case (21/32 vs 20/32) -> diff 0.03125 == eff_eps 0.03125 -> NOT improved
        self.add_scored("C1", 1, lambda j: 1.0, lambda j: 1.0 if j < 21 else 0.0, [("a", "ON", "A"), ("x", "NEW", "mutation")],
                        op="mutation", parents="A", cost=100)
        self.score("A", "select", 1, lambda j: 1.0 if j < 20 else 0.0)
        self.select(1)
        self.assertFalse(self.state()["generations"]["1"]["improved"])
        self.assertAlmostEqual(self.state()["generations"]["1"]["effective_epsilon"], 1.0 / 32.0)
        # Gen 2: child C2 wins by 2 cases (23/32 vs 21/32) -> diff 0.0625 > 0.03125 -> improved
        self.add_scored("C2", 2, lambda j: 1.0, lambda j: 1.0 if j < 23 else 0.0, [("a", "ON", "C1"), ("y", "NEW", "mutation")],
                        op="mutation", parents="C1", cost=100)
        self.score("C1", "select", 2, lambda j: 1.0 if j < 21 else 0.0)
        self.score("A", "select", 2, lambda j: 1.0 if j < 20 else 0.0)
        self.select(2)
        self.assertTrue(self.state()["generations"]["2"]["improved"])

    def test_F5_split_exclude_and_auto_id(self):
        r = os.path.join(self.d, "runf5")
        out = self.evo("init", "--dir", r, "--name", "t5", "--kind", "prompt", lease=False).stdout
        lease = re.search(r"^LEASE=(\S+)", out, re.M).group(1)
        sealed = re.search(r"^SEALED=(\S+)", out, re.M).group(1)
        pool = os.path.join(sealed, "raw_cases.jsonl")
        samples = os.path.join(r, "samples.jsonl")
        rows = [{"input": "sample %d" % i, "kind": "ab"[i % 2], "expected": i} for i in range(60)]
        with open(pool, "w") as f:
            f.write("".join(json.dumps(x) + "\n" for x in rows))
        with open(samples, "w") as f:
            f.write("".join(json.dumps(x) + "\n" for x in rows[:5]))
        p = self.evo("split", "--dir", r, "--lease", lease, "--cases", pool, "--exclude", samples, "--auto-id",
                     "--train", "10", "--confirm", "15", "--slices", "3", "--per-slice", "10", "--stratify", "kind", lease=False)
        self.assertIn("excluded 5 public example(s)", p.stdout)
        self.assertIn("train=10 confirm=15 slices=3x10 unused=0", p.stdout)
        all_inputs = set()
        for fn in (os.path.join(r, "sets", "train.jsonl"), os.path.join(sealed, "confirm.jsonl"),
                   os.path.join(sealed, "heldout-g0.jsonl")):
            with open(fn) as f:
                for line in f:
                    rec = json.loads(line)
                    self.assertTrue(rec["id"].startswith("c"))
                    all_inputs.add(rec["input"])
        for i in range(5):
            self.assertNotIn("sample %d" % i, all_inputs)

    def test_F6_init_creates_dirs_and_control_zero_calls(self):
        self.assertTrue(os.path.isdir(os.path.join(self.run, "variants")))
        self.assertTrue(os.path.isdir(os.path.join(self.run, "results")))
        self.add("ctrl", 0, op="control", genes=None)
        self.assertEqual(self.state()["calls"], 0)

    def test_F7_run_prompt_cmd_hardening_and_mkdir(self):
        # Verify nested --out dir is created automatically and --cmd runs cleanly
        art = self.file("p.md", "system prompt\n")
        nested_out = os.path.join(self.d, "deep", "nested", "out.json")
        cmd = sys.executable + ' -c "import sys; print(sys.argv[1])" {input}'
        self.evo("run-prompt", "--artifact", art, "--cases", self.path("train"), "--out", nested_out,
                 "--cmd", cmd, "--workers", "2", lease=False)
        self.assertTrue(os.path.exists(nested_out))

    def test_F8_run_prompt_env_override_and_missing_binary(self):
        art = self.file("p.md", "system prompt\n")
        cases = self.file("c.jsonl", json.dumps({"id": "c1", "input": "hello"}) + "\n")
        out = os.path.join(self.d, "env_out.json")
        env_cmd = sys.executable + ' -c "import sys; print(\'from-env:\' + sys.argv[1])" {input}'
        env = dict(self.env, EVO_PROMPT_CMD=env_cmd)
        self.evo("run-prompt", "--artifact", art, "--cases", cases, "--out", out, env=env, lease=False)
        with open(out) as f:
            self.assertEqual(json.load(f)["c1"], "from-env:hello")
        # --cmd takes precedence over EVO_PROMPT_CMD
        out2 = os.path.join(self.d, "cli_out.json")
        cli_cmd = sys.executable + ' -c "import sys; print(\'from-cli:\' + sys.argv[1])" {input}'
        self.evo("run-prompt", "--artifact", art, "--cases", cases, "--out", out2,
                 "--cmd", cli_cmd, env=env, lease=False)
        with open(out2) as f:
            self.assertEqual(json.load(f)["c1"], "from-cli:hello")
        # Missing binary fails clearly with --cmd and EVO_PROMPT_CMD hints
        p = self.evo("run-prompt", "--artifact", art, "--cases", cases, "--out", out,
                     "--cmd", "definitely-not-a-real-binary-xyz {input}", ok=False, lease=False)
        self.assertIn("--cmd", p.stderr)
        self.assertIn("EVO_PROMPT_CMD", p.stderr)
        # Default claude missing on empty PATH also fails clearly
        empty_path_env = dict(self.env, PATH="")
        empty_path_env.pop("EVO_PROMPT_CMD", None)
        p2 = self.evo("run-prompt", "--artifact", art, "--cases", cases, "--out", out,
                      env=empty_path_env, ok=False, lease=False)
        self.assertIn("claude", p2.stderr)
        self.assertIn("--cmd", p2.stderr)
        self.assertIn("EVO_PROMPT_CMD", p2.stderr)

if __name__ == "__main__":
    unittest.main(verbosity=2)
