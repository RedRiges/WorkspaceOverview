# xfce-spaces for Void Linux

Experimental package for **Void Linux x86_64 glibc**, Xfce/Xfwm4 and X11.
The package installs the Python application, a menu entry and the
`/usr/bin/xfce-spaces` launcher. XBPS installs the system Python, GTK3,
PyGObject, libwnck, python3-xlib and GLib dependencies. No uv, pip, virtual
environment or source checkout is needed at runtime.

## Install the prebuilt package

Download the `xfce-spaces-xbps-x86_64-glibc` artifact from a successful
**Void package** run on the `codex/void-xbps` branch:
<https://github.com/RedRiges/WorkspaceOverview/actions/workflows/void-package.yml>.
GitHub may require login to download Actions artifacts. Alternatively, build
from the public repository as described below; cloning does not require login.

Extract the artifact ZIP into a directory of your choice. Keep the `.xbps`
and `x86_64-repodata` files together. From that directory:

```sh
sha256sum -c SHA256SUMS
sudo xbps-install -S -R "$PWD" xfce-spaces
```

This is a local package repository. It does not add an online repository or
disable XBPS signature checks. The checksums detect damaged downloads; they
are not a separate signature or proof of publisher identity.

Inside your normal Xfce X11 session, run as your desktop user:

```sh
xfce-spaces --check
xfce-spaces
```

The package uses `/usr/bin`, `/usr/lib/xfce-spaces`,
`/usr/share/applications`, `/usr/share/doc/xfce-spaces` and
`/usr/share/licenses/xfce-spaces`. XBPS owns these files. No executable is
installed in your home directory; `~/Applications` is not needed for this
system package. The artifact directory contains installation files, not a
second runnable application.

## Migrate from scripts/run-x11

Before switching, stop the old resident from your existing checkout:

```sh
./scripts/run-x11 --quit
```

In **Xfce Settings → Keyboard → Application Shortcuts**, change the existing
shortcut command to `xfce-spaces`. In **Session and Startup → Application
Autostart**, change your existing entry to `xfce-spaces --background`.
Edit the old entry instead of creating a second one. Start the new resident:

```sh
xfce-spaces --background &
xfce-spaces --status
```

The package does not enable autostart, register shortcuts, or modify files
under `~/.config` automatically. The old and new launchers use the same
session D-Bus identity; stopping the old resident ensures the new code runs.
The source checkout can be kept for development, but `git pull` no longer
updates the installed application.

## Update and remove

Download a newer artifact and extract it to a new directory. From that
directory, stop the resident **before** replacing its files:

```sh
xfce-spaces --quit
sha256sum -c SHA256SUMS
sudo xbps-install -S -R "$PWD" -u xfce-spaces
xfce-spaces --background &
```

XBPS only updates to a higher package version/revision. A normal system update
cannot fetch new application versions from GitHub Actions: each experimental
artifact must be downloaded first. No permanent remote repository is configured.

To remove the package:

```sh
xfce-spaces --quit
sudo xbps-remove xfce-spaces
```

Also remove the shortcut and autostart entry you configured manually. XBPS
does not remove your personal settings or shared dependencies in this command.

## Build from source on Void

Build tools are system Python, Git and the XBPS utilities. Building requires
no elevated privileges and does not install the resulting package:

```sh
sudo xbps-install -S python3 git
git clone --branch codex/void-xbps https://github.com/RedRiges/WorkspaceOverview.git
cd WorkspaceOverview
python3 packaging/void/build.py
sudo xbps-install -R "$PWD/dist/void" xfce-spaces
```

Build from a clean, committed checkout so that the supplied source archive
corresponds to the binary package. The package version is in
`packaging/void/version`: `0.1.0_1` means version 0.1.0, revision 1. It is an
experimental packaging version; it does not declare a stable upstream release.
Bump the revision for each published package with changed contents, or bump
the version and reset the revision for an upstream release. Do not replace a
published package with different contents under the same version/revision.
`--version 0.1.0_2 --output dist/void-next` supports a local test build.

The builder uses `xbps-create` and `xbps-rindex` for this project's own local
repository. It is not an inclusion in Void's official repository or an
`xbps-src` template. The resulting artifact contains the binary package,
repository index, corresponding source archive, this guide and SHA256 checksums.
The installed `build-info` records the source commit. License: **GPL-3.0-only**.

CI builds in the official Void glibc container, installs dependencies through
XBPS, runs native X11 tests against the installed modules, exercises the
installed launcher, upgrades to a higher test revision, and removes it.
The upgrade test package is kept separate from the downloadable artifact.
