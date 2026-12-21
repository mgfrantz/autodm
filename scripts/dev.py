"""Run both development servers in separate POSIX process groups."""

import os
import signal
import subprocess
import time
from contextlib import suppress


def stop(signum, frame):
    raise SystemExit(128 + signum)


def main():
    servers = []
    signal.signal(signal.SIGTERM, stop)
    try:
        servers.append(subprocess.Popen(["backend"], start_new_session=True))
        servers.append(subprocess.Popen(
            ["npm", "run", "dev"], cwd="frontend", start_new_session=True
        ))
        while True:
            for server in servers:
                if server.poll() is not None:
                    return server.returncode
            time.sleep(0.2)
    except KeyboardInterrupt:
        return 0
    finally:
        # Both Make and uv can forward the same terminal interrupt.
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        for server in servers:
            with suppress(ProcessLookupError):
                os.killpg(server.pid, signal.SIGTERM)
        for server in servers:
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(server.pid, signal.SIGKILL)
                server.wait()


if __name__ == "__main__":
    raise SystemExit(main())
