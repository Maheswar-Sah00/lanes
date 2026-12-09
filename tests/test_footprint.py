"""tree-sitter footprints: what an edit renames, deletes, re-signatures, and starts using."""
from collections import Counter

from lanes.footprint import collisions, diff_files, file_footprint, module_of

SINK = "relate/relate-executor/src/exec/gpm/sink.rs"
ROUTE = "relate/relate-executor/src/exec/gpm/shortest_route/route.rs"


def test_module_of():
    assert module_of(SINK) == "sink"
    assert module_of("src/common/mod.rs") == "common"


def test_rename_is_detected_with_its_new_name():
    changes, _, _ = file_footprint(SINK, b"pub(crate) struct RouteSink<'a> { n: &'a u8 }\n",
                                   b"pub(crate) struct MatchedSink<'a> { n: &'a u8 }\n")
    assert changes["sink::RouteSink"][:2] == ("rename", "sink::MatchedSink")


def test_delete_and_signature_change():
    changes, _, _ = file_footprint(SINK, b"pub fn keep(x: u8) {}\npub fn gone() {}\n",
                                   b"pub fn keep(x: u16) {}\n")
    assert changes["sink::gone"][0] == "delete"
    assert changes["sink::keep"][0] == "change"


def test_new_use_is_a_reference_added_by_the_edit():
    _, adds, _ = file_footprint(ROUTE, b"fn fan() {}\n", b"fn fan(out: &mut RouteSink) {}\n")
    assert "RouteSink" in adds


def test_unrelated_definitions_in_other_modules_are_not_a_rename():
    # A rename keeps its owner or its short name; a similar name in another module is a delete.
    changes, _, _ = diff_files([("src/a.rs", b"pub struct Alpha;\n", b""),
                                ("src/b.rs", b"", b"pub struct Alphb;\n")])
    assert changes["a::Alpha"][0] == "delete"


def test_the_132_150_shape_collides():
    lane_b = file_footprint(SINK, b"pub(crate) struct RouteSink<'a> { n: &'a u8 }\n",
                            b"pub(crate) struct MatchedSink<'a> { n: &'a u8 }\n")[:2]
    lane_a = file_footprint(ROUTE, b"fn fan() {}\n", b"fn fan(out: &mut RouteSink) {}\n")[:2]
    hits = collisions(lane_a, lane_b, Counter({"RouteSink": 1}))
    assert [(k, kind) for k, kind, _, _ in hits] == [("sink::RouteSink", "rename")]


def test_a_bare_name_defined_twice_never_matches():
    lane_b = file_footprint(SINK, b"pub fn new() {}\n", b"pub fn new(x: u8) {}\n")[:2]
    lane_a = file_footprint(ROUTE, b"fn f() {}\n", b"fn f() { new(); }\n")[:2]
    assert collisions(lane_a, lane_b, Counter({"new": 40})) == []


# The browser playground (web/index.html, "Break main yourself") ports this module to JavaScript.
# Its built-in edits must give the same footprint there as here.
PLAY_A = """use super::sink::RouteSink;

impl<'a> Route<'a> {
    fn fan(&self, origin: NodeId, way: Way, out: &mut RouteSink<'_>) -> Result<()> {
        let (search, row) = self.start(origin, way)?;
        search.dag_layers(origin, row, out)
    }
}
"""
PLAY_B = """pub(crate) struct RouteSink<'a> {
    residual: &'a Residual<'a>,
    kind: SinkKind<'a>,
}

impl<'a> RouteSink<'a> {
    pub(crate) fn offer(&mut self, row: Row) -> Result<bool> {
        self.kind.push(self.residual, row)
    }
}
"""


def test_playground_edits_match_the_browser_port():
    import re
    from pathlib import Path
    page = (Path(__file__).resolve().parent.parent / "web" / "index.html").read_text(encoding="utf-8")
    assert PLAY_A in page and PLAY_B in page              # the page starts from these exact files
    changes, _, _ = file_footprint("x/sink.rs", PLAY_B.encode(), re.sub(r"\bRouteSink\b", "MatchedSink", PLAY_B).encode())
    assert {k: v[:2] for k, v in changes.items()} == {"sink::RouteSink": ("rename", "sink::MatchedSink"),
                                                      "RouteSink::offer": ("rename", "MatchedSink::offer")}
    fan = re.search(r"const FAN_LAYER = `(.*?)`;", page, re.S).group(1)
    after = PLAY_A[:PLAY_A.rstrip().rfind("}")].rstrip("\n") + "\n" + fan + "}\n"
    _, adds, _ = file_footprint("x/route.rs", PLAY_A.encode(), after.encode())
    assert {"RouteSink", "offer"} <= set(adds)
