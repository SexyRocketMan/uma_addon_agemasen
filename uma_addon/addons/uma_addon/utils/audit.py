"""A run's own account of itself: timestamps, one tag per step, a verdict per check, and a rollback.

Why this exists
---------------
A user's report arrives as console text, and the console of a failed run is the least informative thing
about it: a dozen `print`s from four modules, no times, no way to tell which step produced which line, and
nothing at all when a step decided not to act. This module gives every step a **tag** (`[Shading]`,
`[Normal Transfer]`, `[Advanced morphs]`, `[Refine Structure]`, ...), stamps every line with the time, and
records a **verdict per step** so the report can say "Shading finished, then the normal transfer failed and
was rolled back" instead of nothing.

What the user sends back
------------------------
`write_report()` writes one text file beside the .blend (`<name>_uma_run.txt`) holding the same lines plus
the per-step summary and the failure's traceback. The console gets the same lines as they happen, prefixed
with the stamp and the tag, so a screenshot or a copied console is usable too:

    12:04:31.512 [Shading]         starting: 1 material to wrap, shader 'umashader-0.2.6'
    12:04:31.512 [Shading]         check PASS  manifest loaded - 30 rows
    12:04:34.004 [Shading]         check FAIL  every part wrapped - 11 of 12 (mask_mouth: no base image)
    12:04:34.004 [Shading]         rolled back 4 datablocks; 11 materials keep their new nodes (see the note)

Rollback
--------
A step that raises is undone by **removing what it created** - objects, meshes, materials, node groups,
collections, images, actions, armatures that did not exist when it started - and the report says what that
did *not* cover. Edits to pre-existing datablocks (a material's node tree, an object's modifiers) cannot be
reverted from here; Blender's undo stack would revert them, so a step also pushes an undo step when the
session has a window to push it (an interactive Blender), and the report records which of the two happened.
`Revert` is deliberately not silent: a step that fails says so loudly and leaves the scene in a state it
describes, rather than half-applied and quiet.
"""

import time
import traceback

import bpy

#: datablock collections a step can create, in the order they are removed on a rollback (children first)
KINDS = ("objects", "meshes", "materials", "node_groups", "collections", "images", "actions", "armatures")

#: every line this session has emitted, in order
LINES = []

#: the steps this session has run, in order
STEPS = []

_session_start = time.time()


def _stamp():
    now = time.time()
    return time.strftime("%H:%M:%S", time.localtime(now)) + (".%03d" % (int(now * 1000) % 1000))


def _emit(tag, text, level="INFO"):
    line = "%s [%s] %s" % (_stamp(), tag, text)
    LINES.append(line)
    if level == "WARN":
        LINES[-1] = line
    try:
        print(line)
    except Exception:            # noqa: BLE001 - a closed console must not break a run
        pass
    return line


def log(tag, text, *args):
    """`[tag] text`, stamped. `args` are applied with `%` when given."""
    if args:
        try:
            text = text % args
        except TypeError:
            text = "%s %s" % (text, args)
    return _emit(tag, text)


def warn(tag, text, *args):
    if args:
        try:
            text = text % args
        except TypeError:
            text = "%s %s" % (text, args)
    return _emit(tag, "WARNING  " + text, "WARN")


def check(tag, label, ok, detail=""):
    """Record a check that has to pass, and log PASS/FAIL. Returns `ok`."""
    line = "check %s  %s%s" % ("PASS" if ok else "FAIL", label, (" - " + detail) if detail else "")
    _emit(tag, line)
    record = current(tag)
    if record is not None:
        record.checks.append((bool(ok), label, detail))
    return bool(ok)


def current(tag=None):
    """The step still running, whose tag matches - what a check inside a step attaches itself to."""
    for record in reversed(STEPS):
        if record.status != "running":
            continue
        if tag is None or record.tag == tag:
            return record
    return None


def note(tag, text, *args):
    return log(tag, "note: " + (text if not args else (text % args if "%" in text else "%s %s" % (text, args))))



def error(tag, exc=None, text=None):
    """Log a failure, with its traceback when there is an exception."""
    if text:
        _emit(tag, "ERROR  " + text, "WARN")
    if exc is not None:
        for chunk in traceback.format_exception(type(exc), exc, exc.__traceback__):
            for line in chunk.rstrip("\n").split("\n"):
                _emit(tag, "    " + line, "WARN")


