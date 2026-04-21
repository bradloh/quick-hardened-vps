#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import os
import shutil
import ssl
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).parent.parent.parent
DISTROS_PATH = REPO_ROOT / "distros.yaml"
IMAGES_DIR = REPO_ROOT / "test" / "images"
STATE_FILE = REPO_ROOT / "test" / "tmp" / "vm-session.json"
CONTAINER_NAME = "shipyard-vm-session"
DEFAULT_IMAGE = "shipyard"
DEFAULT_SSH_PORT = 2222


def _checksum_path(distro_id: str, checksum_url: str) -> Path:
    return IMAGES_DIR / f"{distro_id}-{Path(checksum_url).name}"


def _runtime() -> str:
    configured = os.environ.get("CONTAINER", "auto").strip().lower()
    if configured in ("", "auto"):
        for candidate in ("podman", "docker"):
            if shutil.which(candidate):
                return candidate
        raise ValueError("No container runtime found. Install podman or docker.")
    if configured in ("podman", "docker"):
        if shutil.which(configured):
            return configured
        raise ValueError(f"Configured runtime '{configured}' is not installed.")
    raise ValueError("CONTAINER must be one of: auto, podman, docker")


def _run(cmd: list[str], *, check: bool = True, capture_output: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=check, capture_output=capture_output, text=True)


def _container_exists() -> bool:
    result = _run([_runtime(), "container", "exists", CONTAINER_NAME], check=False)
    return result.returncode == 0


def _container_running() -> bool:
    if not _container_exists():
        return False
    result = _run(
        [_runtime(), "inspect", "-f", "{{.State.Running}}", CONTAINER_NAME],
        check=False,
    )
    return result.returncode == 0 and result.stdout.strip() == "true"


def _read_state() -> dict | None:
    if not STATE_FILE.exists():
        return None
    try:
        return json.loads(STATE_FILE.read_text())
    except json.JSONDecodeError:
        return None


def _clear_state() -> None:
    STATE_FILE.unlink(missing_ok=True)


def _host_path(container_path: str) -> str:
    if container_path.startswith("/work/"):
        return str(REPO_ROOT / container_path.removeprefix("/work/"))
    return container_path


def _container_path(host_path: Path) -> str:
    try:
        rel = host_path.resolve().relative_to(REPO_ROOT.resolve())
        return f"/work/{rel}"
    except ValueError:
        raise ValueError(f"yaml_path must be inside the repo root: {host_path}")


def _ensure_no_active_vm() -> None:
    if _container_running():
        raise ValueError("a VM session is already running; use 'vm status' or 'vm delete'")
    if _container_exists() and not _container_running():
        _run([_runtime(), "rm", CONTAINER_NAME], check=False)
        _clear_state()


def _kvm_args(allow_emulation: bool) -> list[str]:
    if Path("/dev/kvm").exists():
        return ["--device", "/dev/kvm"]
    if allow_emulation:
        return []
    raise RuntimeError(
        "/dev/kvm not found on host — KVM is required. "
        "Pass --emulation to use software emulation (very slow)."
    )


def _image_for(yaml_path: Path, override: Path | None) -> Path:
    return override if override is not None else IMAGES_DIR / f"{yaml_path.stem}-cloudimg.qcow2"


def _start_vm(yaml_path: Path, ssh_port: int, allow_emulation: bool, base_image: Path | None = None) -> dict:
    _ensure_no_active_vm()
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    _clear_state()

    cmd = [
        _runtime(), "run", "-d",
        "--name", CONTAINER_NAME,
        "--network", "host",
        "-v", f"{REPO_ROOT}:/work:z",
        *_kvm_args(allow_emulation),
        "-w", "/work",
        DEFAULT_IMAGE,
        "python3", "test/vm/worker.py",
        _container_path(yaml_path),
        "--state-file", "/work/test/tmp/vm-session.json",
        "--ssh-port", str(ssh_port),
    ]
    if allow_emulation:
        cmd.append("--allow-emulation")
    if base_image is not None:
        cmd += ["--base-image", _container_path(base_image)]

    result = _run(cmd, check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "failed to start VM container")

    print("Initializing VM...")
    deadline = time.monotonic() + 600
    last_message = None
    while time.monotonic() < deadline:
        state = _read_state()
        if state:
            message = str(state.get("message") or "").strip()
            if message and message != last_message:
                print(f"=== {message} ===")
                last_message = message
        if state and state.get("status") == "ready":
            return state
        if state and state.get("status") == "error":
            msg = str(state.get("error") or "unknown worker error")
            _delete_vm(force=True)
            raise RuntimeError(f"VM worker failed: {msg}")
        if not _container_running():
            logs = _run([_runtime(), "logs", CONTAINER_NAME], check=False)
            _delete_vm(force=True)
            detail = logs.stdout.strip() or logs.stderr.strip() or "container exited before ready"
            raise RuntimeError(detail)
        time.sleep(1)

    _delete_vm(force=True)
    raise RuntimeError("timed out waiting for VM to become ready")


