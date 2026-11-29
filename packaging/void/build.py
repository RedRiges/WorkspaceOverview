#!/usr/bin/env python3
"""Build a private XBPS repository from a clean, committed source checkout."""

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RECIPE = ROOT / "packaging/void"


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def git(*args):
    # A read-only bind mount in the CI container can have a different owner.
    return run(
        "git",
        "-c",
        f"safe.directory={ROOT}",
        "-C",
        str(ROOT),
        *args,
        capture_output=True,
        text=True,
    ).stdout.strip()


def install(source, destination, mode=0o644):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    destination.chmod(mode)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist/void")
    parser.add_argument("--version", default=(RECIPE / "version").read_text().strip())
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+_[1-9][0-9]*", args.version):
        parser.error("version must have the form 0.1.0_1 (upstream version_revision)")
    for tool in ("git", "xbps-create", "xbps-rindex", "xbps-uhelper", "getconf"):
        if shutil.which(tool) is None:
            parser.error(f"missing build tool: {tool}; build on Void Linux")
    arch = run("xbps-uhelper", "arch", capture_output=True, text=True).stdout.strip()
    libc = run("getconf", "GNU_LIBC_VERSION", capture_output=True, text=True).stdout
    if arch != "x86_64" or not libc.startswith("glibc "):
        parser.error("this recipe targets Void x86_64 glibc only")
    if git("status", "--porcelain"):
        parser.error(
            "commit source changes first; the source archive must match the package"
        )
    revision = git("rev-parse", "HEAD")
    pkgver = f"xfce-spaces-{args.version}"
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    archive = output / f"{pkgver}.x86_64.xbps"
    if archive.exists():
        parser.error(
            "package already exists; use a new output directory or bump the revision"
        )
    os.umask(0o022)
    with tempfile.TemporaryDirectory(prefix="xfce-spaces-xbps-") as temporary:
        stage = Path(temporary)
        module = ROOT / "src/workspace_overview"
        for relative in git("ls-files", "-z", "--", "src/workspace_overview").split(
            "\0"
        ):
            source = ROOT / relative
            if source.suffix != ".py":
                continue
            install(
                source,
                stage
                / "usr/lib/xfce-spaces/workspace_overview"
                / source.relative_to(module),
            )
        install(RECIPE / "xfce-spaces", stage / "usr/bin/xfce-spaces", 0o755)
        install(
            RECIPE / "xfce-spaces.desktop",
            stage / "usr/share/applications/xfce-spaces.desktop",
        )
        install(ROOT / "LICENSE", stage / "usr/share/licenses/xfce-spaces/LICENSE")
        install(RECIPE / "README.md", stage / "usr/share/doc/xfce-spaces/README.md")
        (stage / "usr/share/doc/xfce-spaces/build-info").write_text(
            f"Package: {pkgver}\nSource commit: {revision}\n"
            f"Source: https://github.com/RedRiges/WorkspaceOverview/tree/{revision}\n"
        )
        run(
            "xbps-create",
            "-A",
            "x86_64",
            "-n",
            pkgver,
            "-s",
            "Keyboard-first workspace overview for Xfce on X11",
            "-D",
            "python3>=3.12 python3-gobject>=0 gtk+3>=0 libwnck>=0 "
            "python3-xlib>=0 glib>=0",
            "-l",
            "GPL-3.0-only",
            "-m",
            "RedRiges",
            "-H",
            "https://github.com/RedRiges/WorkspaceOverview",
            "-G",
            revision,
            str(stage),
            cwd=output,
        )
    run("xbps-rindex", "-a", str(archive))
    git(
        "archive",
        "--format=tar.gz",
        f"--prefix={pkgver}/",
        f"--output={output / (pkgver + '-source.tar.gz')}",
        "HEAD",
    )
    install(RECIPE / "README.md", output / "README.md")
    # Include repository metadata as well as every retained package/source pair.
    files = sorted(
        p for p in output.iterdir() if p.is_file() and p.name != "SHA256SUMS"
    )
    checksums = []
    for path in files:
        with path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        checksums.append(f"{digest}  {path.name}\n")
    (output / "SHA256SUMS").write_text("".join(checksums))
    print(f"Built {archive} ({archive.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
