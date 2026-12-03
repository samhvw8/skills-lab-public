#!/usr/bin/env python3
"""evo.py - ledger, splitter, runners and selection math for the evolve skill.

Stdlib only (Python 3.8+). The orchestrator runs it; agents never do.

State lives in RUN/evo.json. Sealed sets (held-out slices, the confirm set,
judge keys) live in SEALED, a folder OUTSIDE the run folder by default, so an
author or breeder that reads RUN cannot see them.

Safety walls, in code:
  * Every command that changes the ledger needs the orchestrator lease:
    --lease PATH or EVO_LEASE=PATH. init writes the lease outside RUN and
    stores only its hash. A subagent without the lease gets exit 3.
  * Every command checks the SHA-256 locks first. A changed or missing
    locked file stops it with exit 2.
  * The confirm set can be scored and compared only after the run stopped,
    and only once. After a stop, nothing else can be added or scored.
  * The seed is the control: it is re-scored on every held-out slice, and
    the selection gate compares each variant with it on the same slice.

Run "evo.py <command> --help" for flags.
"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import math
import os
import random
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

STATE = "evo.json"
STATES = ("ON", "OFF", "CHANGED", "NEW")
PRESENT = {"ON", "CHANGED", "NEW"}
BRED_OPS = ("crossover", "mutation", "ablate")
OPS = ("seed", "author", "control") + BRED_OPS
# environment a runner child must never inherit: the lease, harness identities
SCRUB_ENV = re.compile(r"^(EVO_|TERMCTL_|HC_|HARNESS_OPS|ITERM_SESSION_ID$|TERM_SESSION_ID$|TMUX)")
EXIT_LOCK, EXIT_LEASE = 2, 3


# ---------- helpers ----------

def die(msg, code=2):
    print("ERROR: " + msg, file=sys.stderr)
    sys.exit(code)

def warn(msg):
    print("WARN: " + msg, file=sys.stderr)

def evo_home():
    return os.path.abspath(os.path.expanduser(os.environ.get("EVO_HOME", "~/.cache/evolve")))

def inside(path, folder):
    p, f = os.path.realpath(path), os.path.realpath(folder)
    return p == f or p.startswith(f + os.sep)

def load(run):
    p = os.path.join(run, STATE)
    if not os.path.exists(p):
        die("no %s in %s; run init first" % (STATE, run))
    with open(p) as f:
        return json.load(f)

def save(run, st):
    p = os.path.join(run, STATE)
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, indent=1, sort_keys=True)
    os.replace(tmp, p)

def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

def read_jsonl(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError as e:
                die("%s line %d: %s" % (path, n, e))
    return out

def write_jsonl(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        die("cannot read JSON %s: %s" % (path, e))

def mean(xs):
    return sum(xs) / len(xs) if xs else 0.0

def f3(x):
    return "-" if x is None else ("%.3f" % x)

def median(xs):
    s = sorted(xs)
    n = len(s)
    if not n:
        return 0.0
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0

def stdev(xs):
    if len(xs) < 2:
        return 0.0
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))

Z95 = 1.959964
POWER_Z = Z95 + 0.841621        # alpha 0.05 two-sided, power 0.80
ASSUMED_SD = 0.5                # per-case paired difference SD assumed before any data exists
DEFAULT_CONFIRM = 60            # mde(60) = 0.18
KIND_FLOOR = 2                  # feedback: smallest pooled case count per kind

def wilson_hi(p, n, z=Z95):
    """Upper bound of the Wilson score interval: a binomial CI that stays honest on 10-20 cases."""
    if n <= 0:
        return 1.0
    p = min(1.0, max(0.0, p))
    d = 1 + z * z / n
    return min(1.0, (p + z * z / (2.0 * n) + z * math.sqrt(p * (1 - p) / n + z * z / (4.0 * n * n))) / d)

def mde(n, sd=ASSUMED_SD):
    """Minimum detectable effect of a paired mean difference on n cases (alpha 0.05, power 0.8)."""
    return POWER_Z * sd / math.sqrt(n) if n > 0 else float("inf")

def n_for_mde(target, sd=ASSUMED_SD):
    return int(math.ceil((POWER_Z * sd / target) ** 2))


# ---------- locks (relative keys: run:<rel>, sealed:<rel>, abs:<path>) ----------

def lock_key(run, st, path):
    p = os.path.realpath(path)
    for root, base in (("sealed", st["sealed_dir"]), ("run", run)):
        b = os.path.realpath(base)
        if p.startswith(b + os.sep):
            return root + ":" + os.path.relpath(p, b)
    return "abs:" + p

def resolve(run, st, key):
    root, _, rel = key.partition(":")
    if root == "run":
        return os.path.join(run, rel)
    if root == "sealed":
        return os.path.join(st["sealed_dir"], rel)
    if root == "abs":
        return rel
    die("bad lock key %s" % key)

def broken_locks(run, st):
    bad = []
    for key, h in sorted(st["lock"].items()):
        p = resolve(run, st, key)
        if not os.path.exists(p):
            bad.append("%s missing" % key)
        elif sha(p) != h:
            bad.append("%s changed" % key)
    return bad

def add_lock(run, st, path):
    k = lock_key(run, st, path)
    st["lock"][k] = sha(path)
    return k


# ---------- lease ----------

def check_lease(st, a):
    path = getattr(a, "lease", None) or os.environ.get("EVO_LEASE")
    if not path:
        die("this command changes the ledger and needs the orchestrator lease (--lease PATH or "
            "EVO_LEASE). Only the orchestrator holds it; a subagent must not run ledger commands.", EXIT_LEASE)
    try:
        with open(os.path.expanduser(path)) as f:
            tok = f.read().strip()
    except OSError as e:
        die("cannot read the lease %s: %s" % (path, e), EXIT_LEASE)
    if hashlib.sha256(tok.encode()).hexdigest() != st["lease_sha"]:
        die("the lease does not match this run", EXIT_LEASE)

def open_run(a, mutate=False):
    """Load the run, check the lease (mutating commands) and every lock."""
    run = os.path.abspath(a.dir)
    st = load(run)
    if mutate:
        check_lease(st, a)
    bad = broken_locks(run, st)
    if bad:
        die("LOCK BROKEN: " + "; ".join(bad) + ". Stop the run and find who changed it.", EXIT_LOCK)
    return run, st

def not_stopped(st, what):
    if st.get("stopped"):
        die("the run stopped (%s); %s is closed. Only confirm-set scoring and confirm remain." % (st.get("stop_reason"), what))


# ---------- genome ----------

def parse_genome(path):
    """Strict GENOME.md table: | gene | state | from | why |, state in ON/OFF/CHANGED/NEW."""
    if not os.path.exists(path):
        die("GENOME %s not found" % path)
    genes, header, bad = {}, None, []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            s = line.strip()
            if not s.startswith("|"):
                continue
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(re.fullmatch(r":?-+:?", c) for c in cells if c):
                continue
            if header is None:
                header = [c.lower() for c in cells]
                if header[:4] != ["gene", "state", "from", "why"]:
                    die("GENOME %s: header must be | gene | state | from | why |, got %s" % (path, cells))
                continue
            if len(cells) < 4 or not cells[0]:
                bad.append("line %d: needs 4 cells" % n)
                continue
            state = cells[1].upper()
            if state not in STATES:
                bad.append("line %d: gene %s has state %r; use one of %s" % (n, cells[0], cells[1], "/".join(STATES)))
                continue
            name = cells[0].lower()
            if name in genes:
                bad.append("line %d: gene %s listed twice" % (n, name))
                continue
            genes[name] = {"state": state, "from": cells[2] or "-", "why": cells[3]}
    if bad:
        die("GENOME %s: " % path + "; ".join(bad))
    if not genes:
        die("GENOME %s has no gene rows" % path)
    return genes

def present(g):
    return {k for k, v in g.items() if v["state"] in PRESENT}

def jaccard_distance(a, b):
    if not a and not b:
        return 0.0
    return 1.0 - len(a & b) / float(len(a | b))

def artifact_files(path):
    """The files of an artifact (a file, or every file of a folder except GENOME.md)."""
    if not os.path.isdir(path):
        return [path]
    out = []
    for root, dirs, files in os.walk(path):
        dirs.sort()
        out += [os.path.join(root, f) for f in sorted(files) if f != "GENOME.md"]
    return out

def content_hash(path):
    if not os.path.isdir(path):
        return sha(path)
    h = hashlib.sha256()
    for p in artifact_files(path):
        h.update(os.path.relpath(p, path).encode() + b"\0")
        with open(p, "rb") as f:
            h.update(f.read())
    return h.hexdigest()

_SHINGLES = {}

def shingles(path, k=3):
    if path not in _SHINGLES:
        words = []
        for p in artifact_files(path):
            with open(p, encoding="utf-8", errors="replace") as f:
                words += re.findall(r"\w+", f.read().lower())
        _SHINGLES[path] = {" ".join(words[i:i + k]) for i in range(max(1, len(words) - k + 1))} if words else set()
    return _SHINGLES[path]

def art_path(run, v):
    a = v.get("artifact")
    if not a:
        return None
    p = a if os.path.isabs(a) else os.path.join(run, a)
    return p if os.path.exists(p) else None

def distance(run, V, x, y):
    """Content distance when both artifacts are on disk: 1 - containment of word 3-grams, so a child
    whose text holds all of a parent's text is at 0. Else the Jaccard distance of present gene names."""
    px, py = art_path(run, V[x]), art_path(run, V[y])
    if px and py:
        a, b = shingles(px), shingles(py)
        if a and b:
            return 1.0 - len(a & b) / float(min(len(a), len(b))), "content"
    return jaccard_distance(present(V[x]["genome"]), present(V[y]["genome"])), "genome"

def behaviour_distance(ra, rb):
    """Mean absolute per-case score disagreement on shared cases of the active slice (0..1)."""
    ca, cb = ra.get("cases") or {}, rb.get("cases") or {}
    common = sorted(set(ca) & set(cb))
    if not common:
        return 0.0
    return mean([abs(ca[i] - cb[i]) for i in common])

def infer_provenance(genome, parents, V):
    """Which parent gave each gene (from Neon), checked against the declared 'from'."""
    pg = {p: V[p].get("genome") or {} for p in parents}
    out = {}
    for g, info in genome.items():
        state, dec = info["state"], info["from"]
        have = [p for p in parents if pg[p].get(g, {}).get("state") in PRESENT]
        note = None
        if not parents:
            src = "-"
        elif state == "NEW" or all(g not in pg[p] for p in parents):
            src = "NEW"
            if have:
                note = "declared NEW but %s already carries it" % ",".join(have)
        elif dec in parents:
            src = dec
            if g not in pg[dec]:
                note = "from=%s but %s has no gene %s" % (dec, dec, g)
        elif len(have) == 1:
            src = have[0]
        elif have:
            src = "+".join(have)
        else:
            src = "MUTATED(%s)" % ",".join(parents)
        out[g] = {"state": state, "source": src, "declared": dec}
        if note:
            out[g]["note"] = note
    return out