def _delete_vm(*, force: bool = False) -> None:
    state = _read_state() or {}
    tmp_dir = str(state.get("tmp_dir") or "")

    if _container_exists():
        cmd = [_runtime(), "rm", "-f", CONTAINER_NAME] if force or _container_running() else [_runtime(), "rm", CONTAINER_NAME]
        _run(cmd, check=False)

    _clear_state()
    if tmp_dir:
        shutil.rmtree(_host_path(tmp_dir), ignore_errors=True)


def _print_status() -> int:
    running = _container_running()
    state = _read_state()
    if not running and not state:
        print("No VM session is active.")
        return 0

    if not running and state:
        print("VM state file exists but container is not running (stale state).")
        print("Run: just vm delete")
        return 1

    assert state is not None
    print("VM session is active.")
    print(f"Cloud-init: {state.get('yaml_path')}")
    print(f"User:       {state.get('username')}")
    key = _host_path(str(state.get("test_key_path", "")))
    port = state.get("ssh_port", DEFAULT_SSH_PORT)
    user = state.get("username", "user")
    print(f"SSH:        ssh -A -i {key} -p {port} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null {user}@127.0.0.1")
    print(f"Log:        {_host_path(str(state.get('qemu_log', '')))}")
    return 0


def _ssh_into_vm(state: dict) -> int:
    key = _host_path(str(state["test_key_path"]))
    user = str(state["username"])
    port = int(state.get("ssh_port", DEFAULT_SSH_PORT))
    cmd = [
        "ssh", "-A",
        "-i", key,
        "-p", str(port),
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        f"{user}@127.0.0.1",
    ]
    agent_out = subprocess.check_output(["ssh-agent", "-s"], text=True)
    env = os.environ.copy()
    for line in agent_out.splitlines():
        if "=" in line and ";" in line:
            k, v = line.split(";", 1)[0].split("=", 1)
            env[k.strip()] = v.strip()
    subprocess.run(["ssh-add", "-q", key], env=env, stdin=subprocess.DEVNULL, capture_output=True)
    try:
        return subprocess.call(cmd, env=env)
    finally:
        subprocess.run(["ssh-agent", "-k"], env=env, capture_output=True)


def cmd_shell(args: argparse.Namespace) -> int:
    yaml_path = Path(args.yaml_path)
    base_image = Path(args.image) if args.image else None
    state = _read_state()

    if state is None or not _container_running():
        image = _image_for(yaml_path, base_image)
        print(f"Cloud-init: {yaml_path}")
        print(f"Base image: {image}")
        state = _start_vm(yaml_path, args.ssh_port, args.emulation, base_image)
    else:
        active = state.get("yaml_path")
        if active and active != _container_path(yaml_path):
            raise ValueError(
                f"a VM for '{active}' is already running; delete it before starting another"
            )

    ssh_rc = _ssh_into_vm(state)
    if ssh_rc != 0:
        print(f"SSH exited with code {ssh_rc}.")

    if not sys.stdin.isatty():
        print("No interactive stdin; keeping VM running.")
        print("Run: just vm status  or  just vm delete")
        return 0

    answer = input("Delete VM now? [y/N]: ").strip().lower()
    if answer in {"y", "yes"}:
        _delete_vm(force=True)
        print("VM deleted.")
    else:
        print("VM kept running. Run: just vm status  or  just vm delete")
    return 0


