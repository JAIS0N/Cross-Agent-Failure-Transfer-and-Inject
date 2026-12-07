"""The `pfti` command: one entry point for every experiment (replaces the .bat files).

    pfti doctor                      check Python, packages, Docker, Ollama, the sandbox image
    pfti test [PYTEST ARGS]          run the test suite
    pfti list                        list experiment presets (configs/experiments.toml)
    pfti run NAME [--dry-run]        run a preset: its tests, then its steps; log in logs/NAME.log

    pfti stepc setup                 get InterCode, build the sandbox image, build task lists, test
    pfti stepc dev [--paid]          development tasks, no PFTI, one seed
    pfti stepc freeze [--push]       record model versions, commit, tag the pre-specification
    pfti stepc test [--paid]         the held-out test runs (refuses without the tag)
    pfti stepc analyze               the pre-specified analysis -> results/stepC_test/report.md

Works the same on Windows, macOS and Linux. Run it from anywhere inside the
repository; paths are relative to the repository root. Settings live in
configs/experiments.toml, so a new researcher changes configuration, not code.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

from .paths import CONFIGS, LOGS, ROOT

PY = sys.executable


# ----------------------------------------------------------------- helpers --

def load_dotenv(path: Path | None = None) -> list[str]:
    """Load KEY=VALUE lines from the repository's .env file into the
    environment (values already set in the environment win). .env is in
    .gitignore and is never committed; values are never printed or logged.
    Returns the names loaded."""
    p = path or ROOT / ".env"
    loaded = []
    if not p.is_file():
        return loaded
    for raw in p.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        val = val.strip().strip('"').strip("'")
        if key and val and key not in os.environ:
            os.environ[key] = val
            loaded.append(key)
    return loaded


def _masked(name: str) -> str:
    v = os.environ.get(name, "")
    return "set" if v else "not set"


def load_config(path: Path | None = None) -> dict:
    with open(path or CONFIGS / "experiments.toml", "rb") as f:
        return tomllib.load(f)


class Tee:
    """Run commands, showing their output and appending it to a log file."""

    def __init__(self, log_name: str | None):
        self.log = None
        if log_name:
            LOGS.mkdir(parents=True, exist_ok=True)
            self.log = open(LOGS / f"{log_name}.log", "a", encoding="utf-8")
            self.write(f"\n===== {log_name} started {_dt.datetime.now():%Y-%m-%d %H:%M:%S} =====\n")

    def write(self, text: str):
        sys.stdout.write(text)
        sys.stdout.flush()
        if self.log:
            self.log.write(text)
            self.log.flush()

    def run(self, cmd: list[str], env: dict | None = None, check: bool = True) -> int:
        self.write("$ " + " ".join(cmd) + "\n")
        e = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", **(env or {})}
        p = subprocess.Popen(cmd, cwd=ROOT, env=e, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                             errors="replace")
        for line in p.stdout:
            self.write(line)
        code = p.wait()
        if check and code != 0:
            self.write(f"!! command failed with exit code {code}\n")
            raise SystemExit(code)
        return code

    def py(self, module: str, *args, env=None, check=True) -> int:
        return self.run([PY, "-m", module, *map(str, args)], env=env, check=check)

    def close(self):
        if self.log:
            self.log.close()


def _which(name):
    return shutil.which(name) is not None


def _out(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT,
                              timeout=60).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


# ------------------------------------------------------------------ doctor --

def cmd_doctor(args, cfg):
    ok = True

    def line(good, what, hint=""):
        nonlocal ok
        ok &= bool(good)
        print(f"  [{'ok' if good else '!!'}] {what}" + (f"  -> {hint}" if hint and not good else ""))

    print("PFTI environment check")
    line(sys.version_info >= (3, 11), f"Python {sys.version.split()[0]}", "Python 3.11 or newer")
    for mod in ("openai", "numpy", "scipy", "pandas", "pytest", "yaml"):
        try:
            __import__(mod)
            line(True, f"package {mod}")
        except ImportError:
            line(False, f"package {mod}", 'pip install -e ".[all]"')
    line(_which("git"), "git on PATH", "install Git")
    print(f"  [--] paid-model key PFTI_API_KEY: {_masked('PFTI_API_KEY')}"
          " (only needed for --paid; kept in .env, never committed)")
    hook = ROOT / ".git" / "hooks" / "pre-commit"
    line(hook.exists() and "pfti secret guard" in hook.read_text(errors="ignore"),
         "git pre-commit guard (blocks keys and paper/ in commits)",
         "python tools/install_hooks.py")
    docker = _which("docker") and _out(["docker", "info", "--format", "{{.ServerVersion}}"])
    line(docker, f"Docker daemon {docker or ''}".strip(), "start Docker Desktop (Step C only)")
    img = cfg["stepc"]["image"]
    line(bool(docker and _out(["docker", "image", "inspect", "--format", "{{.Id}}", img])),
         f"sandbox image {img}", "pfti stepc setup")
    line(_which("ollama"), "Ollama on PATH", "install Ollama (local models)")
    if _which("ollama"):
        have = _out(["ollama", "list"])
        for m in cfg["stepc"]["local_models"]:
            line(m in have, f"model {m}", f"ollama pull {m}")
    tasks = ROOT / cfg["stepc"]["tasks_dir"]
    line((tasks / "test.json").exists(), f"Step C task lists in {cfg['stepc']['tasks_dir']}",
         "pfti stepc setup")
    print("\nAll good." if ok else "\nSome items need attention (see the hints).")
    return 0 if ok else 1


# ---------------------------------------------------------------- test/run --

def cmd_test(args, cfg):
    return subprocess.call([PY, "-m", "pytest", "-q", *args.pytest_args], cwd=ROOT)


def cmd_list(args, cfg):
    print("Experiment presets (configs/experiments.toml):\n")
    for name, r in cfg.get("runs", {}).items():
        print(f"  {name:20} {r.get('description', '')}")
    print(f"\n  {'stepc':20} {cfg['stepc']['description']}  (pfti stepc --help)")
    return 0


def cmd_run(args, cfg):
    runs = cfg.get("runs", {})
    if args.name not in runs:
        print(f"Unknown preset {args.name!r}. Try: pfti list")
        return 2
    r = runs[args.name]
    plan = []
    if r.get("tests"):
        plan.append(["pytest", "-q", *r["tests"]])
    plan += [list(map(str, s)) for s in r["steps"]]
    if args.dry_run:
        for p in plan:
            print(f"python -m {' '.join(p)}")
        return 0
    t = Tee(args.name)
    try:
        for p in plan:
            t.py(p[0], *p[1:], env=r.get("env"))
        t.write(f"===== {args.name} done {_dt.datetime.now():%Y-%m-%d %H:%M:%S} =====\n")
    finally:
        t.close()
    return 0


# ------------------------------------------------------------------- stepc --

def _stepc_env(c, paid=False):
    env = {"PFTI_SANDBOX_IMAGE": c["image"]}
    if paid:
        if not os.environ.get("PFTI_API_KEY"):
            raise SystemExit("PFTI_API_KEY is not set. Put it in the file .env in the repository "
                             "(copy .env.example to .env); .env is never committed.")
        env["PFTI_BASE_URL"] = c["paid_base_url"]
    return env


def _runner_args(c, tasks_file, models, modes, seeds, out):
    return ["--tasks-file", tasks_file, "--data-dir", c["build_dir"],
            "--models", ",".join(models), "--modes", ",".join(modes),
            "--seeds", ",".join(map(str, seeds)), "--temperature", c["temperature"],
            "--parse-text-calls", "--run-timeout", c["run_timeout"],
            "--out", out, "--save-traces"]


def stepc_setup(args, c, t):
    src = ROOT / c["intercode_dir"]
    if not src.exists():
        src.parent.mkdir(parents=True, exist_ok=True)
        t.run(["git", "clone", c["intercode_url"], str(src)])
    t.run(["git", "-C", str(src), "checkout", "-q", c["intercode_commit"]])
    t.run(["docker", "build", "-t", c["image"], c["dockerfile_dir"]])
    tasks = ROOT / c["tasks_dir"]
    tasks.mkdir(parents=True, exist_ok=True)
    (tasks / "image_id.txt").write_text(
        _out(["docker", "image", "inspect", "--format", "{{.Id}}", c["image"]]) + "\n")
    t.py("pfti.realenv.build_tasks", "--intercode", c["intercode_dir"], "--image", c["image"],
         "--data", c["build_dir"], "--out", c["tasks_dir"], env=_stepc_env(c))
    t.py("pytest", "-q", *c["tests"], env=_stepc_env(c))
    t.write("Step C setup finished.\n")


def stepc_dev(args, c, t):
    models = [c["paid_model"]] if args.paid else c["local_models"]
    out = c["results_dev"] + ("_paid" if args.paid else "")
    t.py("pfti.bench.run_step23", *_runner_args(c, f"{c['tasks_dir']}/dev.json", models,
                                                 ["off"], c["dev_seeds"], out),
         env=_stepc_env(c, args.paid))


def stepc_test(args, c, t):
    models = [c["paid_model"]] if args.paid else c["local_models"]
    sfx = "_paid" if args.paid else ""
    tasks = f"{c['tasks_dir']}/test.json"
    env = _stepc_env(c, args.paid)
    # main test: none / v2 (frozen) / v1
    t.py("pfti.bench.run_step23", *_runner_args(c, tasks, models, c["modes"], c["seeds"],
                                                 c["results_test"] + sfx), env=env)
    # side comparison (exploratory): corrected v2 on the full-disk tasks only
    if c.get("side_mode") and not getattr(args, "no_side", False):
        t.py("pfti.bench.run_step23",
             *_runner_args(c, tasks, models, [c["side_mode"]], c["seeds"],
                           c["results_side"] + sfx),
             "--only-obstacle", c["side_obstacle"], env=env)


def stepc_freeze(args, c, t):
    prespec = ROOT / c["prespec"]
    if "[DECIDE" in prespec.read_text(encoding="utf-8"):
        raise SystemExit(f"{c['prespec']} still has [DECIDE] items. Settle them first.")
    if _out(["git", "tag", "-l", c["tag"]]) == c["tag"]:
        raise SystemExit(f"The tag {c['tag']} already exists.")
    tasks = ROOT / c["tasks_dir"]
    (tasks / "ollama_models.txt").write_text(_out(["ollama", "list"]) + "\n", encoding="utf-8")
    paths = [c["prespec"], c["tasks_dir"], "pfti", "configs", "docs", "results"]
    t.run(["git", "add", *[p for p in paths if (ROOT / p).exists()]])
    t.run(["git", "commit", "-m", "Step C pre-specification (frozen before test runs)"])
    t.run(["git", "tag", "-a", c["tag"], "-m",
           "Step C pre-specification, frozen before any test run"])
    if args.push:
        t.run(["git", "push", "origin", "HEAD", "--follow-tags"])
    t.write(f"Frozen: tag {c['tag']}. Next: pfti stepc test\n")


def stepc_analyze(args, c, t):
    dirs = [d for d in (c["results_test"], c["results_test"] + "_paid") if (ROOT / d).exists()]
    if not dirs:
        raise SystemExit("No Step C test results yet.")
    side = [d for d in (c["results_side"], c["results_side"] + "_paid") if (ROOT / d).exists()]
    extra = ["--side", *side] if side else []
    t.py("pfti.eval.stepC_analyze", *dirs, *extra, "--tasks", f"{c['tasks_dir']}/test.json",
         "--out", f"{c['results_test']}/report.md")


STEPC = {"setup": stepc_setup, "dev": stepc_dev, "freeze": stepc_freeze,
         "test": stepc_test, "analyze": stepc_analyze}


def cmd_stepc(args, cfg):
    t = Tee(f"stepc_{args.stepc_cmd}" + ("_paid" if getattr(args, "paid", False) else ""))
    try:
        STEPC[args.stepc_cmd](args, cfg["stepc"], t)
    finally:
        t.close()
    return 0


# -------------------------------------------------------------------- main --

def build_parser():
    ap = argparse.ArgumentParser(prog="pfti", description=__doc__.split("\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog="See README.md and docs/ARCHITECTURE.md.")
    ap.add_argument("--config", type=Path, default=None, help="another experiments.toml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", help="check the environment")
    p = sub.add_parser("test", help="run the test suite (extra args go to pytest)")
    p.add_argument("pytest_args", nargs=argparse.REMAINDER)
    sub.add_parser("list", help="list experiment presets")
    p = sub.add_parser("run", help="run an experiment preset")
    p.add_argument("name")
    p.add_argument("--dry-run", action="store_true", help="print the commands only")
    p = sub.add_parser("stepc", help="Step C: held-out confirmation")
    s = p.add_subparsers(dest="stepc_cmd", required=True)
    s.add_parser("setup", help="get InterCode, build image and task lists, run tests")
    for name, h in (("dev", "development tasks, no PFTI"), ("test", "held-out test runs")):
        q = s.add_parser(name, help=h)
        q.add_argument("--paid", action="store_true",
                       help="use the paid model from the config (needs PFTI_API_KEY)")
    q.add_argument("--no-side", action="store_true",
                   help="skip the exploratory side comparison (corrected v2, full-disk tasks)")
    q = s.add_parser("freeze", help="commit and tag the pre-specification")
    q.add_argument("--push", action="store_true", help="also push the commit and tag")
    s.add_parser("analyze", help="pre-specified analysis of the test results")
    return ap


def main(argv=None):
    load_dotenv()
    args = build_parser().parse_args(argv)
    cfg = load_config(args.config)
    handler = {"doctor": cmd_doctor, "test": cmd_test, "list": cmd_list,
               "run": cmd_run, "stepc": cmd_stepc}[args.cmd]
    return handler(args, cfg) or 0


if __name__ == "__main__":
    sys.exit(main())