# ---------- scores and fitness ----------

def slice_name(st, gen):
    return "heldout-g%d" % (gen % st["split"]["slices"])

def set_path(run, st, set_, gen):
    if set_ == "train":
        return os.path.join(run, "sets", "train.jsonl")
    if set_ == "confirm":
        return os.path.join(st["sealed_dir"], "confirm.jsonl")
    return os.path.join(st["sealed_dir"], slice_name(st, gen) + ".jsonl")

def get_score(st, vid, set_, gen):
    """select: the record for exactly this generation. train: the newest record at or before gen.
    confirm: the one confirm record."""
    recs = [s for s in st["scores"] if s["id"] == vid and s["set"] == set_]
    if set_ == "select":
        recs = [s for s in recs if s["gen"] == gen]
    elif set_ == "train":
        recs = [s for s in recs if s["gen"] <= gen]
    return max(recs, key=lambda s: (s["gen"], s.get("seq", 0))) if recs else None

def cost_penalty(st, v):
    """lambda * min(cap, log2(1 + cost/baseline)); the baseline is fixed for the run."""
    P = st["params"]
    c = v.get("cost")
    if c is None or not P["lambda_cost"]:
        return 0.0
    b = P.get("cost_baseline")
    if not b:
        die("a variant has a cost but the run has no cost baseline: pass init --cost-baseline, or add the seed with --cost")
    return P["lambda_cost"] * min(P["cost_cap"], math.log2(1 + max(0.0, c) / b))

def hidden_rate(rec):
    h = rec.get("hidden")
    return (h[0] / float(h[1])) if h else None

def fitness_table(st, gen):
    P = st["params"]
    V = st["variants"]
    have = [vid for vid in V if get_score(st, vid, "select", gen)]
    if P["lambda_cost"]:
        with_cost = [vid for vid in have if V[vid].get("cost") is not None]
        if with_cost and len(with_cost) != len(have):
            die("some variants in gen %d have a cost and some do not (%s); a missing cost is a free pass. "
                "Give every variant a cost, or none." % (gen, ",".join(sorted(set(have) - set(with_cost)))))
    # Authors see the train labels, so train minus held-out is no overfit signal (a variant that
    # solves train always shows a gap). The gate compares the held-out mean with the control on the
    # same slice: the seed, else the slice median. Wilson 95% CI, because slices hold 10-20 cases.
    seeds = [vid for vid in have if V[vid]["op"] == "seed"]
    seed_sel = get_score(st, seeds[0], "select", gen)["mean"] if seeds else None
    if seeds:
        ref, ref_src = seed_sel, "seed"
    else:
        ref, ref_src = median([get_score(st, vid, "select", gen)["mean"] for vid in have]), "median"
    rows = []
    for vid in have:
        v = V[vid]
        sel = get_score(st, vid, "select", gen)
        tr = get_score(st, vid, "train", gen)
        fit = sel["mean"] - cost_penalty(st, v)
        gap = (tr["mean"] - sel["mean"]) if tr else None
        flags = [f for f in v["flags"] if f.startswith("LEAK")]
        hi = wilson_hi(sel["mean"], len(sel["cases"]))
        if hi < ref - 1e-9:
            flags.append("BELOW_CONTROL:mean=%.2f,ci_hi=%.2f<%s=%.2f" % (sel["mean"], hi, ref_src, ref))
        hr = hidden_rate(sel)
        if hr is not None and hr < P["min_hidden"]:
            flags.append("HIDDEN_FAIL:%.2f" % hr)
        rows.append({"id": vid, "select": sel["mean"], "train": tr["mean"] if tr else None, "gap": gap,
                     "cost": v.get("cost"), "fitness": fit, "hidden": hr, "flags": flags, "cases": sel["cases"],
                     "vs_seed": (sel["mean"] - seed_sel) if seed_sel is not None else None})
    # equal fitness (for example, both costs past the damping cap): the cheaper variant ranks first
    rows.sort(key=lambda r: (-round(r["fitness"], 9), r["cost"] if r["cost"] is not None else 0.0, r["id"]))
    return rows

def selected_gens(st):
    return sorted(int(g) for g, v in st["generations"].items() if "survivors" in v)

def run_champion(st):
    """The champion of the last generation that had one. A generation where every variant was
    rejected keeps the earlier champion, so a run that stops there can still be confirmed."""
    for g in reversed(selected_gens(st)):
        c = st["generations"][str(g)].get("champion")
        if c:
            return c, g
    return None, None

def unregistered_dirs(run, st):
    """Folders in RUN/variants/ that no ledger variant points to: a bred child not yet added."""
    root = os.path.join(run, "variants")
    if not os.path.isdir(root):
        return []
    V = st["variants"]
    used = [os.path.realpath(p) for p in (art_path(run, v) for v in V.values()) if p]
    out = []
    for d in sorted(os.listdir(root)):
        p = os.path.realpath(os.path.join(root, d))
        if not os.path.isdir(p) or d in V or d in st.get("ignored_dirs", []):
            continue
        if any(u == p or u.startswith(p + os.sep) for u in used):
            continue
        out.append(d)
    return out

def stop_reasons(st):
    P = st["params"]
    gens = selected_gens(st)
    last = gens[-1] if gens else None
    streak = 0
    for g in reversed(gens):
        imp = st["generations"][str(g)].get("improved")
        if imp is False:
            streak += 1
        elif imp is True:
            break
    reasons = []
    if last is not None and last >= P["max_gens"]:
        reasons.append("max_gens %d reached" % P["max_gens"])
    if streak >= P["plateau"]:
        reasons.append("plateau: %d generations without a child beating its elders by %.3f" % (streak, P["epsilon"]))
    if st["calls"] >= P["budget_calls"]:
        reasons.append("budget: %d of %d calls used" % (st["calls"], P["budget_calls"]))
    return reasons, streak


# ---------- commands: run setup ----------