def cmd_test(args: argparse.Namespace) -> int:
    _ensure_no_active_vm()
    yaml_path = Path(args.yaml_path)
    base_image = Path(args.image) if args.image else None
    image = _image_for(yaml_path, base_image)

    print(f"Cloud-init: {yaml_path}")
    print(f"Base image: {image}")

    cmd = [
        _runtime(), "run", "--rm",
        "--network", "host",
        "-v", f"{REPO_ROOT}:/work:z",
        *_kvm_args(args.emulation),
        "-w", "/work",
        DEFAULT_IMAGE,
        "pytest", "test/test_vm_base.py", "-v", "-s",
        "--basetemp=/work/test/tmp/vm-run",
        f"--yaml-path={_container_path(yaml_path)}",
    ]
    if base_image is not None:
        cmd.append(f"--base-image={_container_path(base_image)}")

    return subprocess.call(cmd)


def cmd_image(args: argparse.Namespace) -> int:
    runtime = _runtime()
    cmd = [runtime, "build", "-f", "test/Containerfile", "-t", args.tag, "."]
    print(f"Building container image '{args.tag}' with {runtime}...")
    return subprocess.call(cmd, cwd=REPO_ROOT)


def cmd_delete(_: argparse.Namespace) -> int:
    if not _container_exists() and not STATE_FILE.exists():
        print("No VM session is active.")
        return 0
    _delete_vm(force=True)
    print("VM deleted.")
    return 0


def cmd_status(_: argparse.Namespace) -> int:
    return _print_status()


def cmd_setup(_: argparse.Namespace) -> int:
    return subprocess.call([sys.executable, str(REPO_ROOT / "test" / "vm" / "setup.py")])


def cmd_check(_: argparse.Namespace) -> int:
    distros = yaml.safe_load(DISTROS_PATH.read_text())
    stale = []
    context = ssl.create_default_context()

    for family, targets in distros.items():
        for target in targets:
            distro_id = f"{family}{target['version']}"
            url = target["vm_image_checksum_url"]
            sums_path = _checksum_path(distro_id, url)

            if not sums_path.exists():
                print(f"{distro_id}: no local {sums_path.name} (run: just vm setup)")
                stale.append(distro_id)
                continue

            try:
                with urllib.request.urlopen(url, context=context, timeout=30) as resp:
                    remote = resp.read().decode()
            except Exception as e:
                print(f"{distro_id}: fetch failed: {e}")
                stale.append(distro_id)
                continue

            local = sums_path.read_text()
            if remote.strip() == local.strip():
                print(f"{distro_id}: up to date")
            else:
                print(f"{distro_id}: STALE (re-run: just vm setup)")
                stale.append(distro_id)

    return 1 if stale else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="VM session manager")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("setup", help="Download cloud images (one-time)").set_defaults(func=cmd_setup)

    shell_p = sub.add_parser("shell", help="Start VM and open an interactive SSH shell")
    shell_p.add_argument("yaml_path", help="Path to rendered cloud-init YAML")
    shell_p.add_argument("--image", default=None, metavar="PATH", help="Base disk image (default: derived from yaml filename)")
    shell_p.add_argument("--ssh-port", type=int, default=DEFAULT_SSH_PORT)
    shell_p.add_argument("--emulation", action="store_true", default=False, help="Allow software emulation when KVM is unavailable (very slow)")
    shell_p.set_defaults(func=cmd_shell)

    test_p = sub.add_parser("test", help="Run VM integration tests (ephemeral container)")
    test_p.add_argument("yaml_path", help="Path to rendered cloud-init YAML")
    test_p.add_argument("--image", default=None, metavar="PATH", help="Base disk image (default: derived from yaml filename)")
    test_p.add_argument("--ssh-port", type=int, default=DEFAULT_SSH_PORT)
    test_p.add_argument("--emulation", action="store_true", default=False, help="Allow software emulation when KVM is unavailable (very slow)")
    test_p.set_defaults(func=cmd_test)

    image_p = sub.add_parser("image", help="Build VM container image")
    image_p.add_argument("--tag", default=DEFAULT_IMAGE, help=f"Image tag (default: {DEFAULT_IMAGE})")
    image_p.set_defaults(func=cmd_image)

    sub.add_parser("check", help="Re-fetch checksum manifests and report stale images").set_defaults(func=cmd_check)
    sub.add_parser("status", help="Show active VM session status").set_defaults(func=cmd_status)
    sub.add_parser("delete", help="Stop and delete active VM session").set_defaults(func=cmd_delete)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
