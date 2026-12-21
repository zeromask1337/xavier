"""Publish only the tested commit, resuming a partial release without overwrites."""

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

from archives import sha256, verify, version

REPO = "zeromask1337/xavier"


def notes(tag, required=True):
    path = Path(f".github/releases/{tag}.md")
    if path.is_file() and not path.is_symlink():
        body = path.read_text(encoding="utf-8").strip()
        if re.search(r"^- .*\w", body, re.MULTILINE):
            return body
    message = f"Add reviewed Markdown bullets in {path} before publishing."
    if required:
        raise ValueError(message)
    return message


def plan():
    value = version()
    live = os.environ["LIVE"] == "true"
    if live and (
        os.environ["GITHUB_REPOSITORY"] != REPO or os.environ["GITHUB_REF"] != "refs/heads/master"
    ):
        raise ValueError("Publish only from Xavier's master branch")
    body = notes(f"v{value}", required=live)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        print(f"## v{value} at {os.environ['GITHUB_SHA']}\n\n{body}", file=summary)
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print(f"version={value}", file=output)


def registered(value, checksum):
    # The existing crate's sparse index lists every version, including yanked ones.
    with urlopen("https://index.crates.io/xa/vi/xavier-cli", timeout=30) as index:
        for line in index:
            entry = json.loads(line)
            if entry["vers"] == value:
                if entry["name"] != "xavier-cli" or entry["yanked"] or entry["cksum"] != checksum:
                    raise ValueError("Existing crate is yanked or differs from the rehearsal")
                return True
    return False


def publish_crate(value, checksum):
    if not os.environ.get("CARGO_REGISTRY_TOKEN"):
        raise ValueError("Missing CARGO_REGISTRY_TOKEN")
    if registered(value, checksum):
        print(f"Verified existing xavier-cli {value} ({checksum})")
        return
    # The dry run already built the package. Never run build scripts with the token.
    subprocess.run(
        ["cargo", "publish", "--locked", "--no-verify", "--registry", "crates-io"],
        check=True,
    )
    for _ in range(12):
        if registered(value, checksum):
            return
        time.sleep(10)
    raise RuntimeError("Crate not visible yet. Retry the failed job after indexing.")


def api(path, *args):
    data = subprocess.check_output(["gh", "api", f"repos/{REPO}/{path}", *args])
    return json.loads(data)


def check_tag(tag, commit, *, required=False):
    for ref in api(f"git/matching-refs/tags/{tag}"):
        if ref["ref"] == f"refs/tags/{tag}":
            if ref["object"]["type"] != "commit" or ref["object"]["sha"] != commit:
                raise ValueError(f"{tag} does not point directly to {commit}")
            return True
    if required:
        raise ValueError(f"Missing tag {tag}")
    return False


def check_release(release, tag, commit, body, assets, *, partial=False, draft=True):
    if (
        release["draft"] != draft
        or release["prerelease"]
        or release["tag_name"] != tag
        or release["target_commitish"] != commit
        or release["body"].strip() != body
    ):
        raise ValueError(f"Unexpected release state for {tag} at {commit}")
    missing = dict(assets)
    for asset in release["assets"]:
        name = asset["name"]
        if (
            name not in missing
            or asset["state"] != "uploaded"
            or asset["digest"] != "sha256:" + sha256(missing.pop(name))
        ):
            raise ValueError(f"Unexpected or mismatched asset {name}")
    if missing and not partial:
        raise ValueError(f"Missing assets: {list(missing)}")
    return list(missing.values())


def github(value, checksum, *, publish):
    tag = f"v{value}"
    commit = os.environ["GITHUB_SHA"]
    body = notes(tag)
    assets = {path.name: path for path in verify(value)}
    exists = registered(value, checksum)
    tagged = check_tag(tag, commit)
    # List releases because the public by-tag endpoint can omit drafts.
    pages = api("releases?per_page=100", "--paginate", "--slurp")
    matches = [r for page in pages for r in page if r["tag_name"] == tag]
    if matches:
        (release,) = matches
    elif publish or tagged:
        raise ValueError(f"Missing draft for {tag}")
    else:
        release = api(
            "releases",
            "-f",
            f"tag_name={tag}",
            "-f",
            f"name={tag}",
            "-f",
            f"target_commitish={commit}",
            "-f",
            f"body={body}",
            "-F",
            "draft=true",
        )

    path = f"releases/{release['id']}"
    missing = check_release(release, tag, commit, body, assets, partial=not publish)
    if missing:
        subprocess.run(["gh", "release", "upload", tag, *missing, "--repo", REPO], check=True)
        check_release(api(path), tag, commit, body, assets)
    if publish:
        if not exists:
            raise ValueError("Cannot publish GitHub release before crate verification")
        public = api(path, "-X", "PATCH", "-f", f"target_commitish={commit}", "-F", "draft=false")
        check_release(public, tag, commit, body, assets, draft=False)
        check_tag(tag, commit, required=True)


if __name__ == "__main__":
    (command,) = sys.argv[1:]
    if command == "plan":
        plan()
    elif command == "crate":
        publish_crate(os.environ["VERSION"], os.environ["CRATE_SHA256"])
    elif command in ("stage", "publish"):
        github(os.environ["VERSION"], os.environ["CRATE_SHA256"], publish=command == "publish")
    else:
        sys.exit("Expected plan, stage, crate or publish")
