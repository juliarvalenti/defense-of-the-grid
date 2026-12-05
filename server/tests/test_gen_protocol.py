"""The schema generator, on hand-written C# in the shape ILSpy produces."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("gen_protocol", ROOT / "tools" / "gen_protocol.py")
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)

# Two lists in one method, with counts named value/value3 and loop indexes i/j,
# like RoundResultInfo.Encode in the client.
ENCODE = """
    public bool Encode(BinaryEncoder encoder)
    {
        if (!BinaryCodec.Encode(encoder, frame))
        {
            return false;
        }
        int value0 = (int)mode;
        if (!BinaryCodec.Encode(encoder, value0))
        {
            return false;
        }
        ushort value = (ushort)health.Count;
        if (!BinaryCodec.Encode(encoder, value))
        {
            return false;
        }
        for (int i = 0; i < health.Count; i++)
        {
            int value2 = health[i];
            if (!BinaryCodec.Encode(encoder, value2))
            {
                return false;
            }
        }
        ushort value3 = (ushort)stats.Count;
        if (!BinaryCodec.Encode(encoder, value3))
        {
            return false;
        }
        for (int j = 0; j < stats.Count; j++)
        {
            if (!stats[j].Encode(encoder))
            {
                return false;
            }
        }
        return true;
    }
"""


def test_parses_multiple_lists_with_any_loop_names():
    fields = {"frame": "int", "mode": "MatchType", "health": "List<int>", "stats": "List<KeyValue>"}
    body = gen.method_body(ENCODE, "public bool Encode(BinaryEncoder encoder)")
    layout, warnings = gen.parse_encode(body, fields, enums={"MatchType"})
    assert warnings == []
    assert layout == [
        ("frame", "scalar", "i32"),
        ("mode", "scalar", "i32"),
        ("health", "list", {"count": "u16", "item": "i32"}),
        ("stats", "list", {"count": "u16", "item": "KeyValue"}),
    ]
