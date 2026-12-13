"""Skip the mode switches rigify crosses once per face constraint, in the one pass that makes them.

**The site.** `rigify/rigs/faces/super_face.py`'s `Rig.make_constraints` opens with
`bpy.ops.object.mode_set(mode='OBJECT')`, and `Rig.constraints` calls it once per face constraint - 172 times on the
reference full-size model. **171 of the 172 ask for the mode the object already holds**, and they cost 2.02 s of a
9.08 s press between them (`UMA_CONTROLLER_PROBE=1`, Blender 5.3, the `mmr-only` path).

**Why a redundant switch is not free.** A `mode_set` asking for the mode an object is already in costs 0.03 ms in a
settled file and ~12 ms once a bone or constraint has been tagged since the previous call, because every operator call
flushes the dependency graph. The loop tags a constraint and then pays for an evaluation it never reads.

**How.** A wrapper around `Rig.constraints` - the one method holding all 172 call sites - puts a filter over `bpy.ops`
for the length of that pass. The filter drops a `mode_set` that asks for the mode the active object already has and
returns what that operator returns; every other call is forwarded untouched. The wrapper counts what it dropped and
what it left, and takes `bpy.ops` back out in a `finally`, so the price of a refused proxy is rigify's own switches.

**Why the filter is not installed for the whole press.** `RigifyCopyBatch.Batcher` uses `mode_set` as its only
session-boundary signal - it copies the properties it queued when the object leaves an edit session - so a filter over
the whole press would stop it batching, silently. The window keeps the transition that signal needs: the pass opens with
the `parent_bones` edit session still open, so its first call is EDIT -> OBJECT and is not redundant, and it passes.

**Measured**, Blender 5.3, `UMA_CONTROLLER_PROBE=1`, on both press paths: the full-size reference model goes from 875
mode switches to **704** and the chibi's button press from 382 to **211** - the site itself from 172 calls in 2.04 s to
**1 call, 1 left to switch**. The rig is unchanged where it counts: **none of its 3081 hashed facts differs**, though two
raw values move - one bone's solved basis component by 1e-5 (0.0006 of a degree) and one tail coordinate's residual
across zero below the fifth decimal. Each configuration repeats byte-identically, so that is what dropping the flushes
does rather than run noise, and `Tools/verify_controller.py` (`AXIS_DECIMALS`) is where the line between "another rig"
and "the same rig rounded" is drawn.

`UMA_CONTROLLER_SWITCHES=off` is the same press with the filter out, so the boundaries it removes can be put back in one
run (`docs/PERFORMANCE.md` §3.3).
"""
import importlib
import os

import bpy

#: What the console line carries, so a report can say which revision of this file ran.
TAG = "switch-batch-1"

#: Set it to `0`/`off` to run the press without the filter.
ENV = "UMA_CONTROLLER_SWITCHES"

#: The pass that holds every call site. rigify imports rig types lazily, so this module is imported here rather than
#: assumed to be loaded.
MODULE = "rigify.rigs.faces.super_face"
OWNER = "Rig"
METHOD = "constraints"


def enabled():
    return os.environ.get(ENV, "on").strip().lower() not in ("0", "off", "false", "no")


class _Call(object):
    """One `bpy.ops.object.mode_set`: dropped when it asks for the mode its object is already in, else forwarded."""

    def __init__(self, real, counter):
        self._real = real
        self._counter = counter

    def __call__(self, *args, **kwargs):
        wanted = kwargs.get("mode", args[0] if args else None)
        active = bpy.context.active_object
        if wanted and active is not None and getattr(active, "mode", None) == wanted:
            self._counter["dropped"] += 1
            return {'FINISHED'}
        self._counter["kept"] += 1
        return self._real(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._real, name)


class _Met(object):
    """`bpy.ops.object`, with `mode_set` filtered."""

    def __init__(self, real, counter):
        self._real = real
        self._counter = counter

    def __getattr__(self, name):
        target = getattr(self._real, name)
        if name == "mode_set":
            return _Call(target, self._counter)
        return target

    def __dir__(self):
        return dir(self._real)


