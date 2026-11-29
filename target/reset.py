"""Restart Juice Shop to wipe accounts/orders and restore stock."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    compose = ["docker", "compose", "--project-directory", str(ROOT)]
    subprocess.run(compose + ["restart", "juice-shop"], check=True)
    subprocess.run(compose + ["up", "-d", "--wait", "juice-shop"], check=True)
    sys.exit(subprocess.call([sys.executable, str(ROOT / "target" / "check_testbed.py"),
                              "--wait", "60"]))


if __name__ == "__main__":
    main()