def cmd_init(a):
    run = os.path.abspath(a.dir)
    if os.path.exists(os.path.join(run, STATE)):
        if not a.force:
            die("run already exists; pass --force (it needs the old lease)")
        check_lease(load(run), a)
    rid = "%s-%s" % (re.sub(r"[^A-Za-z0-9_.-]", "-", a.name)[:40], secrets.token_hex(4))
    if a.sealed_dir:
        sealed = os.path.abspath(os.path.expanduser(a.sealed_dir))
    elif a.sealed_in_run:
        sealed = os.path.join(run, "sealed")
    else:
        sealed = os.path.join(evo_home(), "sealed", rid)
    if inside(sealed, run) and not a.sealed_in_run:
        die("sealed dir %s is inside RUN, where authors read. Pick a folder outside RUN, "
            "or pass --sealed-in-run to accept the risk." % sealed)
    lease_dir = os.path.abspath(os.path.expanduser(a.lease_dir)) if a.lease_dir else os.path.join(evo_home(), "leases")
    if inside(lease_dir, run) or inside(lease_dir, sealed):
        die("the lease must live outside RUN and SEALED")
    if a.cost_baseline is not None and a.cost_baseline <= 0:
        die("--cost-baseline must be > 0")
    if not 0 < a.min_hidden <= 1:
        die("--min-hidden must be in (0, 1]")
    for d in (run, os.path.join(run, "variants"), os.path.join(run, "results"), sealed, lease_dir):
        os.makedirs(d, exist_ok=True)
    os.chmod(sealed, 0o700)
    os.chmod(lease_dir, 0o700)
    tok = secrets.token_hex(32)
    lease = os.path.join(lease_dir, "%s-%s.lease" % (rid, secrets.token_hex(8)))
    fd = os.open(lease, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(tok + "\n")
    checks = [c.strip() for c in (a.hidden_checks or "").split(",") if c.strip()]
    st = {
        "name": a.name, "kind": a.kind, "run_id": rid, "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "sealed_dir": sealed, "lease_sha": hashlib.sha256(tok.encode()).hexdigest(),
        "params": {"lambda_cost": a.lambda_cost, "cost_baseline": a.cost_baseline, "cost_cap": a.cost_cap,
                   "max_drop": a.max_drop, "cost_baseline_from": "init" if a.cost_baseline else None,
                   "plateau": a.plateau, "epsilon": a.epsilon, "max_gens": a.max_gens,
                   "budget_calls": a.budget_calls, "k": a.k, "novelty": a.novelty, "viability": a.viability,
                   "min_hidden": a.min_hidden, "hidden_checks": checks},
        "lock": {}, "variants": {}, "scores": [], "generations": {}, "calls": 0, "events": [],
        "stopped": False, "stop_reason": None, "confirm": None, "judge": {}, "seq": 0,
    }
    save(run, st)
    print("init %s kind=%s budget=%d calls hidden_checks=%s" % (a.name, a.kind, a.budget_calls, ",".join(checks) or "none"))
    print("SEALED=%s  (test builder writes cases here; authors never get this path)" % sealed)
    print("LEASE=%s  (orchestrator only: pass --lease or EVO_LEASE; never put it in a brief)" % lease)

def _alloc(buckets, quota, names):
    """Proportional allocation per stratum (largest remainder): every set gets every kind."""
    total = sum(len(b) for b in buckets.values())
    alloc = {k: {s: int(len(b) * quota[s] / float(total)) for s in names} for k, b in buckets.items()}
    left_set = {s: quota[s] - sum(alloc[k][s] for k in buckets) for s in names}
    left_str = {k: len(b) - sum(alloc[k].values()) for k, b in buckets.items()}
    fracs = sorted(((len(b) * quota[s] / float(total)) % 1, k, s) for k, b in buckets.items() for s in names)
    for _, k, s in reversed(fracs):
        if left_set[s] > 0 and left_str[k] > 0:
            alloc[k][s] += 1; left_set[s] -= 1; left_str[k] -= 1
    for s in names:
        for k in sorted(buckets):
            while left_set[s] > 0 and left_str[k] > 0:
                alloc[k][s] += 1; left_set[s] -= 1; left_str[k] -= 1
    return alloc

def cmd_split(a):
    run, st = open_run(a, mutate=True)
    if st.get("split"):
        die("this run is already split; start a new run for a new case pool")
    src = os.path.abspath(a.cases)
    if inside(src, run) and not inside(src, st["sealed_dir"]):
        die("the case file %s is inside RUN, where authors read. Write it to SEALED (%s) instead."
            % (src, st["sealed_dir"]))
    rows = read_jsonl(src)
    if any("input" not in r for r in rows):
        die("every case needs an 'input'")
    excluded = 0
    if getattr(a, "exclude", None):
        ex_inputs = {json.dumps(r["input"], sort_keys=True, ensure_ascii=False)
                     for r in read_jsonl(os.path.abspath(a.exclude)) if "input" in r}
        before = len(rows)
        rows = [r for r in rows if json.dumps(r["input"], sort_keys=True, ensure_ascii=False) not in ex_inputs]
        excluded = before - len(rows)
    if getattr(a, "auto_id", False):
        width = max(3, len(str(len(rows))))
        for idx, r in enumerate(rows, 1):
            if r.get("id") is None:
                r["id"] = "c%0*d" % (width, idx)
    ids = [r.get("id") for r in rows]
    if None in ids or len(set(map(str, ids))) != len(ids):
        die("every case needs a unique 'id' (or pass --auto-id)")
    avail = len(rows) - a.train - a.slices * a.per_slice
    target = max(DEFAULT_CONFIRM, n_for_mde(a.mde)) if a.mde else DEFAULT_CONFIRM
    if a.confirm is None:
        a.confirm = min(target, avail)
        if a.confirm < 1:
            die("no case left for the confirm set: %d cases, train + slices take %d" % (len(rows), len(rows) - avail))
        if a.confirm < target:
            warn("the pool leaves %d confirm cases, below the target of %d; ask the test builder for more cases" % (a.confirm, target))
    elif a.confirm < target:
        warn("--confirm %d is below the target of %d cases (%s)" % (a.confirm, target, "--mde %.2f" % a.mde if a.mde else "default"))
    names = ["train", "confirm"] + ["heldout-g%d" % i for i in range(a.slices)]
    quota = dict({"train": a.train, "confirm": a.confirm}, **{"heldout-g%d" % i: a.per_slice for i in range(a.slices)})
    need = sum(quota.values())
    if need > len(rows):
        die("asked for %d cases, file has %d" % (need, len(rows)))
    rng = random.Random(a.seed)
    rows = sorted(rows, key=lambda r: str(r["id"]))
    rng.shuffle(rows)
    if a.stratify:
        buckets = {}
        for r in rows:
            buckets.setdefault(str(r.get(a.stratify, "")), []).append(r)
        # the unused remainder is a pseudo-set, so allocation stays proportional
        quota2 = dict(quota, unused=len(rows) - need)
        alloc = _alloc(buckets, quota2, names + ["unused"])
        sets = {s: [] for s in names}
        for k in sorted(buckets):
            b, i = buckets[k], 0
            for s in names + ["unused"]:
                if s != "unused":
                    sets[s].extend(b[i:i + alloc[k][s]])
                i += alloc[k][s]
        for s in names:
            rng.shuffle(sets[s])
    else:
        sets, i = {}, 0
        for s in names:
            sets[s] = rows[i:i + quota[s]]; i += quota[s]
    paths = {}
    for s in names:
        paths[s] = os.path.join(run, "sets", "train.jsonl") if s == "train" else os.path.join(st["sealed_dir"], s + ".jsonl")
        write_jsonl(paths[s], sets[s])
        add_lock(run, st, paths[s])
    add_lock(run, st, src)
    st["split"] = {"seed": a.seed, "slices": a.slices, "stratify": a.stratify, "excluded": excluded,
                   "sizes": {s: len(sets[s]) for s in names}, "unused": len(rows) - need, "source": lock_key(run, st, src)}
    st["events"].append("split seed=%d excluded=%d %s" % (a.seed, excluded, st["split"]["sizes"]))
    save(run, st)
    if excluded:
        print("excluded %d public example(s) from the case pool before splitting" % excluded)
    if a.per_slice < 10:
        warn("%d cases per held-out slice: one case moves the mean by %.2f" % (a.per_slice, 1.0 / a.per_slice))
    m = mde(a.confirm)
    if m > 0.2:
        warn("a confirm set of %d cases detects only effects of %.2f or more" % (a.confirm, m))
    if a.slices < st["params"]["max_gens"] + 1:
        warn("%d slices for %d generations: slices will be reused" % (a.slices, st["params"]["max_gens"] + 1))
    print("train=%d confirm=%d slices=%dx%d unused=%d (disjoint, stratified=%s, sha256 locked)" % (
        len(sets["train"]), len(sets["confirm"]), a.slices, a.per_slice, len(rows) - need, a.stratify or "no"))
    print("confirm power: minimum detectable effect %.3f on %d cases (paired, alpha 0.05 two-sided, power 0.8, "
          "per-case difference SD %.1f assumed)" % (m, a.confirm, ASSUMED_SD))

def cmd_lock(a):
    run, st = open_run(a, mutate=True)
    for f in a.files:
        if not os.path.exists(f):
            die("cannot lock missing file %s" % f)
        k = add_lock(run, st, f)
        print("locked %s" % k)
        if k.startswith("abs:"):
            warn("%s is outside RUN and SEALED; its lock breaks if it moves" % f)
    save(run, st)

def cmd_verify(a):
    run = os.path.abspath(a.dir)
    st = load(run)
    bad = broken_locks(run, st)
    if bad:
        print("LOCK BROKEN: " + "; ".join(bad))
        sys.exit(1)
    print("lock ok (%d files)" % len(st["lock"]))


# ---------- commands: variants and scores ----------

def cmd_add(a):
    run, st = open_run(a, mutate=True)
    not_stopped(st, "adding variants")
    V = st["variants"]
    if a.id in V and not a.force:
        die("variant %s exists" % a.id)
    gens = selected_gens(st)
    if gens and a.gen <= gens[-1]:
        die("generation %d is already selected; new variants belong to generation %d or later" % (a.gen, gens[-1] + 1))
    parents = [p for p in (a.parents or "").split(",") if p]
    for p in parents:
        if p not in V:
            die("unknown parent %s" % p)
    if a.op in ("seed", "author", "control") and parents and a.op != "control":
        die("op %s takes no parents" % a.op)
    if a.op == "seed" and any(v["op"] == "seed" for k, v in V.items() if k != a.id):
        die("the run already has a seed")
    if a.op == "seed" and not a.artifact:
        die("op seed needs --artifact: the seed is the control, and without its file the content distance, the "
            "clone check and gene provenance cannot use it. After gen 0 is selected it cannot be added again. "
            "No artifact yet? An author writes the simplest working one first.")
    if a.op == "crossover" and len(parents) < 2:
        die("crossover needs two or more parents")
    if a.op in ("mutation", "ablate") and len(parents) != 1:
        die("%s needs exactly one parent" % a.op)
    genome = parse_genome(a.genome) if a.genome else {}
    if not genome and a.op not in ("seed", "control"):
        die("op %s needs --genome (a GENOME.md table)" % a.op)
    if a.op in BRED_OPS:
        okfrom = set(parents) | {"mutation", "-"}
        badf = sorted(g for g, v in genome.items() if v["from"] not in okfrom)
        if badf:
            die("genes %s name a 'from' that is not a parent, 'mutation' or '-'" % badf)
    relabelled = []
    if a.op == "ablate":
        pg = V[parents[0]].get("genome") or {}
        # a kept gene is ON; a breeder that copied the parent's own NEW/CHANGED label kept it too
        for g, v in genome.items():
            if v["state"] in ("NEW", "CHANGED") and pg.get(g, {}).get("state") == v["state"]:
                v["state"] = "ON"
                relabelled.append(g)
        grown = sorted(g for g, v in genome.items() if v["state"] in ("NEW", "CHANGED"))
        extra = sorted(present(genome) - present(pg))
        cut = sorted(present(pg) - present(genome))
        if grown or extra:
            die("an ablation only switches genes OFF; it has NEW/CHANGED genes %s or genes the parent lacks %s" % (grown, extra))
        if not cut:
            die("an ablation must switch at least one of the parent's genes OFF")
    if a.artifact and not os.path.exists(a.artifact):
        die("artifact %s not found" % a.artifact)
    art_sha = content_hash(a.artifact) if a.artifact else None
    if art_sha and a.op in BRED_OPS:
        for vid, v in sorted(V.items()):
            p = art_path(run, v)
            if vid != a.id and (v.get("artifact_sha") or (content_hash(p) if p else None)) == art_sha:
                die("the artifact of %s is identical to the artifact of %s (same content hash): a clone takes a child "
                    "slot and adds nothing. Breed it again, or skip this child." % (a.id, vid))
    prov = infer_provenance(genome, parents, V)
    art = None
    if a.artifact:
        art = os.path.relpath(os.path.abspath(a.artifact), run) if inside(a.artifact, run) else os.path.abspath(a.artifact)
    V[a.id] = {"gen": a.gen, "parents": parents, "op": a.op, "author": a.author, "artifact": art,
               "genome": genome, "provenance": prov, "cost": a.cost, "flags": [], "artifact_sha": art_sha}
    if a.op == "seed" and a.cost is not None and not st["params"].get("cost_baseline"):
        if a.cost <= 0:
            die("the seed cost must be > 0 to serve as the cost baseline")
        st["params"]["cost_baseline"] = a.cost
        st["params"]["cost_baseline_from"] = "seed"
        print("cost baseline fixed at the seed's cost: %g" % a.cost)
    st["calls"] += a.calls if a.calls is not None else (0 if a.op in ("seed", "control") else 1)
    st["events"].append("add %s gen=%d op=%s parents=%s" % (a.id, a.gen, a.op, ",".join(parents) or "-"))
    save(run, st)
    if relabelled:
        print("ablation: kept genes %s carried the parent's own label; stored as ON" % relabelled)
    for g, p in sorted(prov.items()):
        if p.get("note"):
            warn("%s gene %s: %s" % (a.id, g, p["note"]))
    print("added %s gen=%d op=%s parents=%s genes_present=%d" % (a.id, a.gen, a.op, ",".join(parents) or "-", len(present(genome))))

def cmd_score(a):
    run, st = open_run(a, mutate=True)
    if not st.get("split"):
        die("split the cases first")
    V, P = st["variants"], st["params"]
    if a.id not in V:
        die("unknown variant %s" % a.id)
    if a.set == "confirm":
        if not st.get("stopped"):
            die("the confirm set is sealed until the run stops (status STOP, or the stop command)")
        if st.get("confirm"):
            die("confirm already ran once; the confirm set is spent")
        if get_score(st, a.id, "confirm", 0):
            die("%s already has a confirm score; the confirm set is scored once per variant" % a.id)
        gen = 0
    else:
        not_stopped(st, "scoring train or held-out sets")
        if a.gen is None:
            die("--gen is required for train and select")
        gen = a.gen
        gens = selected_gens(st)
        if a.set == "select" and gens and gen <= gens[-1]:
            die("generation %d is already selected; its scores are closed" % gen)
    res = read_json(a.results)
    if not isinstance(res, dict) or not res:
        die("results must be a non-empty JSON object {case_id: score 0..1}")
    for k, v in res.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1:
            die("score for %s is %r; need a number in 0..1" % (k, v))
    setfile = set_path(run, st, a.set, gen)
    want = [str(r["id"]) for r in read_jsonl(setfile)]
    res = {str(k): float(v) for k, v in res.items()}
    extra = sorted(set(res) - set(want))
    if extra:
        die("results hold ids not in the %s set: %s" % (a.set, extra[:5]))
    full = {i: res.get(i, 0.0) for i in want}  # a missing case is a 0, never a skip
    missing = [i for i in want if i not in res]
    hidden, zeroed = None, 0
    checks = P["hidden_checks"]
    if a.hidden and not checks:
        die("--hidden given but the run declared no hidden checks (init --hidden-checks)")
    if checks and a.set in ("select", "confirm"):
        if not a.hidden:
            die("the run declares hidden checks %s; pass --hidden {case_id: {check: true|false}}. "
                "A missing hidden result is a fail, never a pass." % checks)
        h = read_json(a.hidden)
        if not isinstance(h, dict):
            die("--hidden must be a JSON object")
        unknown = sorted({c for row in h.values() if isinstance(row, dict) for c in row} - set(checks))
        if unknown or sorted(set(map(str, h)) - set(want)):
            die("--hidden has unknown checks %s or case ids %s" % (unknown, sorted(set(map(str, h)) - set(want))[:5]))
        passed = 0
        for i in want:
            row = h.get(i) or {}
            ok = [row.get(c) is True for c in checks]
            passed += sum(ok)
            if not all(ok) and full[i] > 0:
                full[i] = 0.0  # a failed hidden check scores that case 0
                zeroed += 1
        hidden = [passed, len(want) * len(checks)]
    fail_outputs = None
    if getattr(a, "outputs", None):
        if a.set != "train":
            die("--outputs is allowed only on --set train; held-out and confirm outputs stay out of the ledger")
        raw_outs = read_json(a.outputs)
        if not isinstance(raw_outs, dict):
            die("--outputs must be a JSON object {case_id: output}")
        fail_outputs = {}
        for i in want:
            if full[i] < 1.0 and i in raw_outs:
                val = raw_outs[i]
                txt = json.dumps(val, ensure_ascii=False) if isinstance(val, (dict, list)) else str(val)
                fail_outputs[i] = txt.strip()[:240]
    st["scores"] = [s for s in st["scores"] if not (s["id"] == a.id and s["set"] == a.set and s["gen"] == gen)]
    st["seq"] = st.get("seq", 0) + 1
    rec = {"id": a.id, "set": a.set, "gen": gen, "slice": slice_name(st, gen) if a.set == "select" else a.set,
           "mean": mean(list(full.values())), "cases": full, "missing": len(missing),
           "hidden": hidden, "zeroed": zeroed, "seq": st["seq"]}
    if fail_outputs is not None:
        rec["failure_outputs"] = fail_outputs
    st["scores"].append(rec)
    if a.cost is not None:
        V[a.id]["cost"] = a.cost
    st["calls"] += a.calls
    save(run, st)
    if a.set == "select" and gen >= st["split"]["slices"]:
        warn("generation %d reuses slice %s: that slice has been looked at before" % (gen, slice_name(st, gen)))
    print("%s %s g%d mean=%.3f n=%d missing=%d%s" % (a.id, a.set, gen, mean(list(full.values())), len(full), len(missing),
          (" hidden=%d/%d zeroed=%d" % (hidden[0], hidden[1], zeroed)) if hidden else ""))

def cmd_leak(a):
    """Goodhart check: does the artifact quote case inputs verbatim?"""
    run, st = open_run(a, mutate=bool(a.id))
    with open(a.artifact, encoding="utf-8", errors="replace") as f:
        text = f.read().lower()
    keys = [k for k in st["lock"] if k.endswith(".jsonl") and (k.startswith("sealed:") or k == "run:sets/train.jsonl")]
    hits = []
    for k in keys:
        for r in read_jsonl(resolve(run, st, k)):
            s = r.get("input")
            s = s if isinstance(s, str) else json.dumps(s, ensure_ascii=False)
            s = s.strip().lower()
            if len(s) >= a.min_len and s in text:
                hits.append(str(r["id"]))  # one hit per case, however many files hold it
    hits = sorted(set(hits))
    if a.id:
        v = st["variants"].get(a.id) or die("unknown variant %s" % a.id)
        v["flags"] = [f for f in v["flags"] if not f.startswith("LEAK")]
        if len(hits) > a.allow:
            v["flags"].append("LEAK:%d" % len(hits))
        save(run, st)
    print("leak hits=%d%s" % (len(hits), (" " + ", ".join(hits[:8])) if hits else ""))
    sys.exit(1 if len(hits) > a.allow else 0)


# ---------- commands: selection ----------

def cmd_select(a):
    run, st = open_run(a, mutate=True)
    not_stopped(st, "selection")
    P, V = st["params"], st["variants"]
    k = a.k if a.k is not None else P["k"]
    nov = a.novelty if a.novelty is not None else P["novelty"]
    gens = selected_gens(st)
    if gens and a.gen <= gens[-1]:
        if not (a.redo and a.gen == gens[-1]):
            die("generation %d is already selected (pass --redo to redo the last one)" % a.gen)
        gens = gens[:-1]
    elders = st["generations"][str(gens[-1])]["survivors"] if gens else []
    born = [vid for vid, v in V.items() if v["gen"] == a.gen]
    drop = [d for d in (a.drop or "").split(",") if d]
    seeds = [vid for vid, v in V.items() if v["op"] == "seed"]
    if set(seeds) & set(drop):
        die("the seed is the control: it is re-scored on every slice and cannot be dropped")
    missing = sorted(vid for vid in set(elders) | set(born) | set(seeds)
                     if vid not in drop and not get_score(st, vid, "select", a.gen))
    if missing:
        die("no gen-%d held-out score for %s. Survivors and the seed (the control) are re-scored on every new slice "
            "and every child is scored; score them, or pass --drop with a reason in the log." % (a.gen, ",".join(missing)))
    unreg = unregistered_dirs(run, st)
    if unreg and not a.force:
        die("RUN/variants/ holds %s, which no ledger variant points to: a bred child that is not registered. "
            "Run add for it first, or pass --force to rank without it (logged)." % ",".join(unreg))
    if unreg:
        st.setdefault("ignored_dirs", []).extend(unreg)
        st["events"].append("select g%d --force: ranked without unregistered %s" % (a.gen, ",".join(unreg)))
        warn("ranking without unregistered %s (logged)" % ",".join(unreg))
    if gens:
        left = [V[vid]["op"] for vid in born]
        for po in st["generations"][str(gens[-1])].get("plan_ops") or []:
            if po["op"] in left:
                left.remove(po["op"])
            elif not po.get("optional"):
                warn("planned child missing: %s of %s has no gen-%d variant" % (po["op"], "+".join(po["parents"]), a.gen))
    if a.cost_baseline is not None:
        if a.gen != 0 or any(v["gen"] > 0 for v in V.values()):
            die("--cost-baseline is set once, at the gen-0 selection, before any child exists")
        if a.cost_baseline <= 0:
            die("--cost-baseline must be > 0")
        old_baseline = P.get("cost_baseline")
        P["cost_baseline"], P["cost_baseline_from"] = a.cost_baseline, "select-g0"
        st["events"].append("cost baseline set to %g at the gen-0 selection" % a.cost_baseline)
    rows = [r for r in fitness_table(st, a.gen) if r["id"] not in drop]
    if not rows:
        die("no select scores for generation %d" % a.gen)
    eligible = [r for r in rows if not r["flags"]]
    survivors = [r["id"] for r in eligible[:k]]
    why = {s: "top-%d fitness" % k for s in survivors}
    # novelty slot: Pareto wins, then behavioural distance (case-outcome disagreement), then content/genome distance
    seed_ids = {r["id"] for r in rows if V[r["id"]]["op"] == "seed"}
    seed_fit = [r["fitness"] for r in rows if r["id"] in seed_ids]
    top = eligible[0]["fitness"] if eligible else 0.0
    viab_floor = top * P["viability"] if top > 0 else top - 0.25
    by_id = {r["id"]: r for r in rows}
    def pareto_wins(r):
        n = 0
        for cid, sc in r["cases"].items():
            best = max([by_id[s]["cases"].get(cid, 0) for s in survivors] or [0])
            if sc > best:
                n += 1
        return n
    if seed_fit:
        floor, floor_note = max(seed_fit), "beat the seed"
        rest = [r for r in eligible if r["id"] not in survivors and r["fitness"] > floor]
        # if the seed itself took an elite slot (e.g. cost tie), still allow a non-seed Pareto specialist above viability
        if not rest and (set(survivors) & seed_ids):
            rest = [r for r in eligible if r["id"] not in survivors and r["id"] not in seed_ids
                    and pareto_wins(r) > 0 and r["fitness"] >= viab_floor]
            if rest:
                floor_note = "pareto over seed-elite, >= %.2f x top" % P["viability"]
    else:
        floor, floor_note = viab_floor, ">= %.2f x top" % P["viability"]
        rest = [r for r in eligible if r["id"] not in survivors and r["fitness"] >= floor]
    for _ in range(nov):
        if not rest:
            break
        def bdist(r):
            ds = [behaviour_distance(r, by_id[s]) for s in survivors]
            return min(ds) if ds else 1.0
        def gdist(r):
            ds = [distance(run, V, r["id"], s) for s in survivors]
            return min(ds) if ds else (1.0, "genome")
        best = max(rest, key=lambda r: (pareto_wins(r), round(bdist(r), 6), round(gdist(r)[0], 6), r["fitness"]))
        bd, bdv = gdist(best), bdist(best)
        why[best["id"]] = "novelty slot (pareto_wins=%d, behav_distance=%.2f, %s_distance=%.2f, %s)" % (
            pareto_wins(best), bdv, bd[1], bd[0], floor_note)
        survivors.append(best["id"])
        rest = [r for r in rest if r["id"] != best["id"]]
    champ = eligible[0]["id"] if eligible else None
    newborn = [r for r in eligible if V[r["id"]]["gen"] == a.gen]
    olds = [r for r in eligible if V[r["id"]]["gen"] < a.gen]
    slice_n = len(rows[0]["cases"]) if rows and rows[0].get("cases") else 0
    eff_eps = max(P["epsilon"], 1.0 / slice_n) if slice_n else P["epsilon"]
    improved = None
    if olds and any(V[r["id"]]["gen"] == a.gen for r in rows):
        improved = bool(newborn) and newborn[0]["fitness"] > olds[0]["fitness"] + eff_eps
    ceiling = len(eligible) >= 2 and eligible[0]["select"] >= a.ceiling and eligible[1]["select"] >= a.ceiling
    plan, plan_ops = [], []
    non_seed_surv = [s for s in survivors if V[s]["op"] != "seed"]
    E = non_seed_surv[0] if non_seed_surv else (survivors[0] if survivors else None)
    partner_pool = [s for s in (non_seed_surv[1:] if len(non_seed_surv) >= 2 else survivors) if s != E] if E else []
    if E and partner_pool:
        D = max(partner_pool, key=lambda s: (
            sum(1 for cid, sc in by_id[s]["cases"].items() if sc > by_id[E]["cases"].get(cid, 0)),
            round(behaviour_distance(by_id[E], by_id[s]), 6),
            round(distance(run, V, E, s)[0], 6),
        ))
        dist, how = distance(run, V, E, D)
        bdist_ed = behaviour_distance(by_id[E], by_id[D])
        dwins = sum(1 for cid, sc in by_id[D]["cases"].items() if sc > by_id[E]["cases"].get(cid, 0))
        if dist < 0.25 and not dwins:
            plan.append("skip crossover %s x %s (%s distance %.2f < 0.25, and %s wins no case over %s): "
                        "wildcard mutation of %s instead" % (E, D, how, dist, D, E, D))
            plan_ops.append({"op": "mutation", "parents": [D]})
        elif bdist_ed < 0.05 and not dwins:
            plan.append("skip crossover %s x %s (behaviour distance %.2f < 0.05, and %s wins no case over %s): "
                        "wildcard mutation of %s instead" % (E, D, bdist_ed, D, E, D))
            plan_ops.append({"op": "mutation", "parents": [D]})
        else:
            plan.append("crossover %s x %s (%s distance %.2f, behaviour distance %.2f, %s wins %d case(s) over %s)"
                        % (E, D, how, dist, bdist_ed, D, dwins, E))
            plan_ops.append({"op": "crossover", "parents": [E, D]})
    if E:
        plan.append("mutation (reflective, EVO feedback) of %s" % E)
        plan_ops.append({"op": "mutation", "parents": [E]})
        costly = max(non_seed_surv or survivors, key=lambda s: (V[s].get("cost") or 0, s))
        plan.append("ablate %s (switch 1-2 genes OFF; keep it if fitness holds at lower cost)" % costly)
        plan_ops.append({"op": "ablate", "parents": [costly]})
    if len(survivors) >= 2:
        plan.append("optional, population >= 5: wildcard mutation of %s (another model or representation)" % survivors[-1])
        plan_ops.append({"op": "mutation", "parents": [survivors[-1]], "optional": True})
    G = st["generations"].setdefault(str(a.gen), {})
    G.update({"slice": slice_name(st, a.gen), "survivors": survivors, "why": why, "champion": champ, "improved": improved,
              "effective_epsilon": eff_eps, "ceiling": ceiling, "dropped_by_orchestrator": drop, "plan": plan, "plan_ops": plan_ops,
              "table": [{k2: r[k2] for k2 in ("id", "select", "vs_seed", "train", "gap", "cost", "fitness", "hidden", "flags")}
                        for r in rows]})
    st["events"].append("select g%d survivors=%s champion=%s improved=%s" % (a.gen, survivors, champ, improved))
    reasons, _ = stop_reasons(st)
    if reasons:
        st["stopped"], st["stop_reason"] = True, "; ".join(reasons)
        st["events"].append("STOP " + st["stop_reason"])
    save(run, st)
    print("| id | select | vs seed | train | gap | hidden | cost | fitness | flags | fate |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        fate = why.get(r["id"], "dropped" if not r["flags"] else "rejected")
        print("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (r["id"], f3(r["select"]), f3(r["vs_seed"]), f3(r["train"]),
              f3(r["gap"]), f3(r["hidden"]), "-" if r["cost"] is None else r["cost"], f3(r["fitness"]),
              ",".join(r["flags"]) or "-", fate))
    print("champion=%s improved_over_elders=%s (eff_eps=%.3f, slice_n=%d) slice=%s" % (
        champ, improved, eff_eps, slice_n, slice_name(st, a.gen)))
    if a.cost_baseline is not None:
        print("cost baseline %g (was %s), set at the gen-0 selection; fitness above uses it" % (
            a.cost_baseline, "none" if old_baseline is None else "%g" % old_baseline))
    if champ is None:
        rc, rg = run_champion(st)
        print("NO ELIGIBLE VARIANT in gen %d. The run champion stays %s (gen %s); confirm uses it." % (a.gen, rc, rg))
    if a.gen == 0 and P["lambda_cost"] and P.get("cost_baseline"):
        costs = [V[r["id"]]["cost"] for r in rows if V[r["id"]]["op"] != "seed" and V[r["id"]].get("cost") is not None]
        capped = (2 ** P["cost_cap"] - 1) * P["cost_baseline"]
        if costs and median(costs) >= capped:
            warn("STUB SEED: the median gen-0 cost %g is at least %gx the cost baseline %g, so most variants pay the "
                 "capped cost penalty and cost cannot rank them. Redo: select --gen 0 --redo --cost-baseline %g "
                 "(the median gen-0 cost)." % (median(costs), 2 ** P["cost_cap"] - 1, P["cost_baseline"], median(costs)))
    if ceiling:
        print("CEILING: the top two score >= %.2f on hidden cases; quality no longer ranks them. "
              "Add harder cases or accept a cost-only search." % a.ceiling)
    if reasons:
        print("STOP: " + st["stop_reason"] + ". Next: score the champion and the seed on the confirm set, then run confirm.")
    else:
        print("breeding plan for gen %d: %s" % (a.gen + 1, "; ".join(plan)))

def cmd_status(a):
    run = os.path.abspath(a.dir)
    st = load(run)
    P = st["params"]
    bad = broken_locks(run, st)
    reasons, streak = stop_reasons(st)
    gens = selected_gens(st)
    print("generations=%s calls=%d/%d plateau_streak=%d locks=%s" % (gens, st["calls"], P["budget_calls"], streak,
          "BROKEN (" + "; ".join(bad) + ")" if bad else "ok"))
    rc, rg = run_champion(st)
    print("champion=%s (gen %s)%s" % (rc, rg, ("; declared second comparison vs %s" % st["declared"]["second"]) if st.get("declared") else ""))
    if st.get("confirm"):
        print("CONFIRMED-ONCE: verdict %s" % st["confirm"]["verdict"])
    elif st.get("stopped"):
        print("STOPPED: %s. Confirm is open (once)." % st["stop_reason"])
    else:
        print("STOP: " + "; ".join(reasons) if reasons else "CONTINUE")
    sys.exit(1 if bad else 0)

def cmd_stop(a):
    run, st = open_run(a, mutate=True)
    not_stopped(st, "stop")
    reasons, _ = stop_reasons(st)
    if not reasons and not a.reason:
        die("no stop rule fired; pass --reason to stop by hand (for example, the user asked)")
    st["stopped"] = True
    st["stop_reason"] = "; ".join(reasons) if reasons else "manual: " + a.reason
    st["events"].append("STOP " + st["stop_reason"])
    save(run, st)
    print("stopped: %s" % st["stop_reason"])

def _sign_test_p(wins, losses):
    n = wins + losses
    if n == 0:
        return 1.0
    k = min(wins, losses)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / 2.0 ** n
    return min(1.0, 2 * tail)

def _boot_ci(d, boot, rng):
    boots = sorted(mean([d[rng.randrange(len(d))] for _ in d]) for _ in range(boot))
    return boots[int(0.025 * boot)], boots[int(0.975 * boot) - 1]

def _compare(st, x, y, boot, seed):
    """Paired comparison of x and y on the confirm set: quality and cost-adjusted bootstrap CIs, sign test, power."""
    V = st["variants"]
    sa, sb = get_score(st, x, "confirm", 0), get_score(st, y, "confirm", 0)
    ids = sorted(sa["cases"])
    d = [sa["cases"][i] - sb["cases"][i] for i in ids]
    dc = cost_penalty(st, V[x]) - cost_penalty(st, V[y])
    adj = [v - dc for v in d]
    wins = sum(1 for v in d if v > 0); losses = sum(1 for v in d if v < 0)
    lo_q, hi_q = _boot_ci(d, boot, random.Random(seed))
    lo, hi = _boot_ci(adj, boot, random.Random(seed))
    sd = stdev(d)
    return {"a": x, "b": y, "n": len(d), "mean_a": sa["mean"], "mean_b": sb["mean"], "diff": mean(d),
            "ci95_quality": [lo_q, hi_q], "cost_delta": dc, "diff_cost_adjusted": mean(adj), "ci95": [lo, hi],
            "wins": wins, "losses": losses, "ties": len(d) - wins - losses, "sign_p": _sign_test_p(wins, losses),
            "diff_sd": sd, "mde": mde(len(d), sd or ASSUMED_SD)}

def _ci_verdict(c):
    return "CONFIRMED" if c["ci95"][0] > 0 else "WORSE" if c["ci95"][1] < 0 else "NULL"

def _cmp_line(c):
    return ("%s vs %s on %d sealed cases: %.3f vs %.3f, diff %+.3f (quality CI [%+.3f, %+.3f]); cost-adjusted diff %+.3f, "
            "95%% CI [%+.3f, %+.3f]; W/L/T %d/%d/%d, sign p=%.3f" % (
                c["a"], c["b"], c["n"], c["mean_a"], c["mean_b"], c["diff"], c["ci95_quality"][0], c["ci95_quality"][1],
                c["diff_cost_adjusted"], c["ci95"][0], c["ci95"][1], c["wins"], c["losses"], c["ties"], c["sign_p"]))

def cmd_confirm(a):
    run, st = open_run(a, mutate=True)
    if not st.get("stopped"):
        die("confirm runs once, after the run stops (status STOP or the stop command)")
    if st.get("confirm"):
        die("confirm already ran (%s); the confirm set is spent" % st["confirm"]["verdict"])
    V, P = st["variants"], st["params"]
    gens = selected_gens(st)
    if not gens:
        die("no generation was selected")
    champ, cg = run_champion(st)
    if champ is None:
        die("no generation had an eligible champion; there is nothing to confirm")
    if a.a != champ:
        die("--a must be the champion (%s, from gen %d: the last generation with an eligible champion), "
            "not a pick by hand" % (champ, cg))
    if cg != gens[-1]:
        warn("generation %d had no eligible champion; confirming %s, the champion of generation %d" % (gens[-1], champ, cg))
    if a.b not in V or V[a.b]["op"] != "seed":
        die("--b must be the seed: a champion is confirmed against the control")
    sa, sb = get_score(st, a.a, "confirm", 0), get_score(st, a.b, "confirm", 0)
    if not sa or not sb:
        die("score both %s and %s on --set confirm first" % (a.a, a.b))
    sec = (st.get("declared") or {}).get("second")
    if sec and sec != champ and not get_score(st, sec, "confirm", 0):
        die("the declared second comparison needs %s scored on --set confirm first" % sec)
    out = _compare(st, a.a, a.b, a.boot, a.seed)
    hr = hidden_rate(sa)
    sel_a, sel_s = get_score(st, a.a, "select", cg), get_score(st, a.b, "select", cg)
    # the drop is measured against the seed, so a hard confirm draw does not read as overfit
    if sel_a and sel_s:
        drop, drop_kind = (sel_a["mean"] - sel_s["mean"]) - (sa["mean"] - sb["mean"]), "vs seed"
    elif sel_a:
        drop, drop_kind = sel_a["mean"] - sa["mean"], "absolute"
    else:
        drop, drop_kind = None, None
    if hr is not None and hr < P["min_hidden"]:
        verdict = "HIDDEN_FAIL"
    elif drop is not None and drop > P["max_drop"]:
        verdict = "OVERFIT_DROP"
    else:
        verdict = _ci_verdict(out)
    out.update({"hidden_a": hr, "last_heldout_a": sel_a["mean"] if sel_a else None, "drop": drop, "drop_kind": drop_kind,
                "champion_gen": cg, "champion_is_gen0": V[champ]["gen"] == 0, "verdict": verdict})
    if sec:
        if sec == champ:
            out["second"] = {"b": sec, "verdict": "SAME", "note": "the champion is the gen-0 best; no bred variant beat it in selection"}
        else:
            s2 = _compare(st, champ, sec, a.boot, a.seed)
            s2["verdict"] = _ci_verdict(s2)
            out["second"] = s2
    st["confirm"] = out
    st["events"].append("confirm %s vs %s: %s%s" % (a.a, a.b, verdict, (" | second vs %s: %s" % (sec, out["second"]["verdict"])) if sec else ""))
    save(run, st)
    print("%s; hidden %s; held-out->confirm drop (%s) %s -> %s" % (_cmp_line(out), f3(hr), drop_kind or "-", f3(drop), verdict))
    if out["champion_is_gen0"]:
        print("NOTE: the champion is a gen-0 variant: no bred child won. %s is not a breeding win." % verdict)
    print("power: n=%d, minimum detectable effect %.3f (paired, alpha 0.05, power 0.8, observed difference SD %.2f)" % (
        out["n"], out["mde"], out["diff_sd"]))
    if sec:
        s2 = out["second"]
        if s2["verdict"] == "SAME":
            print("second (declared, gen0-best): %s" % s2["note"])
        else:
            print("second (declared, gen0-best): %s -> %s" % (_cmp_line(s2), s2["verdict"]))

def cmd_declare(a):
    """Pre-declare the second confirm comparison: the champion against the best gen-0 variant."""
    run, st = open_run(a, mutate=True)
    if st.get("declared"):
        die("a second comparison is already declared (vs %s); it is declared once" % st["declared"]["second"])
    if st.get("confirm") or any(s["set"] == "confirm" for s in st["scores"]):
        die("declare the second comparison before any confirm-set score exists")
    G0 = st["generations"].get("0") or {}
    if "survivors" not in G0:
        die("select generation 0 first: the gen-0 best is its champion")
    # the best NON-seed gen-0 variant: the seed is already the primary control, and it can win gen 0 on cost
    V = st["variants"]
    best = next((r["id"] for r in G0.get("table", []) if V[r["id"]]["op"] != "seed" and not r["flags"]), None)
    if not best:
        die("generation 0 has no eligible non-seed variant to compare with")
    st["declared"] = {"second": best, "rule": a.second, "after_events": len(st["events"])}
    st["events"].append("declare second comparison: champion vs %s (%s)" % (best, a.second))
    save(run, st)
    print("declared: confirm will also compare the champion with %s, the best non-seed gen-0 variant by held-out "
          "fitness (gen-0 champion: %s). Score it on --set confirm too." % (best, G0.get("champion")))


# ---------- commands: reports and feedback ----------

def _feedback_one(run, st, vid, gen):
    sel = get_score(st, vid, "select", gen)
    tr = get_score(st, vid, "train", gen)
    out = {"variant": vid}
    strat = (st.get("split") or {}).get("stratify")
    if tr:
        out["train_mean"] = round(tr["mean"], 3)
        out["train_failures"] = sorted(k for k, v in tr["cases"].items() if v < 1)
        if tr.get("failure_outputs"):
            out["train_failure_outputs"] = {k: tr["failure_outputs"][k] for k in out["train_failures"] if k in tr["failure_outputs"]}
        if strat:
            tk = {}
            for r in read_jsonl(set_path(run, st, "train", gen)):
                tk.setdefault(str(r.get(strat, "")), []).append(tr["cases"].get(str(r["id"]), 0.0))
            out["train_by_kind"] = {k: "%d/%d" % (sum(1 for x in v if x >= 1.0), len(v)) for k, v in sorted(tk.items())}
    if sel:
        out["hidden_mean_coarse"] = round(sel["mean"] * 20) / 20.0
        # Per-kind hidden rates (0.05 steps, pooled over seen slices, zero case ids/inputs/outputs):
        # shown when train is solved, OR on larger train sets (>= 20 cases) once train_mean >= 0.90.
        unlock_kinds = bool(tr) and (not out["train_failures"] or (len(tr["cases"]) >= 20 and tr["mean"] >= 0.90))
        if unlock_kinds and strat:
            per_slice = {}
            for rec in sorted((s for s in st["scores"] if s["id"] == vid and s["set"] == "select" and s["gen"] <= gen),
                              key=lambda s: (s["gen"], s.get("seq", 0))):
                per_slice[rec["slice"]] = rec  # a reused slice counts once, with its newest score
            kinds = {}
            for rec in per_slice.values():
                for r in read_jsonl(set_path(run, st, "select", rec["gen"])):
                    kinds.setdefault(str(r.get(strat, "")), []).append(rec["cases"].get(str(r["id"]), 0.0))
            out["hidden_by_kind_coarse"] = {k: round(mean(v) * 20) / 20.0 for k, v in sorted(kinds.items()) if len(v) >= KIND_FLOOR}
            out["hidden_by_kind_note"] = "pooled over %d held-out slice(s); kinds with at least %d cases" % (len(per_slice), KIND_FLOOR)
    return out, tr, sel

def cmd_feedback(a):
    """What an author or breeder may see: train failures by id (plus visible train outputs if recorded),
    per-kind train pass counts, and the hidden mean in 0.05 steps. When train is solved (or >= 0.90 on
    >= 20 train cases), also pooled per-kind hidden rates (0.05 steps). With --vs, also prints visible
    train win/loss splits and coarse held-out behavioural disagreement. Never prints any held-out case
    id, input or output."""
    run, st = open_run(a)
    fb_a, tr_a, sel_a = _feedback_one(run, st, a.id, a.gen)
    if not getattr(a, "vs", None):
        print(json.dumps(fb_a, indent=1))
        return
    fb_b, tr_b, sel_b = _feedback_one(run, st, a.vs, a.gen)
    diff = {}
    if tr_a and tr_b:
        ids = sorted(set(tr_a["cases"]) & set(tr_b["cases"]))
        diff["train_a_only_wins"] = [i for i in ids if tr_a["cases"][i] > tr_b["cases"][i]]
        diff["train_b_only_wins"] = [i for i in ids if tr_b["cases"][i] > tr_a["cases"][i]]
        diff["train_both_fail"] = [i for i in ids if tr_a["cases"][i] < 1.0 and tr_b["cases"][i] < 1.0]
    if sel_a and sel_b:
        diff["hidden_behav_distance_coarse"] = round(behaviour_distance(sel_a, sel_b) * 20) / 20.0
    if "hidden_by_kind_coarse" in fb_a and "hidden_by_kind_coarse" in fb_b:
        ka, kb = fb_a["hidden_by_kind_coarse"], fb_b["hidden_by_kind_coarse"]
        adv = {k: round((ka[k] - kb[k]) * 20) / 20.0 for k in sorted(set(ka) & set(kb)) if abs(ka[k] - kb[k]) >= 0.04}
        if adv:
            diff["hidden_kind_advantage_a_minus_b"] = adv
    print(json.dumps({"a": fb_a, "b": fb_b, "pair_diff": diff}, indent=1))

def cmd_lineage(a):
    run, st = open_run(a)
    V = st["variants"]
    L = ["# Lineage: %s (%s)" % (st["name"], st["kind"]), ""]
    if st.get("split"):
        s = st["split"]
        L.append("Split seed %d: %s; %d unused. Held-out slices are disjoint; one slice per generation; "
                 "the confirm set is sealed until the end." % (s["seed"], ", ".join("%s %d" % kv for kv in sorted(s["sizes"].items())), s["unused"]))
        L.append("")
    P = st["params"]
    L.append("Fitness = held-out mean - %.3f x min(%.1f, log2(1 + cost / %s)). Hidden checks: %s (min pass rate %.2f)." % (
        P["lambda_cost"], P["cost_cap"], P.get("cost_baseline"), ", ".join(P["hidden_checks"]) or "none", P["min_hidden"]))
    L.append("Gate: BELOW_CONTROL when the Wilson 95% upper bound of a variant's held-out mean is below the seed's mean "
             "on the same slice (no seed score: the slice median). Train scores only guide breeders.")
    L += ["", "## Variants", "", "| id | gen | op | author | parents | genes present |", "|---|---|---|---|---|---|"]
    for vid in sorted(V, key=lambda x: (V[x]["gen"], x)):
        v = V[vid]
        L.append("| %s | %d | %s | %s | %s | %d |" % (vid, v["gen"], v["op"], v["author"] or "-",
                 ",".join(v["parents"]) or "-", len(present(v["genome"]))))
    L += ["", "## Scores per generation", ""]
    for g in sorted(st["generations"], key=int):
        G = st["generations"][g]
        if "table" not in G:
            continue
        L += ["### Generation %s (slice %s)" % (g, G.get("slice")), "",
              "| id | select | vs seed | train | gap | hidden | cost | fitness | flags | fate |", "|---|---|---|---|---|---|---|---|---|---|"]
        for r in G["table"]:
            fate = G["why"].get(r["id"], "rejected" if r["flags"] else "dropped")
            L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (r["id"], f3(r["select"]), f3(r.get("vs_seed")),
                     f3(r["train"]), f3(r["gap"]), f3(r.get("hidden")), "-" if r["cost"] is None else r["cost"],
                     f3(r["fitness"]), ",".join(r["flags"]) or "-", fate))
        L += ["", "Champion: %s. A child beat its elders: %s.%s" % (G["champion"], G["improved"],
              " CEILING: the top two are at or above the ceiling, so only cost ranks them." if G.get("ceiling") else ""), ""]
    L += ["## Gene provenance (bred variants)", "", "| variant | gene | state | declared from | inferred source | note |", "|---|---|---|---|---|---|"]
    for vid in sorted(V, key=lambda x: (V[x]["gen"], x)):
        v = V[vid]
        if v["op"] not in BRED_OPS:
            continue
        for gname, p in sorted(v.get("provenance", {}).items()):
            L.append("| %s | %s | %s | %s | %s | %s |" % (vid, gname, p["state"], p["declared"] or "-", p["source"], p.get("note", "-")))
    if st.get("stopped"):
        L += ["", "Stopped: %s." % st["stop_reason"]]
    if st.get("confirm"):
        c = st["confirm"]
        L += ["", "## Confirmation on the sealed set", "",
              "%s vs %s on %d cases: %.3f vs %.3f, diff %+.3f (quality CI [%+.3f, %+.3f]); cost-adjusted diff %+.3f, "
              "95%% CI [%+.3f, %+.3f]; W/L/T %d/%d/%d; sign test p=%.3f; hidden %s; held-out to confirm drop %s. **%s**." % (
                  c["a"], c["b"], c["n"], c["mean_a"], c["mean_b"], c["diff"], c["ci95_quality"][0], c["ci95_quality"][1],
                  c["diff_cost_adjusted"], c["ci95"][0], c["ci95"][1], c["wins"], c["losses"], c["ties"], c["sign_p"],
                  f3(c["hidden_a"]), f3(c["drop"]), c["verdict"])]
        if c.get("champion_is_gen0"):
            L.append("The champion is a gen-0 variant: no bred child won. This verdict is not a breeding win.")
        if c.get("mde") is not None:
            L.append("Power: minimum detectable effect %.3f on %d cases." % (c["mde"], c["n"]))
        s2 = c.get("second")
        if s2:
            L += ["", "Declared second comparison (champion vs the gen-0 best): " + (
                s2["note"] if s2["verdict"] == "SAME" else _cmp_line(s2)) + ". **%s**." % s2["verdict"]]
    L += ["", "Agent calls used: %d of %d." % (st["calls"], P["budget_calls"])]
    text = "\n".join(L) + "\n"
    if a.out:
        with open(a.out, "w") as f:
            f.write(text)
        print("wrote " + a.out)
    else:
        print(text)

