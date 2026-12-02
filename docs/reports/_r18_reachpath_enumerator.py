"""F4-B2-B1 R18 reach-path enumerator (read-only; the ONLY source of Appendix A).

Run from the repository root:
    python -I docs/reports/_r18_reachpath_enumerator.py

Model
=====
A *door* is one way a logger line can be reached:

    door d = (entry E, call chain E -> f1 -> ... -> fn, pre-log calls inside fn)

  * E is a public method (not ``_*``, not ``__init__``): 21 of them.
  * each hop is a direct ``self.<method>(...)`` call;
  * no method appears twice on a chain (acyclic);
  * ``pre`` = the calls inside fn that begin BEFORE the logger line, in source
    order; these execute before the line does. ``pre`` only matters for the
    edge-free chains, where it decides whether the frame itself took the lock
    before the line (rule A2).

Metrics
=======
  M1  in-lock edge reach:
        a chain of length >= 1 carrying at least one hop whose call site is
        lexically inside the caller's ``with self._lock`` block.
        CONTEXT metric: the migration scope (P0-2 says it must NOT be read
        as "lock held when the line executes").

  M2  lock held at execution (OFFICIAL, D-R18-3):
        a door where the lock is held when the logger line executes, by:
          A1  the line is lexically inside its own frame's ``with``;
          A2  the frame's own ``with`` block opened before the line on an
              earlier statement (entry-local door, chain length 0);
          B   some hop on the chain is an in-lock call edge (dynamic extent
              argument, doc prop P-1).

Tiers printed
=============
  S0 file size        S1 entry set       S2 all 16 logger lines
  S3 TLS = 7          S3b XFS = 3        S4 in-scope = 10
  S5 doors raw/uniq   S6 M1              S6b M2 total
  S7 M2 by line       S7b M2 by rule     S8 every M2 chain
  S9 non-holding chains (why they are not M2)
  S10 count cross-check   S11 door census per entry
"""
import ast
from pathlib import Path

PATH = Path("app/projects/command_runs/service.py")
SRC = PATH.read_text(encoding="utf-8")
TREE = ast.parse(SRC)
CLS = next(n for n in TREE.body
           if isinstance(n, ast.ClassDef) and n.name == "CommandRunService")
METHODS = {f.name: f for f in CLS.body if isinstance(f, ast.FunctionDef)}
PUBLIC = sorted(n for n in METHODS if not n.startswith("_") and n != "__init__")
LOG_ATTRS = {"debug", "info", "warning", "warn", "error", "exception", "critical"}


def _self_call(node):
    f = node.func
    return (isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name)
            and f.value.id == "self" and f.attr in METHODS)


def _logger_call(node):
    f = node.func
    return (isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name)
            and f.value.id == "logger" and f.attr in LOG_ATTRS)


def frame_table(name):
    """Source-ordered execution events of one frame, nested defs skipped."""
    ev = []

    def walk(node, depth):
        if isinstance(node, ast.With):
            ev.append(("open", node.lineno, depth))
            for c in ast.iter_child_nodes(node):
                walk(c, depth + 1)
            ev.append(("close", node.end_lineno, depth))
            return
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.AsyncFunctionDef, ast.Lambda)):
            return
        if isinstance(node, ast.Call):
            if _self_call(node):
                ev.append(("call", node.lineno, depth, node.func.attr))
            if _logger_call(node):
                ev.append(("log", node.lineno, depth, None))
        for c in ast.iter_child_nodes(node):
            walk(c, depth)

    for c in ast.iter_child_nodes(METHODS[name]):
        walk(c, 0)
    return ev


EV = {n: frame_table(n) for n, f in METHODS.items()}
LOGS = sorted((e[1], n) for n, evs in EV.items() for e in evs if e[0] == "log")
LOG_LINE_DEPTH = {e[1]: e[2] for evs in EV.values() for e in evs
                  if e[0] == "log"}

TLS = sorted(ln for ln, _ in LOGS if LOG_LINE_DEPTH[ln] > 0)


def doors_of(entry, chain, out):
    """Emit every door starting at the given frame."""
    caller = chain[-1][0] if chain else entry
    evs = EV[caller]
    pre = []                      # (callee, call_line, edge_in_lock)
    for e in evs:
        if e[0] == "call":
            pre.append((e[3], e[1], e[2] > 0))
        elif e[0] == "log":
            out.append((entry, caller, e[1], tuple(chain), tuple(pre), e[2]))
    # expand
    for (callee, cl, inlock) in pre:
        if callee in METHODS and callee != caller \
                and callee not in {t[0] for t in chain}:
            doors_of(entry, chain + ((callee, cl, inlock),), out)


RAW = []
for entry in PUBLIC:
    doors_of(entry, (), RAW)

seen, DOORS = set(), []
for d in RAW:
    key = (d[0], d[2], d[3], tuple(x for x in d[4]))
    if key not in seen:
        seen.add(key)
        DOORS.append(d)


def in_lock_edge(d):
    return any(hop[2] for hop in d[3])


M1 = [d for d in DOORS if d[3] and in_lock_edge(d)]


