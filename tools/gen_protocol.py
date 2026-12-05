"""Generate the arena packet schema from a decompiled BFTG install.

Reads the ArenaProtocol/*.cs files that ILSpy produces from the game's
Assembly-CSharp.dll and writes server/dotg/protocol/schema.py: one entry per
packet (its command key and its fields, in wire order) and per nested struct.

The generated file is not committed (see README, "What is not in this repo").

Usage:
    python tools/gen_protocol.py <decompiled-src-dir> [--out server/dotg/protocol/schema.py]
"""

from __future__ import annotations

import argparse
import pprint
import re
import sys
from pathlib import Path

# C# types the codec can write, mapped to the names the Python codec uses.
SCALARS = {
    "bool": "bool", "sbyte": "i8", "byte": "u8", "short": "i16", "ushort": "u16",
    "int": "i32", "uint": "u32", "long": "i64", "ulong": "u64",
    "float": "f32", "double": "f64", "string": "str",
}

KEY_RE = re.compile(r"public static readonly uint Key = (\d+)u;")
FIELD_RE = re.compile(r"private (?:readonly )?([\w<>\[\]]+) _(\w+)\b")
ENUM_RE = re.compile(r"public enum (\w+)")
CLASS_RE = re.compile(r"public (?:class|struct) (\w+)")


def method_body(source: str, signature: str) -> list[str] | None:
    start = source.find(signature)
    if start < 0:
        return None
    brace = source.index("{", start)
    depth, i = 0, brace
    while True:
        if source[i] == "{":
            depth += 1
        elif source[i] == "}":
            depth -= 1
            if depth == 0:
                break
        i += 1
    return [line.strip() for line in source[brace + 1:i].splitlines() if line.strip()]


def parse_encode(lines: list[str], fields: dict[str, str], enums: set[str]):
    """Turn an Encode() body into a list of (name, kind, type) entries."""
    out, warnings = [], []
    local_casts: dict[str, tuple[str, str]] = {}  # local -> (cast type, source expr)
    pending_list: tuple[str, str] | None = None   # (property, count type)
    for line in lines:
        cast = re.match(r"(\w+) (\w+) = \((\w+)\)(\w+)(\.Count)?;", line)
        if cast:
            _, local, ctype, prop, is_count = cast.groups()
            if is_count:
                pending_list = (prop, SCALARS.get(ctype, ctype))
            else:
                local_casts[local] = (SCALARS.get(ctype, ctype), prop)
            continue
        elem = re.match(r"(\w+) (\w+) = (\w+)\[i\];", line)
        if elem and pending_list:
            local_casts[elem.group(2)] = (SCALARS.get(elem.group(1), elem.group(1)), "__elem__")
            continue
        enc = re.search(r"BinaryCodec\.Encode\(encoder, (\w+)\)", line)
        nested = re.search(r"(\w+)(\[i\])?\.Encode\(encoder\)", line)
        if enc:
            name = enc.group(1)
            if name in local_casts:
                ctype, src = local_casts.pop(name)
                if src == "__elem__":
                    prop, count = pending_list
                    out.append((prop, "list", {"count": count, "item": ctype}))
                    pending_list = None
                elif pending_list and src == pending_list[0]:
                    continue
                else:
                    out.append((src, "scalar", ctype))
            elif pending_list and name == "value":
                continue  # the count itself; the list entry is added with its items
            elif name in fields:
                ctype = fields[name]
                if ctype in SCALARS:
                    out.append((name, "scalar", SCALARS[ctype]))
                elif ctype in enums:
                    out.append((name, "scalar", "i32"))
                else:
                    warnings.append(f"unhandled field type {ctype} for {name}")
            else:
                warnings.append(f"unhandled encode of {name!r}")
        elif nested and not line.startswith("public"):
            prop, indexed = nested.groups()
            if indexed and pending_list:
                list_prop, count = pending_list
                item = re.sub(r"List<(\w+)>", r"\1", fields.get(list_prop, "?"))
                out.append((list_prop, "list", {"count": count, "item": item}))
                pending_list = None
            elif prop in fields:
                out.append((prop, "struct", fields[prop]))
            else:
                warnings.append(f"unhandled nested encode {line}")
        elif "Encode" in line and "BinaryCodec" in line:
            warnings.append(f"unparsed line: {line}")
    return out, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("src", type=Path, help="ILSpy output folder (contains ArenaProtocol/)")
    parser.add_argument("--out", type=Path,
                        default=Path(__file__).resolve().parents[1] / "server/dotg/protocol/schema.py")
    args = parser.parse_args()

    folder = args.src / "ArenaProtocol"
    if not folder.is_dir():
        print(f"No ArenaProtocol folder under {args.src}", file=sys.stderr)
        return 1

    sources = {p.stem: p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.cs"))}
    enums = {m.group(1) for s in sources.values() for m in ENUM_RE.finditer(s)}

    packets, structs, problems = {}, {}, []
    for name, source in sources.items():
        if name in enums or not CLASS_RE.search(source):
            continue
        fields = {f: t for t, f in FIELD_RE.findall(source)}
        body = method_body(source, "public bool Encode(BinaryEncoder encoder)")
        if body is None:
            continue
        layout, warnings = parse_encode(body, fields, enums)
        problems += [f"{name}: {w}" for w in warnings]
        key = KEY_RE.search(source)
        if key:
            packets[name] = {"key": int(key.group(1)), "fields": layout}
        else:
            structs[name] = {"fields": layout}

    enum_values = {}
    for name in sorted(enums):
        source = sources.get(name, "")
        values, nxt = {}, 0
        body = source[source.find("{") + 1:source.rfind("}")]
        for raw in body.split(","):
            raw = raw.strip()
            if not raw:
                continue
            m = re.match(r"(\w+)(?:\s*=\s*(-?\d+))?$", raw)
            if not m:
                continue  # combined flag values; not needed on the wire
            nxt = int(m.group(2)) if m.group(2) is not None else nxt
            values[m.group(1)] = nxt
            nxt += 1
        enum_values[name] = values

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        '"""Generated by tools/gen_protocol.py. Do not edit; do not commit."""\n\n'
        f"PACKETS = {pprint.pformat(packets, width=100, sort_dicts=True)}\n\n"
        f"STRUCTS = {pprint.pformat(structs, width=100, sort_dicts=True)}\n\n"
        f"ENUMS = {pprint.pformat(enum_values, width=100, sort_dicts=True)}\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(packets)} packets, {len(structs)} structs, {len(enum_values)} enums to {args.out}")
    for p in problems:
        print("warning:", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