def cmd_genes(a):
    """Write the run's gene pool: every gene name, who had it first, who carries it now."""
    run, st = open_run(a)
    V = st["variants"]
    first, carriers = {}, {}
    for vid in sorted(V, key=lambda x: (V[x]["gen"], x)):
        for g, gv in V[vid]["genome"].items():
            first.setdefault(g, vid)
            if gv["state"] in PRESENT:
                carriers.setdefault(g, []).append(vid)
    L = ["# Gene pool: %s" % st["name"], "", "| gene | first seen in | carried by (ON, CHANGED or NEW) |", "|---|---|---|"]
    for g in sorted(first):
        L.append("| %s | %s | %s |" % (g, first[g], ", ".join(carriers.get(g, [])) or "nobody (lost)"))
    out = a.out or os.path.join(run, "genes.md")
    with open(out, "w") as f:
        f.write("\n".join(L) + "\n")
    print("genes=%d lost=%d" % (len(first), sum(1 for g in first if g not in carriers)))


# ---------- commands: blind judge ----------

def cmd_judge_pack(a):
    """Anonymise outputs for a blind judge: labels cand-1..P shuffled per case; the key stays in SEALED."""
    run, st = open_run(a, mutate=True)
    if a.set == "confirm" and not st.get("stopped"):
        die("the confirm set is sealed until the run stops")
    gen = a.gen if a.gen is not None else 0
    cases = read_jsonl(set_path(run, st, a.set, gen))
    outs = {}
    for spec in a.outputs:
        vid, _, path = spec.partition("=")
        if vid not in st["variants"] or not path:
            die("--outputs takes <variant id>=<outputs.json>; bad: %s" % spec)
        o = read_json(path)
        if not isinstance(o, dict):
            die("%s must be a JSON object {case_id: output}" % path)
        outs[vid] = {str(k): v for k, v in o.items()}
    if len(outs) < 2:
        warn("one variant only: the judge can still score it, but it is not comparative")
    pid = secrets.token_hex(6)
    sr = secrets.SystemRandom()
    packet, key, missing = [], {}, {}
    for c in cases:
        cid = str(c["id"])
        vids = list(outs)
        sr.shuffle(vids)
        labels = {"cand-%d" % (i + 1): vid for i, vid in enumerate(vids)}
        key[cid] = labels
        item = {"id": cid, "input": c["input"], "outputs": [{"label": lb, "output": outs[v].get(cid, "")} for lb, v in labels.items()]}
        if c.get("rubric") is not None:
            item["rubric"] = c["rubric"]
        if a.with_expected and c.get("expected") is not None:
            item["reference"] = c["expected"]
        missing[cid] = sorted(v for v in vids if cid not in outs[v])
        packet.append(item)
    sr.shuffle(packet)
    out = os.path.abspath(a.out) if a.out else os.path.join(st["sealed_dir"], "judge", "packet-%s.json" % pid)
    if inside(out, run) and not inside(out, st["sealed_dir"]):
        die("the packet holds held-out inputs; write it outside RUN (default: SEALED/judge/)")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"pack": pid, "scale": a.scale, "cases": packet}, f, ensure_ascii=False, indent=1)
    kp = os.path.join(st["sealed_dir"], "judge", "key-%s.json" % pid)
    with open(kp, "w") as f:
        json.dump({"set": a.set, "gen": gen, "key": key, "missing": missing, "scale": a.scale}, f, indent=1)
    add_lock(run, st, kp)
    st["judge"][pid] = {"set": a.set, "gen": gen, "variants": sorted(outs), "unpacked": False}
    save(run, st)
    print("pack %s: %d cases x %d candidates -> %s (key sealed)" % (pid, len(packet), len(outs), out))