def _snapshot():
    """The names of every datablock a step could create, by collection."""
    snapshot = {}
    for kind in KINDS:
        collection = getattr(bpy.data, kind, None)
        if collection is None:
            continue
        snapshot[kind] = set(block.name for block in collection)
    return snapshot


class Step:
    """One step of a pipeline run: its tag, its checks, what it created, and whether it failed."""

    def __init__(self, tag, target=None):
        self.tag = tag
        self.target = target
        self.checks = []
        self.status = "running"
        self.started = time.time()
        self.finished = None
        self.failure = None
        self.created = {}
        self.removed = {}
        self.undo_pushed = False
        self.notes = []
        self._snapshot = _snapshot()

    # ---- inside the step ---------------------------------------------------------------------------
    def log(self, text, *args):
        return log(self.tag, text, *args)

    def warn(self, text, *args):
        return warn(self.tag, text, *args)

    def check(self, label, ok, detail=""):
        return check(self.tag, label, ok, detail)

    def note(self, text, *args):
        message = ("%s %s" % (text, args)) if args else text
        self.notes.append(message)
        return self.log("note: " + message)

    def undo_push(self, context=None):
        """Ask Blender for an undo step, so an interactive failure reverts in-place edits too."""
        try:
            result = bpy.ops.ed.undo_push(message=self.tag)
            self.undo_pushed = "FINISHED" in result
        except Exception:          # noqa: BLE001 - a background session may have no window to push one
            self.undo_pushed = False
        if not self.undo_pushed:
            self.notes.append("no undo step could be pushed, so in-place edits survive a rollback")
        return self.undo_pushed

    # ---- closing -----------------------------------------------------------------------------------
    def _new_names(self):
        now = _snapshot()
        created = {kind: sorted(now.get(kind, set()) - self._snapshot.get(kind, set())) for kind in now}
        return {kind: names for kind, names in created.items() if names}

    def _rollback(self):
        created = self._new_names()
        removed = {}
        for kind in KINDS:
            names = created.get(kind, [])
            if not names:
                continue
            collection = getattr(bpy.data, kind, None)
            gone = []
            for name in names:
                block = collection.get(name) if collection is not None else None
                if block is None:
                    continue
                try:
                    if kind == "objects":
                        bpy.data.objects.remove(block, do_unlink=True)
                    else:
                        collection.remove(block)
                    gone.append(name)
                except Exception as exc:   # noqa: BLE001 - a block still in use cannot go; say so
                    self.log("could not remove %s %r: %s" % (kind[:-1], name, exc))
            if gone:
                removed[kind] = gone
        self.created = created
        self.removed = removed
        return created, removed

    def finish(self, status="ok"):
        self.finished = time.time()
        self.status = status
        return self

    @property
    def seconds(self):
        return (self.finished or time.time()) - self.started

    @property
    def failures(self):
        return [entry for entry in self.checks if not entry[0]]


class step:
    """`with step("Shading", target=obj) as s:` - start, close, and roll back if the body raises.

    The body's exception is not swallowed: it is logged with its traceback, the step is marked FAILED, its
    created datablocks are removed, and the exception is re-raised so the operator's own handler sees it.
    """

    def __init__(self, tag, target=None):
        self.tag = tag
        self.target = target
        self.record = Step(tag, target=target)

    def __enter__(self):
        target = ""
        if self.target is not None:
            target = " on %r" % (getattr(self.target, "name", self.target),)
        log(self.tag, "starting%s" % target)
        STEPS.append(self.record)
        self.record.undo_push()
        return self.record

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            failures = self.record.failures
            self.record.finish("ok" if not failures else "checks failed")
            if failures:
                warn(self.tag, "finished with %d failed check(s)" % len(failures))
            else:
                log(self.tag, "finished in %.2f s" % self.record.seconds)
            return False

        error(self.tag, exc)
        created, removed = self.record._rollback()
        self.record.failure = "%s: %s" % (exc_type.__name__, exc)
        self.record.finish("failed")
        if removed:
            warn(self.tag, "rolled back: %s" %
                 ", ".join("%d %s" % (len(names), kind) for kind, names in removed.items()))
        else:
            warn(self.tag, "rolled back: nothing to remove (this step created no datablocks)")
        if self.record.undo_pushed:
            warn(self.tag, "an undo step was pushed, so Ctrl+Z also reverts this step's edits in place")
        warn(self.tag, "FAILED in %.2f s - %s" % (self.record.seconds, self.record.failure))
        return False       # the caller decides; the traceback is already in the log


