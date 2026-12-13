"""Time the operator boundaries of one rig press, per caller, so a change to one of them can be measured.

    UMA_CONTROLLER_PROBE=1 blender --background --factory-startup --python Tools/verify_controller.py -- <model.pmx>

A rig press waits almost entirely inside `bpy.ops.object.mode_set`, and the number that matters is not how many
switches there are but how much dependency-graph work each one flushes: a switch to the mode an object is already in
costs 0.03 ms in a settled file and ~12 ms when a bone or constraint was tagged since the previous call. So the money
is per *boundary*, whichever caller crossed it, and a site that spends it can only be found by timing every caller
(`docs/PERFORMANCE.md` §3.3 has the run this was written for).

This wraps `bpy.ops.object.mode_set` for the length of a press and reports one row per `file:line in function`: the
calls, the seconds inside them, the median and the worst, and how many asked for the mode the object already had -
which is the row that says whether a site is switching modes or only flushing.

Nothing here can change a result: the call is forwarded and its return value passed back. It is inert unless
`UMA_CONTROLLER_PROBE=1`, and a build whose `bpy.ops` cannot be wrapped is reported and left alone.

**Which path, and which wrapper wins.** A rig press reaches `uma.mmr_rig` two ways: straight from a script or gate
(`mmr-only`), or through `uma.rigify_chains`, which installs `RigifyCopyBatch.Batcher` over `bpy.ops.object.mode_set`
first (`with-batcher`). Whoever installs last is outermost, and this one installs first inside `MMRRig.execute`, so it
sits **above** the batcher: the batcher's flush runs inside the call this times, and every rigify copy switch the
batcher collapses is one this probe never sees. `RigifySwitchBatch` then installs inside this probe, so the switches it
drops are invisible here in the same way and the table reports what the press really crosses. The two paths are not
comparable and `describe()` says which one it timed, so a number lifted out of a run carries the path it describes. A
further wrapper added later must go above this one, or its own calls vanish from both tables.
"""
import contextlib
import os
import sys
import time
import types

import bpy

#: The one variable that turns a measurement on. A rig press is slow enough that a probe must never be an accident.
ENV = "UMA_CONTROLLER_PROBE"

#: What every line this prints starts with, so a gate can pick them out of a run's own console noise.
PREFIX = "[uma_addon] controller probe:"

#: Enough samples to place a median in a press with a few hundred boundaries, and no more.
SAMPLES = 4096


def enabled():
    return os.environ.get(ENV) == "1"


def _site():
    """`file:line in function` of the caller, skipping the proxies that sit between this and the real caller.

    `RigifyCopyBatch` installs its own `bpy.ops` proxy inside this window, so a press would attribute every call to
    the batcher and the table would say nothing. `RigifySwitchBatch` sits there too and forwards the calls it keeps.
    """
    frame = sys._getframe(2)
    while frame is not None:
        name = os.path.basename(frame.f_code.co_filename).lower()
        if name not in ("modeprobe.py", "rigifycopybatch.py", "rigifyswitchbatch.py"):
            return "%s:%d in %s" % (name, frame.f_lineno, frame.f_code.co_name)
        frame = frame.f_back
    return "<unknown>"


class _Timed(object):
    """One `bpy.ops.<module>.<operator>`: forwards everything and records what the call cost."""

    def __init__(self, real, probe):
        self._real = real
        self._probe = probe

    def __call__(self, *args, **kwargs):
        wanted = str(kwargs.get("mode", args[0] if args else "?"))
        active = bpy.context.active_object
        already = active is not None and getattr(active, "mode", None) == wanted
        site = _site()
        began = time.perf_counter()
        try:
            return self._real(*args, **kwargs)
        finally:
            self._probe.record(site, time.perf_counter() - began, already)

    def __getattr__(self, name):
        return getattr(self._real, name)


class _Module(object):
    def __init__(self, real, operator_name, probe):
        self._real = real
        self._operator_name = operator_name
        self._probe = probe

    def __getattr__(self, name):
        target = getattr(self._real, name)
        if name == self._operator_name:
            return _Timed(target, self._probe)
        return target

    def __dir__(self):
        return dir(self._real)


class _Ops(object):
    def __init__(self, real, module_name, operator_name, probe):
        self._real = real
        self._module_name = module_name
        self._operator_name = operator_name
        self._probe = probe

    def __getattr__(self, name):
        target = getattr(self._real, name)
        if name == self._module_name:
            return _Module(target, self._operator_name, self._probe)
        return target

    def __dir__(self):
        return dir(self._real)