def cmd_judge_unpack(a):
    """Map judge scores back to variants; write one {case_id: 0..1} file per variant for EVO score."""
    run, st = open_run(a, mutate=True)
    J = st["judge"].get(a.pack) or die("unknown pack %s" % a.pack)
    if J["unpacked"]:
        die("pack %s was unpacked already; a re-judged batch needs a new pack" % a.pack)
    K = read_json(os.path.join(st["sealed_dir"], "judge", "key-%s.json" % a.pack))
    scores = read_json(a.scores)
    if not isinstance(scores, dict):
        die("judge scores must be {case_id: {cand-N: score}}")
    scale = float(K["scale"])
    per = {vid: {} for vid in J["variants"]}
    gaps = 0
    for cid, labels in K["key"].items():
        row = scores.get(cid) or {}
        for lb, vid in labels.items():
            v = row.get(lb)
            if vid in K["missing"].get(cid, []):
                per[vid][cid] = 0.0  # no output: 0 whatever the judge said
            elif isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= scale:
                per[vid][cid] = 0.0
                gaps += 1
            else:
                per[vid][cid] = v / scale
    os.makedirs(a.out_dir, exist_ok=True)
    for vid, sc in per.items():
        p = os.path.join(a.out_dir, "%s-%s-g%d.json" % (vid, K["set"], K["gen"]))
        with open(p, "w") as f:
            json.dump(sc, f, indent=0)
        print("wrote %s mean=%.3f" % (p, mean(list(sc.values()))))
    J["unpacked"] = True
    J["judge_gaps"] = gaps
    save(run, st)
    if gaps:
        warn("%d judge scores were missing or out of range and count as 0; re-run the judge once on a new pack if many" % gaps)


