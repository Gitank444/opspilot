"""Start the OpsPilot API and dashboard with one command: python run.py"""

import argparse
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
START_TIMEOUT_S = 90


def port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        return probe.connect_ex((HOST, port)) != 0


def wait_until_ready(url: str, process: subprocess.Popen[bytes]) -> bool:
    deadline = time.monotonic() + START_TIMEOUT_S
    while time.monotonic() < deadline and process.poll() is None:
        try:
            with urllib.request.urlopen(url, timeout=2):  # noqa: S310 - fixed localhost URL
                return True
        except (urllib.error.URLError, OSError):
            time.sleep(0.3)
    return False


def stop(processes: list[subprocess.Popen[bytes]]) -> None:
    for process in processes:
        if process.poll() is None:
            process.terminate()
    for process in processes:
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()


def main() -> int:
    parser = argparse.ArgumentParser(description="Start the OpsPilot API and dashboard.")
    parser.add_argument("--no-browser", action="store_true", help="Do not open a browser window.")
    args = parser.parse_args()
    try:
        from opspilot.config import get_settings
    except ModuleNotFoundError as exc:
        print(f"Missing package: {exc.name}. Install the project first: pip install -e .")
        return 1
    settings = get_settings()
    api_port, ui_port = settings.api_port, settings.dashboard_port
    for port, variable in (
        (api_port, "OPSPILOT_API_PORT"),
        (ui_port, "OPSPILOT_DASHBOARD_PORT"),
    ):
        if not port_is_free(port):
            print(f"Port {port} is already in use. Close that program or set {variable} in .env.")
            return 1

    api_url, ui_url = f"http://{HOST}:{api_port}", f"http://{HOST}:{ui_port}"
    environment = {**os.environ, "OPSPILOT_API_URL": api_url}
    processes: list[subprocess.Popen[bytes]] = []
    try:
        for name, health, command in (
            (
                "API",
                f"{api_url}/api/health",
                [
                    "uvicorn",
                    "opspilot.api.app:create_app",
                    "--factory",
                    "--host",
                    HOST,
                    "--port",
                    str(api_port),
                    "--log-level",
                    "warning",
                ],
            ),
            (
                "Dashboard",
                f"{ui_url}/_stcore/health",
                [
                    "streamlit",
                    "run",
                    str(ROOT / "dashboard" / "app.py"),
                    "--server.address",
                    HOST,
                    "--server.port",
                    str(ui_port),
                    "--server.headless",
                    "true",
                ],
            ),
        ):
            process = subprocess.Popen(  # noqa: S603 - fixed command
                [sys.executable, "-m", *command], cwd=ROOT, env=environment
            )
            processes.append(process)
            if not wait_until_ready(health, process):
                print(f"{name} did not start. See the messages above.")
                return 1
            print(f"{name} is ready", flush=True)
        print(
            f"\nOpsPilot is running at {ui_url}  (API docs: {api_url}/docs)\nCtrl+C to stop.",
            flush=True,
        )
        if not args.no_browser:
            webbrowser.open(ui_url)
        while all(process.poll() is None for process in processes):
            time.sleep(0.5)
        print("One of the servers stopped, shutting down.")
        return 1
    except KeyboardInterrupt:
        print("\nStopping.")
        return 0
    finally:
        stop(processes)


if __name__ == "__main__":
    sys.exit(main())