class _Ops(object):
    """`bpy.ops`, with one module's one operator filtered; everything else is handed straight through."""

    def __init__(self, real, counter):
        self._real = real
        self._counter = counter

    def __getattr__(self, name):
        target = getattr(self._real, name)
        if name == "object":
            return _Met(target, self._counter)
        return target

    def __dir__(self):
        return dir(self._real)


class SwitchBatcher(object):
    """Patches one rigify method for the length of a press and puts it back afterwards.

    Usage is a `with` block. `install()` returns False with a reason instead of raising when rigify is not the rigify
    this was written against, and the press then runs rigify's own code - a performance patch must never fail a run.
    """

    def __init__(self):
        self.reason = "not installed"
        self.installed = False
        self.error = None
        self.dropped = 0
        self.kept = 0
        self._counter = {"dropped": 0, "kept": 0}
        self._owner = None
        self._original = None

    # --- lifecycle ----------------------------------------------------------------------------------------
    def install(self):
        """Replace `Rig.constraints`. Returns True on success, False with `reason` set otherwise."""
        if not enabled():
            self.reason = "%s=0" % ENV
            return False
        try:
            module = importlib.import_module(MODULE)
        except Exception as error:  # noqa: BLE001
            self.reason = "rigify's %s is not importable (%s)" % (MODULE, error)
            return False
        owner = getattr(module, OWNER, None)
        original = getattr(owner, METHOD, None) if owner is not None else None
        if not callable(original):
            self.reason = ("this rigify has no %s.%s.%s - it is not the implementation this was written against"
                           % (MODULE, OWNER, METHOD))
            return False
        self._owner = owner
        self._original = original
        try:
            setattr(owner, METHOD, self._make_patched())
        except Exception as error:  # noqa: BLE001
            self.reason = "%s.%s cannot be replaced (%s)" % (OWNER, METHOD, error)
            self._owner = self._original = None
            return False
        self.installed = True
        self.reason = "installed"
        return True

    def uninstall(self):
        """Put the method back, whatever happened inside it."""
        if self._owner is not None and self._original is not None:
            try:
                setattr(self._owner, METHOD, self._original)
            except Exception as error:  # noqa: BLE001
                self.error = "%s: %s" % (type(error).__name__, error)
        self._owner = self._original = None
        self.installed = False
        return self.report()

    def __enter__(self):
        self.install()
        return self

    def __exit__(self, *_exception):
        self.uninstall()
        return False

    # --- the patch itself ---------------------------------------------------------------------------------
    def _make_patched(self):
        original = self._original
        counter = self._counter

        def patched(rig, *args, **kwargs):
            """`Rig.constraints`, with redundant mode switches dropped for the length of the pass.

            The filter wraps whatever `bpy.ops` is at the time, so a wrapper installed over this one stays outside it and
            never sees a call that was dropped - the same reason the probe's table loses the site entirely.
            """
            outer = bpy.ops
            try:
                setattr(bpy, "ops", _Ops(outer, counter))
                if getattr(bpy, "ops", None) is outer:
                    # Refused: rigify's own switches run instead, which is slower and never different.
                    self.error = "bpy.ops cannot be wrapped in this build"
                return original(rig, *args, **kwargs)
            finally:
                try:
                    setattr(bpy, "ops", outer)
                except Exception as error:  # noqa: BLE001
                    self.error = "%s: %s" % (type(error).__name__, error)
                self.dropped = counter["dropped"]
                self.kept = counter["kept"]

        return patched

    # --- reporting ----------------------------------------------------------------------------------------
    def report(self):
        return {"installed": self.installed, "reason": self.reason, "dropped": self.dropped, "kept": self.kept,
                "error": self.error}

    def describe(self):
        """One line for the console and the run's trace.

        `reason` is what it is set to at install time, because `installed` goes back to False when the press ends and a
        line written afterwards would otherwise report every successful press as skipped.
        """
        counts = self.report()
        if self.reason != "installed":
            return "%s: skipped (%s)" % (TAG, counts["reason"])
        if not counts["dropped"] and not counts["kept"]:
            return "%s: no switch crossed in the pass it watches" % TAG
        return ("%s: %d mode switch(es) dropped as redundant, %d left to switch%s"
                % (TAG, counts["dropped"], counts["kept"],
                   " [%s]" % counts["error"] if counts["error"] else ""))