# ---- the report --------------------------------------------------------------------------------------
def begin(tag, target=None):
    """Open a step without a `with` block, for an operator that cannot be wrapped (a re-entrant body, or a
    step that is explicitly not reversible and therefore has nothing to roll back). Close it with `end`."""
    record = Step(tag, target=target)
    log(tag, "starting" + ("" if target is None else " on %r" % (getattr(target, "name", target),)))
    STEPS.append(record)
    return record


def end(record, status="ok"):
    """Close a step opened with `begin`, and log its verdict."""
    if record is None:
        return None
    if status == "ok" and record.failures:
        status = "checks failed"
    record.finish(status)
    if record.failures:
        warn(record.tag, "finished with %d failed check(s)" % len(record.failures))
    else:
        log(record.tag, "finished in %.2f s" % record.seconds)
    return record


def summary_lines():
    """The per-step summary a report leads with."""
    if not STEPS:
        return ["  (no steps recorded this session)"]
    out = []
    width = max(len(s.tag) for s in STEPS)
    for record in STEPS:
        state = {"ok": "ok", "checks failed": "CHECKS FAILED", "failed": "FAILED",
                 "running": "still running"}.get(record.status, record.status)
        detail = []
        if record.checks:
            passed = len([c for c in record.checks if c[0]])
            detail.append("%d/%d checks" % (passed, len(record.checks)))
        if record.removed:
            detail.append("rolled back %d datablock(s)" % sum(len(v) for v in record.removed.values()))
        out.append("  %-8s %-*s %-30s %6.2f s" % (state, width, record.tag,
                                                  ", ".join(detail) or "", record.seconds))
        for ok, label, text in record.failures:
            out.append("           check FAILED: %s%s" % (label, (" - " + text) if text else ""))
        if record.failure:
            out.append("           error: %s" % record.failure)
        for note in record.notes:
            out.append("           note: %s" % note)
    failed = [r for r in STEPS if r.status == "failed"]
    out.append("")
    out.append("  verdict: %d step(s), %d failed, %d with failed checks"
               % (len(STEPS), len(failed),
                  len([r for r in STEPS if r.failures and r.status != "failed"])))
    return out


def _header():
    blend = getattr(bpy.data, "filepath", "") or "(unsaved)"
    version = "?"
    try:
        from .. import _manifest_version          # the same reader the enable banner uses
        version = _manifest_version()
    except Exception:                              # noqa: BLE001 - a report never fails on its header
        pass
    return ["UMA add-on run report",
            "  add-on   %s" % version,
            "  blender  %s" % bpy.app.version_string,
            "  file     %s" % blend,
            "  started  %s" % time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(_session_start)),
            "  model    %s" % ", ".join(sorted(o.name for o in bpy.context.scene.objects
                                               if o.type == 'MESH' and o.data.shape_keys) or ["(none imported)"]),
            ""]


def report_text():
    return "\n".join(_header() + summary_lines() + ["", "log:"] + ["  " + line for line in LINES]) + "\n"


REPORT_BLOCK = "uma_run_report"


def write_report(path=None):
    """Write the report beside the .blend (or to `path`), and inside the .blend as a text block.

    The text block is the copy that survives: a file written next to the .blend is lost when the file is
    renamed or was saved before the operator ran, and it can never be read back out of a .blend a user sends.
    """
    text = report_text()
    try:
        block = bpy.data.texts.get(REPORT_BLOCK) or bpy.data.texts.new(REPORT_BLOCK)
        block.clear()
        block.write(text)
    except Exception:                      # noqa: BLE001 - a report must never break a run
        pass
    if path is None:
        blend = getattr(bpy.data, "filepath", "")
        if not blend:
            log("Report", "not written: the .blend has never been saved, so there is no folder to put it in")
            return None
        path = blend[:-6] + "_uma_run.txt" if blend.lower().endswith(".blend") else blend + "_uma_run.txt"
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
    except OSError as exc:
        warn("Report", "could not write %r: %s" % (path, exc))
        return None
    log("Report", "written to %s" % path)
    return path


def reset():
    """Start a fresh session (a new model, or a new run): forget the steps and lines."""
    global _session_start
    STEPS.clear()
    LINES.clear()
    _session_start = time.time()
