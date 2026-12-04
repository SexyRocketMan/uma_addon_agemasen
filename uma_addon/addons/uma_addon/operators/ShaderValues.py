"""Where a shader's values live: one generated ``PropertyGroup`` per shader, on the character's root empty.

A control's value used to be a loose ID property on the root (`root["uma_shader_eye_cry"]`), which put 27 entries in the
Custom Properties panel. An `IDPropertyGroup` was the obvious container and it cannot be done: a nested ID property
carries no UI data (`id_properties_ui` refuses it, measured on 5.2 and 5.3 alike), so every control would lose its
tooltip, its slider range and its colour picker.

A **`PropertyGroup`** has none of those limits, because each control is a real RNA property: a description, a hard
range, a soft range, `subtype='COLOR'` for a colour. Measured on 5.2 and 5.3: a driver on `uma_values_looper.eye_cry`
follows a write from Python exactly as a flat property does (0.75 in, 0.7500 out), the values survive save and load,
they survive a re-save by a Blender that has never registered the class, and `obj.keys()` stays empty - the Custom
Properties panel holds nothing at all.

The class is **generated from the table**, because the tooltips, ranges and kinds come from the shader's library rather
than from us: `ensure()` builds one class per shader from the settings table and registers it, and rebuilding it when
the table changes is keyed by the table's own fingerprint. One property per control, named by the control's key, in the
table's order - which is also what made `reorder_properties` unnecessary.

Two things a class cannot do, and they shape the rest of this module:

* it cannot exist before the table does, and the table needs the library in the scene. So the class is built at the
  first `use_table` that derives one, and every entry point goes through `ensure()`; a file opened later has its data
  already (Blender keeps it) and gets the class back the moment a table is derived for it.
* its properties are fixed once built, so a value saved under a name a later table no longer has is simply not read.
  That is what a control disappearing looks like, and it is the same as any other library edit.
"""
import re

import bpy

#: `(shader id, table fingerprint)` -> `(class, registered name)`, so a redraw builds nothing.
_CLASSES = {}

#: Every pointer property this module puts on an Object starts with this, so a driver's path can be recognised as ours.
PREFIX = "uma_values_"


def safe(name):
    """A shader id as an RNA name: `umashader-0.2.6` -> `umashader_0_2_6`."""
    return re.sub(r"[^0-9A-Za-z_]", "_", str(name or "shader"))


def pointer_name(manifest):
    """The attribute the group hangs off on an Object - one per shader, so two shaders can share a character."""
    return PREFIX + safe((manifest or {}).get("id") or "shader")


def class_name(manifest):
    return "UmaShaderValues_" + safe((manifest or {}).get("id") or "shader")


def _hashable(value):
    """A row field as something a dict key can hold: a colour's default is a list."""
    if isinstance(value, (list, tuple)):
        return tuple(_hashable(item) for item in value)
    return value


def fingerprint(settings):
    """What a class has to be rebuilt for: the keys, their kinds, labels and ranges, in order."""
    return tuple((row.get("key"), row.get("kind"), row.get("name") or row.get("input"),
                  row.get("description") or "", _hashable(row.get("default")), _hashable(row.get("min")),
                  _hashable(row.get("max")), _hashable(row.get("soft_min")), _hashable(row.get("soft_max")))
                 for row in settings or ())


def rna_for(row):
    """`(kind of property, the arguments it takes)` for one settings row.

    The table's `min`/`max` become the property's hard range - which is what the panel's slider spans, and what a
    driver's write is clamped to - and `soft_min`/`soft_max` the comfortable one. A row that states no ceiling gets
    none: an interface item nobody ranged reports the whole float type, and that is a slider nobody can hit a value on.
    """
    default = row.get("default")
    common = {"name": row.get("name") or row.get("input") or row.get("key") or "",
              "description": row.get("description") or ""}
    for field in ("min", "max", "soft_min", "soft_max"):
        if isinstance(row.get(field), (int, float)):
            common[field] = float(row[field])
    if row.get("kind") == "colour":
        values = list(default) if isinstance(default, (list, tuple)) else [1.0, 1.0, 1.0, 1.0]
        while len(values) < 4:
            values.append(1.0)
        common.setdefault("min", 0.0)
        common.setdefault("max", 1.0)
        common.update({"size": 4, "subtype": 'COLOR', "default": tuple(float(v) for v in values[:4])})
        return bpy.props.FloatVectorProperty, common
    if row.get("kind") == "toggle":
        common["default"] = bool(default)
        return bpy.props.BoolProperty, common
    # What a loose property got before this existed, and for the same reason: a float socket that set no range reports
    # the whole float type, and a slider spanning +/-3.4e38 is one no user can hit a value on.
    common.setdefault("min", 0.0)
    common.setdefault("max", 8.0)
    common.setdefault("soft_min", 0.0)
    common.setdefault("soft_max", 2.0)
    common["default"] = float(default) if isinstance(default, (int, float)) else 0.0
    common["precision"] = 3
    return bpy.props.FloatProperty, common


