"""Publish _site/ to the gh-pages branch, if check.py finds no errors.

    python publish.py

Adds one commit to gh-pages. The branch you are on is not touched.
"""

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
INDEX = HERE / ".build" / "gh-pages-index"
ENV = os.environ | {"GIT_INDEX_FILE": str(INDEX), "GIT_WORK_TREE": str(HERE / "_site"), "GIT_DIR": str(HERE / ".git")}


def git(*args):
    return subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "core.longpaths=true", *args], cwd=HERE / "_site", env=ENV,
                          check=True, stdout=subprocess.PIPE, text=True).stdout.strip()


subprocess.run([sys.executable, HERE / "check.py"], check=True)
INDEX.unlink(missing_ok=True)
git("add", "--all")
tree = git("write-tree")
parent = []
if git("ls-remote", "origin", "refs/heads/gh-pages"):
    git("fetch", "origin", "gh-pages")
    parent = ["-p", git("rev-parse", "FETCH_HEAD")]
commit = git("commit-tree", tree, *parent, "-m", "Publish site")
git("push", "origin", f"{commit}:refs/heads/gh-pages")
print(f"Published {commit[:7]} to gh-pages")
