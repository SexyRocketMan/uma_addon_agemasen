"""Hide the other characters for the length of a press, because every mode switch evaluates them.

**A switch costs what the file holds, not what the loop does.** Rigging a second character in a session is the case
that feels endless, and the number that moves is not the count of switches - it is what each one costs. Measured on two
chibis, both presses crossing **233** `bpy.ops.object.mode_set` calls: the first takes **2.70 s**, the second
**8.58 s**. One switch on an armature, timed directly: **20.58 ms** with the first character in the file against
**3.5-4.0 ms** with it out of the way.

**What in the file pays.** The cost is one *connected component* - an armature, the generated rig whose controls it
copies, and the mesh it deforms are evaluated together - so disabling one of them buys nothing (armature 20.69 ms, rig
21.78, mesh 20.98) and disabling all three takes the same switch to **3.95 ms**. Rigify's custom-shape widgets are not
part of it: all 220 of them disabled reads 19.75 ms, and they are left alone here. Hiding the whole first character,
widgets included, reads 3.54 ms, which is why parking a character and parking its islands is the same thing.

**What parking it buys**, same 233 calls on either side: the second press goes **8.58 s -> 2.72 s**, against a first
press of 2.70-2.77 s. The press is no longer slower for being the second one.

Every object it disables is put back exactly as it was found - an object that was already hidden stays hidden - and the
restore runs in a `finally`, because a press that raises must not leave a character invisible. `UMA_CONTROLLER_PARK=off`
runs the same press with none of it, so what it removes can be put back in one run (`docs/PERFORMANCE.md` §3.3).
"""
import os

import bpy

#: What the console line carries, so a report can say which revision of this file ran.
TAG = "parked-characters-1"

#: Set it to `0`/`off` to run the press with nothing parked.
ENV = "UMA_CONTROLLER_PARK"

#: MMR appends its metarig template under this name and reuses one that is already in the file. It is the object a press
#: generates, so it is never parked.
TEMPLATE = "MMR_Rig_relative"


def enabled():
    return os.environ.get(ENV, "on").strip().lower() not in ("0", "off", "false", "no")


def deformed_by(armature):
    """Meshes whose Armature modifier names `armature`."""
    found = []
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        for modifier in obj.modifiers:
            if getattr(modifier, "object", None) is armature:
                found.append(obj)
                break
    return found


def characters_except(subject):
    """Every character in the file but the one being rigged, as the objects a press evaluates for it.

    An armature and the mesh it deforms go together: a mesh bound to the subject as well as to another armature is
    the subject's, so it stays. Custom-shape widgets are deliberately left out - parking those 221 objects as well
    measured 4.08 s against 3.89 s without them, so they are not part of what a switch pays for.
    """
    subjects_meshes = set(obj.name for obj in deformed_by(subject))
    parked = []
    for armature in bpy.data.objects:
        if armature.type != 'ARMATURE' or armature is subject or armature.name.startswith(TEMPLATE):
            continue
        parked.append(armature)
        for mesh in deformed_by(armature):
            if mesh.name not in subjects_meshes and mesh not in parked:
                parked.append(mesh)
    return parked


class ParkedCharacters(object):
    """Disables the other characters for the length of a press and puts the flags back afterwards."""

    def __init__(self):
        self.reason = "not parked"
        self.installed = False
        self.error = None
        self.parked = 0
        self._saved = []

    # --- lifecycle ----------------------------------------------------------------------------------------
    def install(self, subject=None):
        """Park everything but `subject`'s own character. Returns True, or False with `reason` set - never raises."""
        if not enabled():
            self.reason = "%s=off" % ENV
            return False
        subject = subject or bpy.context.active_object
        if subject is None:
            self.reason = "no active object to rig"
            return False
        try:
            parked = characters_except(subject)
        except Exception as error:  # noqa: BLE001
            self.reason = "the file's armatures cannot be read (%s)" % error
            return False
        if not parked:
            self.reason = "nothing else in the file is a character"
            return False
        for obj in parked:
            self._saved.append((obj, obj.hide_viewport))
        try:
            for obj in parked:
                obj.hide_viewport = True
        except Exception as error:  # noqa: BLE001
            self.error = "%s: %s" % (type(error).__name__, error)
            self.restore()
            self.reason = "an object could not be hidden (%s)" % error
            return False
        self.parked = len(parked)
        self.installed = True
        self.reason = "parked"
        return True

    def restore(self):
        """Put every flag back, and forget what was parked."""
        for obj, previous in self._saved:
            try:
                obj.hide_viewport = previous
            except Exception as error:  # noqa: BLE001 - a deleted object must not take the press down
                self.error = "%s: %s" % (type(error).__name__, error)
        self._saved = []
        self.installed = False
        return self.report()

    def uninstall(self):
        return self.restore()

    def __enter__(self):
        self.install()
        return self

    def __exit__(self, *_exception):
        self.restore()
        return False

    # --- reporting ----------------------------------------------------------------------------------------
    def report(self):
        return {"parked": self.parked, "reason": self.reason, "error": self.error}

    def describe(self):
        """One line for the console and the run's trace, written after the press so the count is final."""
        if self.reason != "parked":
            return "%s: nothing parked (%s)" % (TAG, self.reason)
        return ("%s: %d object(s) of the other character(s) parked for the press%s"
                % (TAG, self.parked, " [%s]" % self.error if self.error else ""))
