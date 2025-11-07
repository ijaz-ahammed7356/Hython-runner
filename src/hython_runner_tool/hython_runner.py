"""Launch Hython as a subprocess to run the Houdini .hip template and execute /out nodes.

This module provides `run_template` which executes Hython with a wrapper script that
loads the hip file and triggers nodes named preprocess/process/postprocess depending on flags.
"""
import subprocess
import threading
import shlex
from pathlib import Path
from typing import Iterable, Callable


def stream_process_output(proc: subprocess.Popen, on_line: Callable[[str], None]):
    """Read lines from process stdout/stderr and call on_line callback."""
    def reader(stream):
        for raw in iter(stream.readline, b""):
            try:
                line = raw.decode('utf-8', errors='replace')
            except Exception:
                line = str(raw)
            on_line(line)
        stream.close()

    threads = []
    for s in (proc.stdout, proc.stderr):
        t = threading.Thread(target=reader, args=(s,), daemon=True)
        t.start()
        threads.append(t)
    return threads


def run_template(hython_exe: str, hip_path: str, runner_script: str, stages: Iterable[str], on_log: Callable[[str], None], timeout: int = None, usd_path: str | None = None, proc_container: dict | None = None):
    """Run Hython, passing hip_path and comma-separated stages to the runner_script.

    on_log: callback receiving log lines
    Returns process exit code
    """
    hip = Path(hip_path)
    if not hip.exists():
        raise FileNotFoundError(f".hip file not found: {hip}")

    # Pass hip path, stages CSV, and optional USD path argument to the runner script
    cmd = [hython_exe, runner_script, str(hip), ",".join(stages)]
    if usd_path:
        cmd.append(str(usd_path))

    on_log(f"Launching Hython: {' '.join(shlex.quote(p) for p in cmd)}\n")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    # expose process to caller if requested (used to implement stop/kill)
    if proc_container is not None:
        try:
            proc_container['proc'] = proc
        except Exception:
            pass

    threads = stream_process_output(proc, on_log)

    try:
        rc = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        on_log("Hython timed out and was killed.\n")
        rc = -1

    # join reader threads briefly
    for t in threads:
        t.join(timeout=0.1)

    on_log(f"Hython exit code: {rc}\n")
    return rc