class ModeProbe(object):
    """The measurement of one press. `watching()` is the front door; the rest is bookkeeping."""

    MODULE = "object"
    OPERATOR = "mode_set"

    def __init__(self):
        self.sites = {}
        self.calls = 0
        self.seconds = 0.0
        self.reason = "not installed"
        self.installed = False
        self.path = "unknown"
        self._original = None
        self._began = None
        self._wall = 0.0

    @staticmethod
    def watching():
        """A `with` block: a probe when `UMA_CONTROLLER_PROBE=1`, and a no-op that yields nothing otherwise."""
        return ModeProbe() if enabled() else contextlib.nullcontext()

    # --- lifecycle ----------------------------------------------------------------------------------------
    def install(self):
        """Wrap the one operator. Returns True, or False with `reason` set - it never raises into a rig press."""
        try:
            real = bpy.ops
            if not hasattr(getattr(real, self.MODULE), self.OPERATOR):
                self.reason = "bpy.ops.%s.%s is not there to time" % (self.MODULE, self.OPERATOR)
                return False
            setattr(bpy, "ops", _Ops(real, self.MODULE, self.OPERATOR, self))
            if getattr(bpy, "ops", None) is real:
                self.reason = "setting bpy.ops had no effect in this build"
                return False
        except Exception as error:  # noqa: BLE001 - a probe must not be able to fail a run
            self.reason = "bpy.ops cannot be wrapped in this build (%s)" % error
            return False
        self._original = real
        # `bpy.ops` is a module until something replaces it. Anything else underneath means another wrapper got
        # there first, and the only one that does in this pipeline is the batcher.
        self.path = "mmr-only" if isinstance(real, types.ModuleType) else "with-batcher"
        self._began = time.perf_counter()
        self.installed = True
        self.reason = "installed"
        return True

    def uninstall(self):
        if self._began is not None:
            self._wall = time.perf_counter() - self._began
        if self._original is not None:
            try:
                setattr(bpy, "ops", self._original)
            except Exception as error:  # noqa: BLE001
                self.reason = "%s: %s" % (type(error).__name__, error)
            self._original = None
        self.installed = False

    def __enter__(self):
        self.install()
        return self

    def __exit__(self, *_exception):
        self.uninstall()
        return False

    # --- the numbers --------------------------------------------------------------------------------------
    def record(self, site, seconds, already):
        """One operator call. `already` is the mode the active object was in before it."""
        row = self.sites.get(site)
        if row is None:
            row = self.sites[site] = {"calls": 0, "seconds": 0.0, "worst": 0.0, "already": 0,
                                      "already_seconds": 0.0, "samples": []}
        row["calls"] += 1
        row["seconds"] += seconds
        row["worst"] = max(row["worst"], seconds)
        if already:
            row["already"] += 1
            row["already_seconds"] += seconds
        if len(row["samples"]) < SAMPLES:
            row["samples"].append(seconds)
        self.calls += 1
        self.seconds += seconds

    def rows(self):
        """The sites, dearest first, as dicts a caller can also judge."""
        out = []
        for site, row in sorted(self.sites.items(), key=lambda item: -item[1]["seconds"]):
            samples = sorted(row["samples"]) or [0.0]
            out.append({"site": site, "calls": row["calls"], "seconds": round(row["seconds"], 4),
                        "median_ms": round(samples[len(samples) // 2] * 1000.0, 3),
                        "max_ms": round(row["worst"] * 1000.0, 3),
                        "already": row["already"],
                        "already_seconds": round(row["already_seconds"], 4)})
        return out

    def describe(self):
        """The block printed after the press: one summary line, one column header, one row per site."""
        if not self.installed and self.reason != "installed":
            return ["%s skipped (%s)" % (PREFIX, self.reason)]
        share = (100.0 * self.seconds / self._wall) if self._wall else 0.0
        already = sum(row["already"] for row in self.sites.values())
        # The path leads, because a table from one path cannot be compared with a table from the other and the two
        # differ by rigify's 408 copy switches.
        lines = ["%s path=%s %d call(s), %.2f s inside them of %.2f s (%.0f%%), %d already in the requested mode"
                 % (PREFIX, self.path, self.calls, self.seconds, self._wall, share, already),
                 "%s site | calls | seconds | median_ms | max_ms | already | seconds_in_those" % PREFIX]
        for row in self.rows():
            lines.append("%s %s | %d | %.3f | %.2f | %.2f | %d | %.3f"
                         % (PREFIX, row["site"], row["calls"], row["seconds"], row["median_ms"],
                            row["max_ms"], row["already"], row["already_seconds"]))
        return lines
