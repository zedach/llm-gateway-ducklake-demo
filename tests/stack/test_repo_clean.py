"""Running the stack must not modify the repository's tracked files."""
import hashlib
import subprocess

from tests.stack.conftest import ROOT
from tests.stack.test_modeled_tables import run_cycle


def tracked_state() -> tuple[str, dict[str, str]]:
    """`git status` of tracked files, and a hash of every tracked file under starflow/."""
    status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT,
                            capture_output=True, text=True, check=True).stdout
    files = subprocess.run(["git", "ls-files", "starflow"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    hashes = {}
    for path in files:
        with open(f"{ROOT}/{path}", "rb") as f:
            hashes[path] = hashlib.sha256(f.read()).hexdigest()
    return status, hashes


def test_stack_leaves_tracked_files_unchanged(stack):
    before = tracked_state()
    run_cycle()
    assert tracked_state() == before
