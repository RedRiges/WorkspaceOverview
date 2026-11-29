#!/bin/sh
# Only run inside a disposable Void container, never on a personal desktop.
set -eu
if [ "${XFCE_SPACES_PACKAGE_CI:-}" != 1 ] || [ "$(id -u)" != 0 ]; then
    echo 'This script requires the disposable package CI container.' >&2
    exit 1
fi

xbps-install -Syu xbps
xbps-install -yu
xbps-install -y python3 git
python3 /src/packaging/void/build.py --output /out
cd /out
sha256sum -c SHA256SUMS
xbps-install -y -R /out xfce-spaces
version=$(cat /src/packaging/void/version)
test "$(xbps-query -p pkgver xfce-spaces)" = "xfce-spaces-$version"
xbps-pkgdb xfce-spaces
xfce-spaces --help

# Only after installing the app: these are test tools, not runtime dependencies.
xbps-install -y python3-pytest xvfb-run openbox xcompmgr dbus desktop-file-utils \
    dejavu-fonts-ttf
fc-match sans
desktop-file-validate /usr/share/applications/xfce-spaces.desktop
export PYTHONPATH=/usr/lib/xfce-spaces
export PYTHONSAFEPATH=1 PYTHONDONTWRITEBYTECODE=1
export WORKSPACE_OVERVIEW_TEST_LAUNCHER=/usr/bin/xfce-spaces
python3 -c 'import workspace_overview; assert workspace_overview.__file__.startswith("/usr/lib/xfce-spaces/")'
dbus-run-session -- xvfb-run -a -s '-screen 0 1280x800x24 +extension Composite' sh -eu -c '
    openbox >/tmp/wm.log 2>&1 &
    wm_pid=$!
    xcompmgr >/tmp/compositor.log 2>&1 &
    compositor_pid=$!
    trap "kill $wm_pid $compositor_pid 2>/dev/null || true" EXIT
    sleep 2
    WORKSPACE_OVERVIEW_NATIVE_TESTS=1 WORKSPACE_OVERVIEW_TEST_COMPOSITOR=true \
        python3 -m pytest -q -rP -o cache_dir=/tmp/pytest-cache /src/tests/integration
    cd /tmp
    python3 /src/packaging/void/check-launcher.py
'

# Exercise an actual XBPS upgrade. Never publish this synthetic next revision.
next_revision=$(( ${version##*_} + 1 ))
next_version="${version%_*}_$next_revision"
python3 /src/packaging/void/build.py --version "$next_version" --output /tmp/upgrade-repo
xbps-install -y -R /tmp/upgrade-repo -u xfce-spaces
test "$(xbps-query -p pkgver xfce-spaces)" = "xfce-spaces-$next_version"
grep -Fx "Package: xfce-spaces-$next_version" /usr/share/doc/xfce-spaces/build-info
xbps-pkgdb xfce-spaces
xfce-spaces --help
xbps-remove -y xfce-spaces
test ! -e /usr/bin/xfce-spaces
test ! -e /usr/lib/xfce-spaces
test ! -e /usr/share/applications/xfce-spaces.desktop
test ! -e /usr/share/doc/xfce-spaces
test ! -e /usr/share/licenses/xfce-spaces
if xbps-query xfce-spaces; then
    echo 'Package is still registered after removal' >&2
    exit 1
fi
echo 'XBPS install, native runtime, upgrade and removal passed'
