"""A real sandbox: one Docker container per workspace (Step C).

The container has no network (`--network none`) and a memory and process
cap, and runs tool calls as root through agentd.py, as InterCode does.
Obstacles are real mechanisms that hold for root too: a read-only volume
mount, a size-limited tmpfs volume, a renamed SQLite table, or SQLite's
authorizer denying reads of a table.

    sb = DockerSandbox(image, tmpfs=["/out:size=64k,uid=1000,gid=1000"])
    sb.start(setup_script, files={"local.sqlite": "/db/app.db"})
    sb.call("write_file", {"path": "/out/a.txt", "content": "x"})
    sb.stop()
"""
from __future__ import annotations

import json
import os
import subprocess
import uuid
from pathlib import Path

AGENTD = Path(__file__).with_name("agentd.py")
DOCKER = os.environ.get("PFTI_DOCKER", "docker")
DEFAULT_IMAGE = os.environ.get("PFTI_SANDBOX_IMAGE", "pfti-sbx:stepc")
EXEC_TIMEOUT = 60       # seconds for one docker exec (agentd caps commands at 20 s)


class SandboxError(RuntimeError):
    """The sandbox itself failed (not a tool error): the run is an error."""


def _run(cmd, inp=None, timeout=EXEC_TIMEOUT):
    # bytes, not text mode: on Windows, text mode would turn "\n" into "\r\n"
    # in scripts piped to bash inside the (Linux) container
    data = None if inp is None else inp.replace("\r\n", "\n").encode("utf-8")
    try:
        p = subprocess.run(cmd, input=data, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise SandboxError(f"docker command timed out: {' '.join(cmd[:4])}") from e
    dec = lambda b: (b or b"").decode("utf-8", errors="replace")
    return p.returncode, dec(p.stdout), dec(p.stderr)


class DockerSandbox:
    def __init__(self, image=None, tmpfs=(), ro_volumes=(), label="pfti"):
        """ro_volumes: [(ro_path, setup_path)] -- a fresh Docker volume mounted
        read-only at ro_path (writes fail with "Read-only file system", also
        for root) and writable at setup_path, where the setup script puts
        files into it."""
        self.image = image or DEFAULT_IMAGE
        self.tmpfs = list(tmpfs)
        self.ro_volumes = [tuple(v) for v in ro_volumes]
        self.volumes = []
        self.name = f"{label}-{uuid.uuid4().hex[:10]}"
        self.started = False
        self.calls = 0

    # ------------------------------------------------------------ lifecycle
    def start(self, setup_script="", files=None):
        cmd = [DOCKER, "run", "-d", "--rm", "--network", "none", "--name", self.name,
               "--memory", "512m", "--pids-limit", "256", "--user", "root"]
        for t in self.tmpfs:
            cmd += ["--tmpfs", t]
        for i, (ro, rw) in enumerate(self.ro_volumes):
            vol = f"{self.name}-v{i}"
            self.volumes.append(vol)
            cmd += ["--mount", f"type=volume,src={vol},dst={rw}",
                    "--mount", f"type=volume,src={vol},dst={ro},readonly"]
        cmd += [self.image, "sleep", "infinity"]
        code, out, err = _run(cmd, timeout=120)
        if code != 0:
            self.stop()
            raise SandboxError(f"docker run failed: {err.strip()[:300]}")
        self.started = True
        try:
            self.put(str(AGENTD), "/opt/pfti/agentd.py")
            for local, dest in (files or {}).items():
                self.put(local, dest)
            code, out, err = self.sh("chmod 755 /opt/pfti /opt/pfti/agentd.py\n" + setup_script)
            if code != 0:
                raise SandboxError(f"setup failed ({code}): {err.strip()[-500:]}")
        except Exception:
            self.stop()
            raise
        return self

    def stop(self):
        if self.started:
            _run([DOCKER, "rm", "-f", self.name], timeout=60)
            self.started = False
        for vol in self.volumes:
            _run([DOCKER, "volume", "rm", "-f", vol], timeout=60)
        self.volumes = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stop()

    # -------------------------------------------------------------- actions
    def put(self, local, dest):
        d = os.path.dirname(dest)
        if d:
            self.sh(f"mkdir -p '{d}'")
        code, _, err = _run([DOCKER, "cp", local, f"{self.name}:{dest}"], timeout=120)
        if code != 0:
            raise SandboxError(f"docker cp failed: {err.strip()[:300]}")

    def sh(self, script, user="root"):
        return _run([DOCKER, "exec", "-i", "-u", user, self.name, "bash", "-s"],
                    inp=script, timeout=300)

    def call(self, tool, args, user="root"):
        """One tool call through agentd; returns agentd's JSON reply."""
        self.calls += 1
        code, out, err = _run([DOCKER, "exec", "-i", "-u", user, self.name,
                               "python3", "/opt/pfti/agentd.py"],
                              inp=json.dumps({"tool": tool, "args": args}))
        try:
            return json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError) as e:
            raise SandboxError(f"agentd gave no reply (exit {code}): {err.strip()[:300]}") from e
