"""Build and smoke test one native archive, or verify the complete set."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

DIST = Path("target/dist")
TARGETS = (
    "aarch64-apple-darwin",
    "aarch64-unknown-linux-musl",
    "x86_64-apple-darwin",
    "x86_64-pc-windows-msvc",
    "x86_64-unknown-linux-musl",
)


def version():
    data = subprocess.check_output(
        ["cargo", "metadata", "--locked", "--no-deps", "--format-version=1"]
    )
    (package,) = json.loads(data)["packages"]
    value = package["version"]
    if package["name"] != "xavier-cli" or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value):
        raise ValueError("Expected xavier-cli with a stable X.Y.Z version")
    return value


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def filename(value, target):
    suffix = ".zip" if "windows" in target else ".tar.gz"
    return f"xavier-{value}-{target}{suffix}"


def smoke(binary, value):
    env = dict(os.environ, XAI_BASE_URL="http://127.0.0.1:1")
    env.pop("XAI_API_KEY", None)

    def cli(*args):
        return subprocess.check_output(
            [binary, *args], env=env, encoding="utf-8", timeout=15
        ).strip()

    if cli("--version") != f"xavier {value}" or "USAGE" not in cli("--help"):
        raise ValueError("Incorrect version or help")
    result = json.loads(cli("--replay", "tests/fixtures/response.json", "--json"))
    if len(result["posts"]) != 2 or result["summary"] != "Mixed reactions.":
        raise ValueError("Unexpected replay output")


def package(value, target):
    if target not in TARGETS:
        raise ValueError(target)
    DIST.mkdir(parents=True, exist_ok=True)
    archive = DIST / filename(value, target)
    source = Path("target") / target / "release"
    readme = Path("README.md")
    with tempfile.TemporaryDirectory() as tmp:
        bundle = Path(tmp)
        if archive.suffix == ".zip":
            exe = "xavier.exe"
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as out:
                out.write(source / exe, exe)
                out.write(readme)
            with zipfile.ZipFile(archive) as packed:
                packed.extractall(tmp)
        else:
            exe = "xavier"
            folder = archive.name.removesuffix(".tar.gz")
            with tarfile.open(archive, "w:gz") as out:
                out.add(source / exe, f"{folder}/{exe}")
                out.add(readme, f"{folder}/README.md")
            with tarfile.open(archive) as packed:
                packed.extractall(tmp)
            bundle /= folder
        for path in (readme, source / exe):
            if sha256(bundle / path.name) != sha256(path):
                raise ValueError(f"Corrupted {path.name}")
        smoke(bundle / exe, value)
    archive.with_name(archive.name + ".sha256").write_text(sha256(archive))


def verify(value, *, collect=False):
    archives = [DIST / filename(value, target) for target in TARGETS]
    checks = [DIST / (path.name + ".sha256") for path in archives]
    manifest = DIST / "SHA256SUMS"
    expected = archives + (checks if collect else [manifest])
    if set(DIST.iterdir()) != set(expected):
        raise ValueError("Expected exactly five versioned archives and their checksums")
    lines = []
    for path, check in zip(archives, checks):
        digest = sha256(path)
        if collect and check.read_text() != digest:
            raise ValueError(f"Checksum mismatch for {path.name}")
        lines.append(f"{digest}  {path.name}\n")
    data = "".join(lines).encode()
    if collect:
        manifest.write_bytes(data)
        for check in checks:
            check.unlink()
    if manifest.read_bytes() != data:
        raise ValueError("SHA256SUMS mismatch")
    return archives + [manifest]


if __name__ == "__main__":
    if sys.argv[1] == "verify":
        verify(version(), collect=True)
    else:
        package(version(), sys.argv[1])