# ---------- runners (no ledger; one isolated call per case) ----------

def child_env():
    return {k: v for k, v in os.environ.items() if not SCRUB_ENV.match(k)}

def runner_dir():
    base = os.path.join(evo_home(), "runner")
    os.makedirs(base, exist_ok=True)
    return tempfile.mkdtemp(dir=base)

def read_cases(files):
    seen, out = set(), []
    for f in files:
        for c in read_jsonl(f):
            if str(c["id"]) not in seen:
                seen.add(str(c["id"]))
                out.append(c)
    return out

PY_CHILD = r'''
import importlib.util, json, signal, sys
out_path, art, func, timeout = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
inp = json.loads(sys.stdin.read())
def put(obj):
    with open(out_path, "w") as f:
        json.dump(obj, f, default=repr)
try:
    spec = importlib.util.spec_from_file_location("variant", art)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    fn = getattr(mod, func)
except BaseException as e:
    put({"ok": False, "error": "load: " + repr(e)}); sys.exit(0)
def boom(*a):
    raise TimeoutError()
signal.signal(signal.SIGALRM, boom)
signal.alarm(timeout)
try:
    r = fn(inp)
    signal.alarm(0)
    put({"ok": True, "value": r, "type": type(r).__name__})
except BaseException as e:
    put({"ok": False, "error": type(e).__name__})
'''