def rule_of(d):
    entry, caller, ln, chain, pre, depth = d
    if depth > 0:
        return "A1"
    if chain and in_lock_edge(d):
        return "B"
    if not chain:
        # entry-local door: did the frame open its with before the line?
        opened = False
        for e in EV[caller]:
            if e[0] == "open" and e[1] < ln:
                opened = True
            if e[0] == "close" and e[1] < ln:
                opened = False
            if e[0] == "log" and e[1] == ln:
                return "A2" if (opened or depth > 0) else None
        return None
    return None


RULE = {id(d): rule_of(d) for d in DOORS}
M2 = [d for d in DOORS if RULE[id(d)] is not None]


def fmt(d):
    entry, caller, ln, chain, pre, depth = d
    names = [entry] + [h[0] for h in chain]
    hops = " -> ".join(
        "%s%s" % (n, "" if i == 0 else ":%d" % chain[i - 1][1])
        for i, n in enumerate(names))
    return "%s => :%d" % (hops, ln)


XFS = sorted({d[2] for d in M2 if d[5] == 0})
IN_SCOPE = sorted(set(TLS) | set(XFS))
HOLDING = sorted({d[2] for d in M2})

print("S0  file                     = %s (%d lines)" % (PATH, len(SRC.splitlines())))
print("S1  methods / public entries = %d / %d" % (len(METHODS), len(PUBLIC)))
print("S1a entries                  = %s" % PUBLIC)
print("S2  ALL logger lines         = %d" % len(LOGS))
for ln, n in LOGS:
    print("     :%-4d %-34s depth=%d" % (ln, n, LOG_LINE_DEPTH[ln]))
print("S3  TLS  (lock-site)         = %d  -> %s" % (len(TLS), TLS))
print("S3b XFS  (cross-frame)       = %d  -> %s" % (len(XFS), XFS))
print("S4  in scope TLS|XFS         = %d  -> %s" % (len(IN_SCOPE), IN_SCOPE))
print("S5  doors raw / uniq         = %d / %d" % (len(RAW), len(DOORS)))
print("S6  M1  in-lock edge reach   = %d" % len(M1))
print("S6b M2  held at execution    = %d" % len(M2))
print("S7  M2 by logger line")
for ln in sorted({d[2] for d in M2}):
    rows = [d for d in M2 if d[2] == ln]
    print("     :%-4d n=%d rules=%s" % (ln, len(rows),
          sorted({RULE[id(d)] for d in rows})))
print("S7b M2 by rule               = %s"
      % {r: sum(1 for d in M2 if RULE[id(d)] == r) for r in ("A1", "A2", "B")})
print("S8  M2 chains")
for d in sorted(M2, key=lambda d: (d[2], d[0], d[3])):
    print("     %-64s [%s]" % (fmt(d), RULE[id(d)]))
print("S9  in-scope lines with M2 = 0 and why")
for ln in IN_SCOPE:
    if ln in HOLDING:
        continue
    why = ["depth=%d" % LOG_LINE_DEPTH[ln],
           "chains=%s" % sorted(fmt(d) for d in DOORS if d[2] == ln)]
    print("     :%-4d %s" % (ln, "; ".join(why)))
print("S10 count cross-check")
print("     lines with logger call        = %d" % len(LOGS))
print("     of which inside a with        = %d (TLS)" % len(TLS))
print("     of which lock-free helper     = %d (XFS)"
      % len([ln for ln, _ in LOGS if ln not in TLS and ln in XFS]))
print("     of which out of scope         = %d"
      % len([ln for ln, _ in LOGS if ln not in TLS and ln not in XFS]))
print("     TLS + XFS + out of scope      = %d"
      % (len(TLS) + len(XFS)
         + len([ln for ln, _ in LOGS if ln not in TLS and ln not in XFS])))
print("     holding lines = %d" % len(HOLDING))
print("     longest held chain (hops)     = %d"
      % max(len(d[3]) for d in M2))
print("     M2 total = sum by line        = %d  (M2 list %d)"
      % (sum(1 for d in M2 if d[2] in HOLDING), len(M2)))
print("S11 door census per entry")
for entry in PUBLIC:
    hs = sorted({d[2] for d in DOORS if d[0] == entry})
    if hs:
        print("     %-20s -> %s" % (entry, hs))

# ---- machine-checkable assertions (drift in service.py must fail loudly) ----
assert len(LOGS) == 16, len(LOGS)
assert len(TLS) == 7, len(TLS)
assert len(XFS) == 3, len(XFS)
assert len(IN_SCOPE) == 10, len(IN_SCOPE)
assert len(DOORS) == 24, len(DOORS)
assert len(M1) == 7, len(M1)
assert len(M2) == 15, len(M2)
assert {r: sum(1 for d in M2 if RULE[id(d)] == r) for r in ("A1", "A2", "B")} \
    == {"A1": 10, "A2": 0, "B": 5}, "rule split drifted"
assert len(HOLDING) == 10, len(HOLDING)
assert len({d[0] for d in M2}) == 6, {d[0] for d in M2}
print("ASSERTIONS OK")
