"""lanes/verify.py without cargo: which files each side gets, how they are laid on main, and
how cargo's errors are read. The compile itself runs in CI (open-prs.yml, verify: true)."""
import subprocess

import pytest

from lanes import verify


def git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.email", "t@t")
    git(r, "config", "user.name", "t")
    (r / "Cargo.toml").write_text('[workspace]\nmembers = ["core"]\n')
    (r / "core" / "src").mkdir(parents=True)
    (r / "core" / "Cargo.toml").write_text('[package]\nname = "core"\nversion = "0.1.0"\n')
    (r / "core" / "src" / "lib.rs").write_text("pub mod common;\n")
    (r / "core" / "src" / "common.rs").write_text("pub fn first() {}\n\npub fn second() {}\n")
    (r / "README.md").write_text("x\n")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "base")
    base = git(r, "rev-parse", "HEAD")

    def branch(name, edits):
        git(r, "checkout", "-q", "-b", name, base)
        for path, text in edits.items():
            if text is None:
                (r / path).unlink()
            else:
                (r / path).parent.mkdir(parents=True, exist_ok=True)
                (r / path).write_text(text)
        git(r, "add", "-A")
        git(r, "commit", "-qm", name)
        return git(r, "rev-parse", "HEAD")

    heads = {
        # moves first() into a new module and edits common.rs at the top
        "a": branch("a", {"core/src/common.rs": "pub mod rows;\n\npub fn second() {}\n",
                          "core/src/common/rows.rs": "pub fn first() {}\n", "README.md": "a\n"}),
        # adds a caller of common::first, and edits common.rs at the bottom
        "b": branch("b", {"core/src/use_first.rs": "use crate::common::first;\n",
                          "core/src/common.rs": "pub fn first() {}\n\npub fn second() -> u8 { 0 }\n"}),
        # deletes common.rs
        "c": branch("c", {"core/src/common.rs": None}),
    }
    git(r, "checkout", "-q", "main")
    wt = tmp_path / "wt"
    git(r, "worktree", "add", "-q", "--detach", str(wt), base)
    return r, base, heads, wt


def test_crate_of_finds_the_package(repo):
    r, base, _, _ = repo
    assert verify.crate_of(str(r), base, "core/src/common.rs") == ("core", "core")
    assert verify.crate_of(str(r), base, "README.md") is None


def test_pr_files_only_in_the_crate(repo):
    r, base, h, _ = repo
    files = verify.pr_files(str(r), base, h["a"], ["core"])
    assert sorted(files) == ["core/src/common.rs", "core/src/common/rows.rs"]  # README.md is outside the crate
    assert verify.pr_files(str(r), base, h["c"], ["core"]) == {"core/src/common.rs": None}


def test_apply_lays_both_sides_and_merges_a_shared_file(repo):
    r, base, h, wt = repo
    fa = verify.pr_files(str(r), base, h["a"], ["core"])
    fb = verify.pr_files(str(r), base, h["b"], ["core"])
    assert verify.apply(wt, str(r), base, [fa, fb]) == []
    assert (wt / "core/src/use_first.rs").exists() and (wt / "core/src/common/rows.rs").exists()
    # git merged a's top edit and b's bottom edit of common.rs, as the real merge would
    assert (wt / "core/src/common.rs").read_text() == "pub mod rows;\n\npub fn second() -> u8 { 0 }\n"
    # and every variant starts again from main
    assert verify.apply(wt, str(r), base, [fb]) == []
    assert not (wt / "core/src/common/rows.rs").exists()
    assert (wt / "core/src/common.rs").read_text() == "pub fn first() {}\n\npub fn second() -> u8 { 0 }\n"


def test_apply_reports_an_edit_delete_conflict(repo):
    r, base, h, wt = repo
    fa = verify.pr_files(str(r), base, h["a"], ["core"])
    fc = verify.pr_files(str(r), base, h["c"], ["core"])
    assert verify.apply(wt, str(r), base, [fa, fc]) == ["core/src/common.rs"]


def test_cargo_errors_are_read_from_short_format():
    lines = [
        "relate/relate/tests/integration/x.rs:19:5: error[E0432]: unresolved imports `common::first_column_ints`",
        "relate/src/lib.rs:3:1: warning: unused import",
        "error: could not compile `relate` (test \"integration\") due to 1 previous error",
        "src/a.rs:1:1: error: expected item, found `}`",
    ]
    got = [m.groupdict() for line in lines if (m := verify.ERR.match(line))]
    assert got == [
        {"file": "relate/relate/tests/integration/x.rs", "code": "E0432",
         "msg": "unresolved imports `common::first_column_ints`"},
        {"file": "src/a.rs", "code": None, "msg": "expected item, found `}`"},
    ]


def test_region_keeps_library_edits_out_of_a_tests_collision():
    assert verify.region("relate/relate/tests/common/mod.rs", "relate/relate") == "relate/relate/tests"
    assert verify.region("relate/relate/src/plan_node/seek.rs", "relate/relate") == "relate/relate/src"
    assert verify.region("relate/relate/build.rs", "relate/relate") == "relate/relate"