def _py_one(art, func, case, timeout):
    d = runner_dir()
    outp = os.path.join(d, "result.json")
    try:
        subprocess.run([sys.executable, "-I", "-c", PY_CHILD, outp, art, func, str(timeout)],
                       input=json.dumps(case["input"]), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       text=True, timeout=timeout + 10, cwd=d, env=child_env())
        with open(outp) as f:
            return json.load(f)
    except (subprocess.TimeoutExpired, OSError, ValueError) as e:
        return {"ok": False, "error": "runner: " + type(e).__name__}
    finally:
        shutil.rmtree(d, ignore_errors=True)

def cmd_run_py(a):
    """Score a Python function variant: one child process per case, results through a file, not stdout."""
    cases = read_cases(a.cases)
    art = os.path.abspath(a.artifact)
    allowed = {"NoneType" if t.strip() == "None" else t.strip() for t in a.types.split(",") if t.strip()}
    with cf.ThreadPoolExecutor(a.workers) as ex:
        raw = dict(zip([str(c["id"]) for c in cases], ex.map(lambda c: _py_one(art, a.func, c, a.timeout), cases)))
    res = {}
    for c in cases:
        r = raw[str(c["id"])]
        ok = bool(r.get("ok")) and (not allowed or r["type"] in allowed) and r["value"] == c.get("expected")
        res[str(c["id"])] = 1.0 if ok else 0.0
    with open(a.out, "w") as f:
        json.dump(res, f, indent=0)
    if a.outputs:
        with open(a.outputs, "w") as f:
            json.dump(raw, f, indent=0, default=repr)
    errs = sorted({r["error"] for r in raw.values() if not r.get("ok") and r.get("error", "").startswith("load")})
    print("mean=%.3f n=%d%s" % (mean(list(res.values())), len(res), (" LOAD_ERROR " + errs[0]) if errs else ""))

PROMPT_CMD = ('claude -p --setting-sources "" --strict-mcp-config --model {model} '
              '--system-prompt-file {artifact} --tools "" --no-session-persistence '
              '--disable-slash-commands -- {input}')
NOISE = re.compile(r"^Warning: Code Mode.*$", re.M)