def ensure(manifest, settings):
    """The `PropertyGroup` class for this shader's table, built and registered if it is not there yet."""
    manifest = manifest or {}
    marker = (safe((manifest or {}).get("id")), fingerprint(settings))
    found = _CLASSES.get(marker)
    if found is not None:
        return found
    # A class for an earlier table of the same shader keeps its name, so a rebuild replaces it rather than stacking a
    # second pointer property on every object.
    for (shader, _print), (existing, name) in list(_CLASSES.items()):
        if shader != marker[0]:
            continue
        if hasattr(bpy.types.Object, name):
            delattr(bpy.types.Object, name)
        try:
            bpy.utils.unregister_class(existing)
        except (RuntimeError, ValueError):
            pass                    # already gone: a class outlives the module in a session that reloaded it
        _CLASSES.pop((shader, _print), None)
    annotations, namespace = {}, {}
    for row in settings or ():
        key = row.get("key")
        if not key or not re.match(r"^[A-Za-z_][0-9A-Za-z_]*$", key):
            continue                # an RNA property needs an identifier; anything else cannot be a control here
        factory, arguments = rna_for(row)
        annotations[key] = factory(**arguments)
    namespace["__annotations__"] = annotations
    built = type(class_name(manifest), (bpy.types.PropertyGroup,), namespace)
    bpy.utils.register_class(built)
    setattr(bpy.types.Object, pointer_name(manifest), bpy.props.PointerProperty(type=built))
    _CLASSES[marker] = (built, pointer_name(manifest))
    return built, pointer_name(manifest)


def group(obj, manifest):
    """One character's values for one shader - the group itself, created with its defaults on first touch."""
    if obj is None:
        return None
    name = pointer_name(manifest)
    if not hasattr(bpy.types.Object, name):
        return None
    return getattr(obj, name)


def read(obj, manifest, key):
    """One value, or None when nothing holds it."""
    held = group(obj, manifest)
    if held is None or not hasattr(held, key):
        return None
    value = getattr(held, key)
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return tuple(float(component) for component in value)
    except TypeError:
        return value


def as_values(value):
    """A value as a list of floats: a colour arrives as a list, a tuple, or a live RNA array."""
    try:
        return [float(component) for component in value]
    except TypeError:
        return [float(value)] * 4


def write(obj, manifest, key, value):
    """Set one value in the shape the property wants. Returns whether it went in."""
    held = group(obj, manifest)
    if held is None or not hasattr(held, key):
        return False
    if isinstance(getattr(held, key), bool) and not isinstance(value, bool):
        setattr(held, key, bool(float(value)))
        return True
    current = getattr(held, key)
    if not isinstance(current, (int, float, bool)):
        values = as_values(value)
        while len(values) < 4:
            values.append(1.0)
        setattr(held, key, values[:4])
        return True
    setattr(held, key, float(value))
    return True


def migrate(obj, manifest, settings, prefix):
    """Lift values saved as loose ID properties into the group. `[(key, value)]` for what moved.

    A file saved before the values had a container holds `root["uma_shader_eye_cry"]`, built from the row's stem and the
    manifest's `key_prefix`; the property in the group is the stem alone. The loose property is taken when the group's
    own value is still the table's default, and it is left in place: removing it is a decision for a release, not for a
    migration, and a build that predates the container still reads it.
    """
    held = group(obj, manifest)
    if held is None or obj is None:
        return []
    moved = []
    for row in settings or ():
        key = row.get("key")
        if not key or not hasattr(held, key):
            continue
        old = "%s%s" % (prefix or "", key)
        if old not in obj.keys():
            continue
        current = read(obj, manifest, key)
        if current is not None and current != row.get("default"):
            continue                # the group already holds a value of its own
        value = obj[old]
        # The `-1` sentinel an old build wrote means "use the shader's own value for this row", and an RNA property
        # *clamps* on the way in, so a sentinel migrated as a number would land on the property's floor and read as a
        # value the user chose. Recognised here, and taken as the table's own default - which is what `resolve_values`
        # does with it, and what it meant.
        if isinstance(value, (int, float)) and float(value) < 0.0 and row.get("kind") != "colour":
            value = row.get("default")
        if isinstance(value, (int, float)) and write(obj, manifest, key, float(value)):
            moved.append((key, float(value)))
        elif not isinstance(value, (int, float)):
            try:
                if write(obj, manifest, key, [float(component) for component in value]):
                    moved.append((key, [float(component) for component in value]))
            except (TypeError, ValueError):
                continue
    return moved


def release():
    """Drop every generated class: for a reload, and for a session that is going home."""
    for (_shader, _print), (existing, name) in list(_CLASSES.items()):
        if hasattr(bpy.types.Object, name):
            delattr(bpy.types.Object, name)
        try:
            bpy.utils.unregister_class(existing)
        except (RuntimeError, ValueError):
            pass
        _CLASSES.pop((_shader, _print), None)
