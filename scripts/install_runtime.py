"""Install M1 runtime requirements without changing machine-wide pip settings."""
import os
from pathlib import Path
import subprocess
import sys

REQUIREMENTS = Path(__file__).resolve().parents[1] / "requirements.txt"
OFFICIAL_INDEX = "https://pypi.org/simple"


def clean_pip_environment():
    # Ignore pip config files and index overrides only for the fallback child
    # process. Keep system proxy and TLS settings; never disable verification.
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith("PIP_") or k.upper() in {"PIP_CERT", "PIP_PROXY"}}
    env["PIP_CONFIG_FILE"] = os.devnull
    return env


def install_runtime():
    if sys.version_info[:2] != (3, 12):
        print("Python 3.12 is required for M1. Rename the existing .venv folder and retry with py -3.12.", flush=True)
        return 1
    command = [sys.executable, "-m", "pip", "--disable-pip-version-check", "--no-input",
               "install", "--timeout", "20", "--retries", "1", "-r", str(REQUIREMENTS)]
    clean = clean_pip_environment()
    # This succeeds without contacting a package server when dependencies are
    # already satisfied, even if the configured mirror is no longer reachable.
    print("Checking installed runtime dependencies (offline)...", flush=True)
    offline = subprocess.run(command + ["--no-index"], env=clean, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT)
    if offline.returncode == 0:
        print("Runtime dependencies are ready.", flush=True)
        return 0
    print("Installing missing dependencies using your configured pip index...", flush=True)
    if subprocess.run(command).returncode == 0:
        return 0
    print("Configured index failed. Retrying with official PyPI (temporary settings only)...", flush=True)
    result = subprocess.run(command + ["--index-url", OFFICIAL_INDEX], env=clean)
    if result.returncode != 0:
        print("Dependency installation failed on both attempts. Check network/proxy access to pypi.org and files.pythonhosted.org; see pip errors above.", flush=True)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(install_runtime())
