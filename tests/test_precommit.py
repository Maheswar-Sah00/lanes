"""The pre-commit hook covers agents without Claude Code hooks, and never replaces someone else's."""
import subprocess

from lanes.cli import PRECOMMIT_MARK, install_precommit


def repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    return tmp_path


def test_installs_ours(tmp_path):
    r = repo(tmp_path)
    install_precommit(r)
    hook = r / ".git" / "hooks" / "pre-commit"
    assert PRECOMMIT_MARK in hook.read_text() and " check" in hook.read_text()


def test_leaves_a_foreign_hook_alone(tmp_path):
    r = repo(tmp_path)
    hook = r / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text("#!/bin/sh\necho mine\n")
    install_precommit(r)
    assert hook.read_text() == "#!/bin/sh\necho mine\n"
