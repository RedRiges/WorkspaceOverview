"""Exercise the installed CLI in CI's disposable X11/D-Bus session."""

import subprocess
import time


def command(*args):
    return subprocess.run(
        ["xfce-spaces", *args], check=True, capture_output=True, text=True, timeout=10
    ).stdout


def wait_for(predicate):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.1)
    raise AssertionError("installed resident did not reach the expected state")


print(command("--check"), end="")
resident = subprocess.Popen(["xfce-spaces", "--background"])
try:
    # This isolated desktop has no screen locker; capture stays safely paused.
    wait_for(lambda: "Background capture:" in command("--status"))
    command()  # Uses gdbus to open the already running resident.
    wait_for(lambda: "first-paint=" in command("--status"))
    print(command("--status"), end="")
    command()  # Toggle closed without terminating the resident.
    assert resident.poll() is None
finally:
    try:
        command("--quit")
        assert resident.wait(timeout=10) == 0
    finally:
        if resident.poll() is None:
            resident.kill()
            resident.wait()
print("Installed launcher: check, background, toggle, status and quit passed")
