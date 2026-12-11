"""Schema versions of the data lines and the in-memory upgrade table.

Old lines on disk are never rewritten: a reader runs `upgrade_line` and works
with the upgraded copy.
"""
import copy

SCHEMA_VERSION = 1

# {from_version: function(line) -> line of version from_version + 1}.
# Empty while only version 1 exists; each function must return a new dict
# whose "v" is from_version + 1.
UPGRADES = {}


class SchemaError(ValueError):
    """A line has no usable version or a version this code does not know."""


def upgrade_line(line, upgrades=None):
    """Return `line` upgraded to SCHEMA_VERSION (a copy; the input is unchanged)."""
    table = UPGRADES if upgrades is None else upgrades
    if not isinstance(line, dict) or not isinstance(line.get("v"), int):
        raise SchemaError("line has no integer 'v'")
    version = line["v"]
    if version > SCHEMA_VERSION:
        raise SchemaError("line version %d is newer than supported %d" % (version, SCHEMA_VERSION))
    out = copy.deepcopy(line)
    while out["v"] < SCHEMA_VERSION:
        step = table.get(out["v"])
        if step is None:
            raise SchemaError("no upgrade from version %d" % out["v"])
        out = step(out)
    return out
