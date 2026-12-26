"""Render Formula/xavier.rb from verified release assets; --propose opens a tap PR."""

import base64
import json
import os
import re
from string import Template
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from archives import TARGETS, filename, sha256

TAP_REPO = "zeromask1337/homebrew-tap"
FORMULA_PATH = "Formula/xavier.rb"
STABLE_TAG = re.compile(r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")


def parse_version(value):
    return tuple(map(int, value.split(".")))


def verified_formula(tag, assets_dir, template_path=None):
    if not STABLE_TAG.fullmatch(tag):
        raise ValueError("Expected a stable vX.Y.Z tag")
    version = tag.removeprefix("v")
    directory = Path(assets_dir)
    manifest = (directory / "SHA256SUMS").read_bytes()

    values = {"version": version}
    lines = []
    for target in TARGETS:
        name = filename(version, target)
        digest = sha256(directory / name)
        values[target.replace("-", "_")] = digest
        lines.append(f"{digest}  {name}\n")
    if manifest != "".join(lines).encode():
        raise ValueError(f"Archives do not match SHA256SUMS for {tag}")

    template = Path(template_path) if template_path else Path(__file__).with_name("xavier.rb.in")
    return Template(template.read_text(encoding="utf-8")).substitute(values)


class Tap:
    def __init__(self, token):
        if not (token or "").strip():
            raise ValueError("Set HOMEBREW_TAP_TOKEN in the homebrew environment and retry Homebrew")
        self.headers = {
            "Authorization": f"Bearer {token.strip()}",
            "User-Agent": "xavier-release",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
        }

    def api(self, path, method="GET", payload=None, *, allow_404=False):
        data = json.dumps(payload).encode() if payload is not None else None
        req = Request(f"https://api.github.com/repos/{TAP_REPO}/{path}", data=data,
                      headers=self.headers, method=method)
        try:
            with urlopen(req, timeout=30) as response:
                return json.loads(response.read().decode())
        except HTTPError as err:
            if allow_404 and err.code == 404:
                return None
            raise RuntimeError(f"{method} {path}: {err.code} {err.reason}") from err

    def propose(self, tag, formula):
        branch = f"xavier-{tag}"
        base = self.api("git/ref/heads/master")["object"]["sha"]
        current = self.api(f"contents/{FORMULA_PATH}?ref={base}", allow_404=True)
        if current is not None:
            installed = base64.b64decode(current["content"]).decode()
            if installed == formula:
                return "Tap already up to date"
            previous = sorted(set(re.findall(r"/releases/download/v(\d+\.\d+\.\d+)/", installed)))
            if len(previous) != 1 or parse_version(previous[0]) > parse_version(tag.removeprefix("v")):
                raise ValueError("Refusing to replace an unknown or newer tap version")

        ref = f"refs/heads/{branch}"
        heads = self.api(f"git/matching-refs/heads/{branch}")
        head = next((entry for entry in heads if entry["ref"] == ref), None)
        changes = self.api(f"compare/{base}...{branch}")["files"] if head else []
        title = f"xavier {tag}"
        if not changes:
            if not head:
                self.api("git/refs", "POST", {"ref": ref, "sha": base})
            put_body = {
                "branch": branch,
                "message": title,
                "content": base64.b64encode(formula.encode()).decode(),
            }
            if current is not None:
                put_body["sha"] = current["sha"]
            self.api(f"contents/{FORMULA_PATH}", "PUT", put_body)
        else:
            if [f["filename"] for f in changes] != [FORMULA_PATH]:
                raise ValueError(f"Unexpected changes on {branch}")
            pending = self.api(f"contents/{FORMULA_PATH}?ref={branch}")
            if base64.b64decode(pending["content"]).decode() != formula:
                raise ValueError(f"Unexpected formula on {branch}")

        pulls = self.api(f"pulls?state=open&head=zeromask1337:{branch}&base=master")
        pr = pulls[0] if pulls else self.api(
            "pulls",
            "POST",
            {
                "title": title,
                "head": branch,
                "base": "master",
                "body": (
                    f"Verified archives against SHA256SUMS for "
                    f"https://github.com/zeromask-labs/xavier/releases/tag/{tag}."
                ),
            },
        )
        return pr["html_url"]


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) not in (2, 3) or (len(args) == 3 and args[2] != "--propose"):
        sys.exit("Usage: python3 -B scripts/homebrew.py TAG ASSETS_DIR [--propose]")
    tag, assets_dir = args[0], args[1]
    propose = len(args) == 3
    tap = Tap(os.environ.get("HOMEBREW_TAP_TOKEN")) if propose else None
    formula = verified_formula(tag, assets_dir)
    print(tap.propose(tag, formula) if tap else formula)