def _resolve_prompt_cmd(cmd_arg):
    """Resolve the run-prompt command template (--cmd > EVO_PROMPT_CMD > PROMPT_CMD)
    and verify its executable is on PATH."""
    cmd_t = cmd_arg or os.environ.get("EVO_PROMPT_CMD") or PROMPT_CMD
    try:
        tokens = shlex.split(cmd_t)
    except ValueError:
        tokens = cmd_t.split()
    binary = None
    for tok in tokens:
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tok):
            continue
        binary = tok
        break
    if not binary:
        die("empty prompt command; pass --cmd or set EVO_PROMPT_CMD")
    if shutil.which(binary) is None:
        die("prompt runner binary %r not found on PATH; pass --cmd or set EVO_PROMPT_CMD to configure your model CLI" % binary)
    return cmd_t

def parse_output(text):
    """JSON when the whole reply is JSON; else the raw text. Fences are NOT stripped: a format
    the contract forbids must reach the scorer as it was written."""
    t = NOISE.sub("", text).strip()
    try:
        return json.loads(t)
    except ValueError:
        return t

def _prompt_one(cmd_t, artifact, model, case, timeout):
    cmd = cmd_t.format(artifact=shlex.quote(artifact), model=shlex.quote(model),
                       input=shlex.quote(case["input"] if isinstance(case["input"], str) else json.dumps(case["input"], ensure_ascii=False)))
    err = None
    for _ in range(2):
        d = runner_dir()
        try:
            p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout, cwd=d, env=child_env())
            if p.returncode == 0:
                return str(case["id"]), parse_output(p.stdout), None
            err = (p.stdout + p.stderr)[-200:]
        except subprocess.TimeoutExpired:
            err = "timeout"
        finally:
            shutil.rmtree(d, ignore_errors=True)
    return str(case["id"]), None, err

def cmd_run_prompt(a):
    """Run a prompt artifact on each case: one stateless model call per case, no tools, empty cwd,
    scrubbed environment, inputs only (never 'expected')."""
    cmd_t = _resolve_prompt_cmd(a.cmd)
    cases = read_cases(a.cases)
    art = os.path.abspath(a.artifact)
    out, errs = {}, {}
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for cid, val, err in ex.map(lambda c: _prompt_one(cmd_t, art, a.model, c, a.timeout), cases):
            if err is None:
                out[cid] = val
            else:
                errs[cid] = err
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("outputs=%d failed=%d%s" % (len(out), len(errs), (" first_error=" + next(iter(errs.values()))) if errs else ""))
    sys.exit(1 if errs else 0)


# ---------- CLI ----------

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    def sp(name, fn, help_, run=True, lease=False):
        s = sub.add_parser(name, help=help_)
        if run:
            s.add_argument("--dir", required=True, help="run folder")
        if lease:
            s.add_argument("--lease", help="orchestrator lease file (or EVO_LEASE)")
        s.set_defaults(fn=fn)
        return s
    s = sp("init", cmd_init, "create a run, its sealed folder and the orchestrator lease", lease=True)
    s.add_argument("--name", required=True); s.add_argument("--kind", required=True, help="code|prompt|skill|doc|config|other")
    s.add_argument("--lambda-cost", type=float, default=0.05, help="weight of the damped cost term")
    s.add_argument("--cost-baseline", type=float, help="fixed cost baseline (default: the seed's cost)")
    s.add_argument("--cost-cap", type=float, default=2.0, help="cap of log2(1 + cost/baseline)")
    s.add_argument("--max-drop", type=float, default=0.15,
                   help="(champion - seed) on its last held-out slice minus (champion - seed) on confirm above this = OVERFIT_DROP")
    s.add_argument("--plateau", type=int, default=2); s.add_argument("--epsilon", type=float, default=0.02)
    s.add_argument("--max-gens", type=int, default=2); s.add_argument("--budget-calls", type=int, default=40)
    s.add_argument("--k", type=int, default=2); s.add_argument("--novelty", type=int, default=1)
    s.add_argument("--viability", type=float, default=0.75, help="novelty floor as a share of the top fitness when there is no seed")
    s.add_argument("--hidden-checks", help="comma list of hidden check names; declared checks must be reported for every case")
    s.add_argument("--min-hidden", type=float, default=0.8, help="minimum hidden-check pass rate")
    s.add_argument("--sealed-dir", help="where sealed sets live (default: $EVO_HOME/sealed/<run id>, outside RUN)")
    s.add_argument("--sealed-in-run", action="store_true", help="keep sealed sets in RUN/sealed (authors can read RUN)")
    s.add_argument("--lease-dir", help="where the lease file goes (default: $EVO_HOME/leases)")
    s.add_argument("--force", action="store_true")
    s = sp("split", cmd_split, "split cases into train / disjoint held-out slices / confirm, stratified, and lock them", lease=True)
    s.add_argument("--cases", required=True); s.add_argument("--train", type=int, required=True)
    s.add_argument("--confirm", type=int, help="confirm-set size (default: %d, or what --mde needs, as far as the pool allows)" % DEFAULT_CONFIRM)
    s.add_argument("--mde", type=float, help="smallest paired effect the confirm set must detect (alpha 0.05, power 0.8)")
    s.add_argument("--slices", type=int, required=True, help="disjoint held-out slices; generation G uses slice G mod S")
    s.add_argument("--per-slice", type=int, required=True)
    s.add_argument("--seed", type=int, default=7); s.add_argument("--stratify", help="case field to balance across sets")
    s.add_argument("--exclude", help="JSONL of public examples to remove from the pool by exact input match before splitting")
    s.add_argument("--auto-id", action="store_true", help="assign deterministic c001.. ids when cases lack an id field")
    s = sp("lock", cmd_lock, "lock more files (scorer, fitness.md, hidden checks) by SHA-256", lease=True)
    s.add_argument("files", nargs="+")
    sp("verify", cmd_verify, "check every lock (every other command does this too)")
    s = sp("add", cmd_add, "register a variant", lease=True)
    s.add_argument("--id", required=True); s.add_argument("--gen", type=int, required=True)
    s.add_argument("--op", required=True, choices=OPS)
    s.add_argument("--parents"); s.add_argument("--author"); s.add_argument("--genome"); s.add_argument("--artifact")
    s.add_argument("--cost", type=float); s.add_argument("--force", action="store_true")
    s.add_argument("--calls", type=int, help="agent calls this variant cost (default: 1; 0 for seed/control)")
    s = sp("score", cmd_score, "record per-case scores for a variant on a set", lease=True)
    s.add_argument("--id", required=True); s.add_argument("--set", required=True, choices=["train", "select", "confirm"])
    s.add_argument("--gen", type=int); s.add_argument("--results", required=True)
    s.add_argument("--hidden", help="JSON {case_id: {check: true|false}} for the declared hidden checks")
    s.add_argument("--outputs", help="JSON {case_id: output} for --set train only; stores failed train outputs for feedback")
    s.add_argument("--cost", type=float); s.add_argument("--calls", type=int, default=0)
    s = sp("leak", cmd_leak, "flag an artifact that quotes case inputs verbatim", lease=True)
    s.add_argument("--artifact", required=True); s.add_argument("--id"); s.add_argument("--min-len", type=int, default=12)
    s.add_argument("--allow", type=int, default=0)
    s = sp("select", cmd_select, "rank, gate (overfit, leak, hidden), pick top-k plus novelty slots", lease=True)
    s.add_argument("--gen", type=int, required=True); s.add_argument("--k", type=int); s.add_argument("--novelty", type=int)
    s.add_argument("--ceiling", type=float, default=0.95, help="warn when the top two score at least this")
    s.add_argument("--drop", help="comma list of variants the orchestrator drops without a score (logged)")
    s.add_argument("--redo", action="store_true", help="redo the last selection")
    s.add_argument("--force", action="store_true", help="rank although RUN/variants/ holds an unregistered child (logged)")
    s.add_argument("--cost-baseline", type=float, help="gen 0 only, before any child: replace a stub seed's cost baseline")
    sp("status", cmd_status, "apply the stop rules and show the state")
    s = sp("stop", cmd_stop, "stop the run (needed before confirm when no rule fired)", lease=True)
    s.add_argument("--reason")
    s = sp("declare", cmd_declare, "pre-declare the second confirm comparison (champion vs the gen-0 best)", lease=True)
    s.add_argument("--second", required=True, choices=["gen0-best"])
    s = sp("confirm", cmd_confirm, "one-shot paired comparison of champion vs seed on the sealed confirm set", lease=True)
    s.add_argument("--a", required=True); s.add_argument("--b", required=True)
    s.add_argument("--boot", type=int, default=5000); s.add_argument("--seed", type=int, default=1)
    s = sp("lineage", cmd_lineage, "write the lineage log as markdown"); s.add_argument("--out")
    s = sp("genes", cmd_genes, "write the gene pool (RUN/genes.md)"); s.add_argument("--out")
    s = sp("feedback", cmd_feedback, "print what a breeder may see about a variant (or a pair with --vs)")
    s.add_argument("--id", required=True); s.add_argument("--gen", type=int, required=True)
    s.add_argument("--vs", help="second parent id for pairwise train wins/losses and coarse behavioural diff")
    s = sp("judge-pack", cmd_judge_pack, "anonymise outputs for a blind judge", lease=True)
    s.add_argument("--set", required=True, choices=["train", "select", "confirm"]); s.add_argument("--gen", type=int)
    s.add_argument("--outputs", action="append", required=True, help="<variant id>=<outputs.json>, repeat per variant")
    s.add_argument("--scale", type=float, default=10.0); s.add_argument("--out")
    s.add_argument("--with-expected", action="store_true", help="give the judge the expected answer as a reference")
    s = sp("judge-unpack", cmd_judge_unpack, "map blind judge scores back to variants", lease=True)
    s.add_argument("--pack", required=True); s.add_argument("--scores", required=True); s.add_argument("--out-dir", required=True)
    s = sp("run-py", cmd_run_py, "score a Python function variant on case files", run=False)
    s.add_argument("--artifact", required=True); s.add_argument("--func", required=True)
    s.add_argument("--cases", action="append", required=True); s.add_argument("--out", required=True)
    s.add_argument("--timeout", type=int, default=2); s.add_argument("--types", default="")
    s.add_argument("--workers", type=int, default=4); s.add_argument("--outputs", help="also write raw outputs here")
    s = sp("run-prompt", cmd_run_prompt, "run a prompt artifact, one plain model call per case", run=False)
    s.add_argument("--artifact", required=True); s.add_argument("--cases", action="append", required=True)
    s.add_argument("--out", required=True); s.add_argument("--model", default="haiku")
    s.add_argument("--workers", type=int, default=4); s.add_argument("--timeout", type=int, default=120)
    s.add_argument("--cmd", default=None, help="template with {artifact}, {model}, {input} (default: EVO_PROMPT_CMD or claude -p)")
    a = p.parse_args()
    a.fn(a)

if __name__ == "__main__":
    main()
