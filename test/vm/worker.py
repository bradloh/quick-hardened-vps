#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import shutil
import signal
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "test"))

from vm.harness import VMHarness  # noqa: E402


def _write_state(state_file: Path, payload: dict) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = state_file.with_suffix(state_file.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    tmp.replace(state_file)


def main() -> int:
    parser = argparse.ArgumentParser(description="Detached VM worker process")
    parser.add_argument("yaml_path", type=Path, help="Path to rendered cloud-init YAML")
    parser.add_argument("--state-file", type=Path, required=True)
    parser.add_argument("--ssh-port", type=int, default=2222)
    parser.add_argument("--allow-emulation", action="store_true", default=False)
    parser.add_argument("--base-image", type=Path, default=None, metavar="PATH")
    args = parser.parse_args()

    state_file = args.state_file
    run_tmp = Path(tempfile.mkdtemp(prefix="run-", dir=REPO_ROOT / "test" / "tmp"))

    state_payload = {
        "status": "starting",
        "yaml_path": str(args.yaml_path),
        "tmp_dir": str(run_tmp),
        "ssh_port": args.ssh_port,
        "message": "Starting VM worker",
    }
    _write_state(state_file, state_payload)

    def _status(message: str) -> None:
        print(f"=== {message} ===", flush=True)
        state_payload["message"] = message
        _write_state(state_file, state_payload)

    harness = VMHarness(
        yaml_path=args.yaml_path,
        tmp_dir=run_tmp,
        ssh_port=args.ssh_port,
        status_cb=_status,
        allow_emulation=args.allow_emulation,
        base_image=args.base_image,
    )

    stopping = False

    def _request_stop(_signum: int, _frame) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)

    try:
        harness.setup()
        _write_state(
            state_file,
            {
                "status": "ready",
                "yaml_path": str(args.yaml_path),
                "message": "VM ready",
                "username": harness.username,
                "ssh_port": harness.ssh_port,
                "test_key_path": str(harness.test_key_path),
                "qemu_log": str(harness.qemu_log),
                "tmp_dir": str(run_tmp),
            },
        )

        while not stopping:
            time.sleep(1)

        return 0
    except Exception as exc:
        _write_state(
            state_file,
            {
                "status": "error",
                "yaml_path": str(args.yaml_path),
                "error": str(exc),
                "message": "VM worker failed",
                "tmp_dir": str(run_tmp),
            },
        )
        raise
    finally:
        harness.teardown()
        shutil.rmtree(run_tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
