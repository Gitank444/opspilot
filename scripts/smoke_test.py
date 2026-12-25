"""Starts the public demo like the host does and opens real browser sessions over its websocket.

python scripts/smoke_test.py [--visitors 5] [--max-mb 900]
The memory limit is only checked on Linux.
"""

import argparse
import asyncio
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from streamlit.proto.BackMsg_pb2 import BackMsg
from streamlit.proto.ForwardMsg_pb2 import ForwardMsg
from websockets.asyncio.client import ClientConnection, connect
from websockets.typing import Subprotocol

ROOT = Path(__file__).resolve().parent.parent
START_TIMEOUT_S = 90
FONT = "/app/static/fonts/archivo-expanded-800.woff2"


def fetch(url: str) -> int:
    try:
        with urllib.request.urlopen(url, timeout=5) as response:  # noqa: S310 - localhost
            return int(response.status)
    except (urllib.error.URLError, OSError):
        return 0


async def visit(connection: ClientConnection) -> str:
    """Load the page once and return everything it sent."""
    request = BackMsg()
    request.rerun_script.query_string = ""
    await connection.send(request.SerializeToString())
    page = ""
    while True:
        data = await asyncio.wait_for(connection.recv(), START_TIMEOUT_S)
        message = ForwardMsg()
        message.ParseFromString(data if isinstance(data, bytes) else data.encode())
        page += str(message)
        if message.WhichOneof("type") == "script_finished":
            return page


async def visit_all(port: int, visitors: int) -> list[str]:
    url = f"ws://127.0.0.1:{port}/_stcore/stream"
    connections = [
        await connect(url, subprotocols=[Subprotocol("streamlit")], max_size=None)
        for _ in range(visitors)
    ]
    pages = await asyncio.gather(*(visit(c) for c in connections))
    for connection in connections:
        await connection.close()
    return list(pages)


def peak_memory_mb(pid: int) -> float | None:
    status = Path(f"/proc/{pid}/status")
    if not status.exists():
        return None
    line = next(x for x in status.read_text().splitlines() if x.startswith("VmHWM"))
    return int(line.split()[1]) / 1024


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--visitors", type=int, default=5)
    parser.add_argument("--max-mb", type=float, default=900)
    args = parser.parse_args()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    command = ["streamlit", "run", "streamlit_app.py", "--server.headless", "true"]
    command += ["--server.port", str(port), "--server.address", "127.0.0.1"]
    problems = []
    with tempfile.TemporaryFile() as log:
        app = subprocess.Popen(  # noqa: S603 - fixed command
            [sys.executable, "-m", *command],
            cwd=ROOT,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            base = f"http://127.0.0.1:{port}"
            deadline = time.monotonic() + START_TIMEOUT_S
            while fetch(f"{base}/_stcore/health") != 200:
                if app.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("Streamlit did not start.")
                time.sleep(0.3)
            if fetch(base + FONT) != 200:
                problems.append("The bundled font is not served.")
            for page in asyncio.run(visit_all(port, args.visitors)):
                if "All systems normal" not in page or "Public demo" not in page:
                    problems.append("A visitor did not get the overview page.")
            memory = peak_memory_mb(app.pid)
            if memory is not None:
                print(f"Peak memory with {args.visitors} visitors: {memory:.0f} MB")
                if memory > args.max_mb:
                    problems.append(f"More than {args.max_mb:.0f} MB of memory used.")
        except (RuntimeError, OSError, TimeoutError) as exc:
            problems.append(str(exc) or type(exc).__name__)
        finally:
            app.terminate()
            app.wait(15)
        if problems:
            log.seek(0)
            print(log.read().decode(errors="replace")[-4000:])
    print("\n".join(problems) or f"Smoke test passed with {args.visitors} visitors.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
