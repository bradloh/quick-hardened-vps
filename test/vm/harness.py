"""VMHarness — lifecycle manager for QEMU VM integration tests.

Owns the full VM lifecycle: load cloud-init → build disk images → launch QEMU →
wait for SSH + cloud-init → provide SSH helpers → teardown.

Not coupled to pytest; usable standalone for scripting.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent.parent  # test/vm/ → test/ → repo root
IMAGES_DIR = REPO_ROOT / "test" / "images"
DISTROS_PATH = REPO_ROOT / "distros.yaml"


def _base_image_for(yaml_path: Path) -> Path:
    return IMAGES_DIR / f"{yaml_path.stem}-cloudimg.qcow2"


def _distro_from_yaml_path(yaml_path: Path) -> str | None:
    match = re.match(r"^[a-z]+", yaml_path.stem)
    return match.group(0) if match else None


def _target_metadata_from_yaml_path(
    yaml_path: Path,
    distros_path: Path = DISTROS_PATH,
) -> tuple[str | None, dict | None]:
    distro_guess = _distro_from_yaml_path(yaml_path)
    if not distros_path.exists():
        return distro_guess, None

    import yaml  # noqa: PLC0415

    distros = yaml.safe_load(distros_path.read_text()) or {}
    distro_id = yaml_path.stem
    for distro, targets in distros.items():
        for target in targets:
            if f"{distro}{target['version']}" == distro_id:
                return distro, target
    return distro_guess, None


def _primary_username(doc: dict) -> str:
    for entry in doc.get("users", []):
        if isinstance(entry, dict) and "name" in entry:
            return entry["name"]
    raise ValueError("no primary user found in cloud-init users list")


def _locale_from_doc(doc: dict) -> str | None:
    return doc.get("locale")


def _timezone_from_doc(doc: dict) -> str:
    return doc.get("timezone", "UTC")


def _log_reader_group_for_lineage(lineage: str | None) -> str | None:
    groups = {
        "debian": "adm",
        "rpm": "systemd-journal",
    }
    return groups.get(lineage)


def _firewall_backend_for_lineage(lineage: str | None) -> str | None:
    backends = {
        "debian": "ufw",
        "rpm": "firewalld",
    }
    return backends.get(lineage)


def _auto_update_backend_for_lineage(lineage: str | None) -> str | None:
    backends = {
        "debian": "unattended-upgrades",
        "rpm": "dnf-automatic",
    }
    return backends.get(lineage)



class VMHarness:
    def __init__(
        self,
        yaml_path: Path | str,
        tmp_dir: Path,
        ssh_port: int = 2222,
        ssh_timeout: int = 300,
        status_cb: Callable[[str], None] | None = None,
        allow_emulation: bool = False,
        base_image: Path | str | None = None,
    ):
        self.yaml_path = Path(yaml_path)
        self.tmp_dir = Path(tmp_dir)
        self.ssh_port = ssh_port
        self.ssh_timeout = ssh_timeout
        self._status_cb = status_cb
        self.allow_emulation = allow_emulation
        self.base_image = Path(base_image) if base_image is not None else _base_image_for(self.yaml_path)
        self._distro, self._target = _target_metadata_from_yaml_path(self.yaml_path)
        self._lineage = self._target.get("lineage") if self._target else None

        self._username: str | None = None
        self._locale: str | None = None
        self._timezone: str | None = None
        self._cloud_init_text: str | None = None
        self._test_key: Path | None = None
        self._root_img: Path | None = None
        self._seed_img: Path | None = None
        self._qemu_log: Path | None = None
        self._qemu_proc: subprocess.Popen | None = None  # type: ignore[type-arg]

    # -----------------------------------------------------------------------
    # Properties
    # -----------------------------------------------------------------------

    @property
    def username(self) -> str:
        assert self._username is not None, "setup() not called"
        return self._username

    @property
    def distro(self) -> str | None:
        return self._distro

    @property
    def lineage(self) -> str | None:
        return self._lineage

    @property
    def locale(self) -> str | None:
        return self._locale

    @property
    def timezone(self) -> str:
        assert self._timezone is not None, "setup() not called"
        return self._timezone

    @property
    def log_reader_group(self) -> str | None:
        return _log_reader_group_for_lineage(self.lineage)

    @property
    def firewall_backend(self) -> str | None:
        return _firewall_backend_for_lineage(self.lineage)

    @property
    def auto_update_backend(self) -> str | None:
        return _auto_update_backend_for_lineage(self.lineage)

    @property
    def qemu_log(self) -> Path | None:
        return self._qemu_log

    @property
    def qemu_pid(self) -> int | None:
        if self._qemu_proc is None:
            return None
        return self._qemu_proc.pid

    @property
    def test_key_path(self) -> Path:
        assert self._test_key is not None, "setup() not called"
        return self._test_key

    @property
    def rendered_cloud_init_path(self) -> Path:
        return self.yaml_path

    # -----------------------------------------------------------------------
    # Setup
    # -----------------------------------------------------------------------

    def _status(self, message: str) -> None:
        if self._status_cb is not None:
            self._status_cb(message)

    def setup(self) -> None:
        self._status("Generating ephemeral SSH keypair")
        self._generate_test_key()

        self._status(f"Loading cloud-init: {self.yaml_path}")
        self._load_cloud_init()

        self._status("Building cloud-init seed image")
        self._preprocess_seed()
        self._status("Creating VM disk overlay")
        self._create_disk_images()
        self._status("Launching QEMU")
        self._launch_qemu()
        self._wait_for_ssh()
        self._wait_for_cloud_init()
        self._status("VM ready")

    def _load_cloud_init(self) -> None:
        import yaml  # noqa: PLC0415

        text = self.yaml_path.read_text()
        doc = yaml.safe_load(text)
        self._cloud_init_text = text
        self._username = _primary_username(doc)
        self._locale = _locale_from_doc(doc)
        self._timezone = _timezone_from_doc(doc)

    def _generate_test_key(self) -> None:
        key_path = self.tmp_dir / "test_key"
        key_pub = Path(str(key_path) + ".pub")
        key_path.unlink(missing_ok=True)
        key_pub.unlink(missing_ok=True)
        subprocess.run(
            [
                "ssh-keygen",
                "-t",
                "ed25519",
                "-f",
                str(key_path),
                "-N",
                "",
                "-C",
                "shipyard-test",
                "-q",
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
        self._test_key = key_path

        # Start an ssh-agent and load the key.  sudo on the VM authenticates via
        # pam_ssh_agent_auth (see /etc/pam.d/sudo) using the forwarded agent, so
        # -A in SSH opts is required for passwordless sudo.
        agent_out = subprocess.check_output(["ssh-agent", "-s"], text=True)
        env = os.environ.copy()
        for line in agent_out.splitlines():
            if "=" in line and ";" in line:
                key, val = line.split(";", 1)[0].split("=", 1)
                env[key.strip()] = val.strip()
        try:
            result = subprocess.run(
                ["ssh-add", "-q", str(key_path)],
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=15,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("ssh-add timed out while loading ephemeral test key") from exc
        if result.returncode != 0:
            stderr = result.stderr.strip() or "(no stderr)"
            raise RuntimeError(f"failed to add ephemeral key to ssh-agent: {stderr}")
        self._agent_env = env

    def _preprocess_seed(self) -> None:
        assert self._cloud_init_text is not None
        assert self._test_key is not None

        pub_key = Path(str(self._test_key) + ".pub").read_text().strip()

        # seed_preprocess is in test/ which conftest.py adds to sys.path
        from seed_preprocess import preprocess  # noqa: PLC0415

        seed_yaml_text = preprocess(self._cloud_init_text, test_pubkey=pub_key)

        seed_yaml = self.tmp_dir / "seed.yaml"
        seed_yaml.write_text(seed_yaml_text)

        seed_img = self.tmp_dir / "seed.img"
        subprocess.run(
            ["cloud-localds", str(seed_img), str(seed_yaml)],
            check=True,
            capture_output=True,
        )
        self._seed_img = seed_img

    def _create_disk_images(self) -> None:
        root_img = self.tmp_dir / "root.qcow2"
        subprocess.run(
            [
                "qemu-img",
                "create",
                "-F",
                "qcow2",
                "-b",
                str(self.base_image),
                "-f",
                "qcow2",
                str(root_img),
                "20G",
                "-q",
            ],
            check=True,
            capture_output=True,
        )
        self._root_img = root_img

    def _launch_qemu(self) -> None:
        qemu_log = self.tmp_dir / "qemu.log"
        self._qemu_log = qemu_log

        kvm = Path("/dev/kvm")
        cpu_args = ["-cpu", "max"]
        if kvm.exists():
            try:
                kvm.open("rb").close()
                accel_args = ["-accel", "kvm"]
                # Leap 16 requires x86_64-v2; expose the host CPU features when KVM is available.
                cpu_args = ["-cpu", "host"]
            except OSError as exc:
                if self.allow_emulation:
                    accel_args = []
                else:
                    raise RuntimeError(
                        f"/dev/kvm exists but is not accessible ({exc}). "
                        "Add your user to the 'kvm' group, or pass allow_emulation=True."
                    ) from exc
        elif self.allow_emulation:
            accel_args = []
        else:
            raise RuntimeError(
                "/dev/kvm not found — KVM is required. "
                "Pass allow_emulation=True to use software emulation (very slow)."
            )

        cmd = [
            "qemu-system-x86_64",
            "-m", "2048",
            "-smp", "2",
            *accel_args,
            *cpu_args,
            "-drive", f"file={self._root_img},if=virtio",
            "-drive", f"file={self._seed_img},media=cdrom",
            "-netdev", f"user,id=net0,hostfwd=tcp::{self.ssh_port}-:22",
            "-device", "virtio-net-pci,netdev=net0",
            "-nographic",
        ]

        log_fh = open(qemu_log, "w")
        self._qemu_log_fh = log_fh
        self._qemu_proc = subprocess.Popen(cmd, stdout=log_fh, stderr=log_fh)

        # Give QEMU a moment to fail fast or log KVM errors before we start waiting.
        time.sleep(2)
        log_fh.flush()
        log_head = qemu_log.read_text() if qemu_log.exists() else ""

        if self._qemu_proc.poll() is not None:
            raise RuntimeError(f"QEMU exited immediately.\nLog:\n{log_head}")

        kvm_failed = any(s in log_head.lower() for s in (
            "failed to initialize kvm",
            "kvm: permission denied",
            "kvm_init_vcpu",
            "falling back to tcg",
            "accel: failed to",
        ))
        if kvm_failed:
            if not self.allow_emulation:
                self._qemu_proc.kill()
                raise RuntimeError(
                    "KVM initialization failed — QEMU fell back to software emulation.\n"
                    "Fix KVM access (add user to 'kvm' group, check container --device) "
                    "or pass allow_emulation=True.\n"
                    f"QEMU log:\n{log_head}"
                )
            self._status("WARNING: KVM unavailable, using software emulation (very slow)")

    def _wait_for_ssh(self) -> None:
        self._status(f"Waiting for SSH (up to {self.ssh_timeout}s)")
        start = time.monotonic()
        while time.monotonic() - start < self.ssh_timeout:
            rc, _, _ = self.ssh("exit 0", timeout=10)
            if rc == 0:
                self._status("SSH is up")
                return
            time.sleep(5)
        raise TimeoutError(
            f"SSH did not become available within {self.ssh_timeout}s. "
            f"QEMU log: {self._qemu_log}"
        )

    def _wait_for_cloud_init(self, timeout: int = 600) -> None:
        """Block until cloud-init finishes. Handles mid-run VM reboots.

        cloud-init may reboot the VM, which drops the SSH connection with
        rc=255. When that happens, wait for SSH to return and retry —
        cloud-init continues across the reboot.
        """
        self._status("Waiting for cloud-init to finish")
        start = time.monotonic()
        while time.monotonic() - start < timeout:
            remaining = int(timeout - (time.monotonic() - start))
            rc, out, err = self.ssh("sudo cloud-init status --wait", timeout=remaining)
            if rc in (0, 2):
                self._status("cloud-init finished")
                return
            if rc == 255:
                # SSH dropped — VM rebooted.  Wait for it to come back.
                self._status("VM reboot detected; waiting for SSH to return")
                time.sleep(15)
                deadline = start + timeout
                while time.monotonic() < deadline:
                    rc2, _, _ = self.ssh("exit 0", timeout=10)
                    if rc2 == 0:
                        self._status("SSH is back; resuming cloud-init wait")
                        break
                    time.sleep(5)
                continue  # SSH is back; retry cloud-init status --wait
            raise RuntimeError(
                f"cloud-init exited with rc={rc}.\n"
                f"stdout: {out}\nstderr: {err}\n"
                f"QEMU log: {self._qemu_log}"
            )
        raise TimeoutError(f"cloud-init did not finish within {timeout}s")

    # -----------------------------------------------------------------------
    # SSH
    # -----------------------------------------------------------------------

    def _ssh_cmd(self) -> list[str]:
        return [
            "ssh",
            "-A",
            "-i", str(self._test_key),
            "-p", str(self.ssh_port),
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-o", "ConnectTimeout=5",
            "-o", "BatchMode=yes",
            "-o", "IdentitiesOnly=yes",
            "-o", "LogLevel=ERROR",
            "-o", f"ControlPath={self.tmp_dir}/ssh_ctl.sock",
            "-o", "ControlMaster=auto",
            "-o", "ControlPersist=10",
            f"{self.username}@127.0.0.1",
        ]

    def ssh_command_string(self) -> str:
        return " ".join(self._ssh_cmd())

    def ssh(self, cmd: str, *, timeout: int = 60) -> tuple[int, str, str]:
        """Run cmd on the VM via SSH. Returns (returncode, stdout, stderr)."""
        try:
            result = subprocess.run(
                [*self._ssh_cmd(), cmd],
                capture_output=True,
                text=True,
                timeout=timeout,
                env=getattr(self, "_agent_env", None),
            )
            return result.returncode, result.stdout, result.stderr
        except subprocess.TimeoutExpired:
            return 124, "", f"SSH command timed out after {timeout}s: {cmd!r}"

    def ssh_check(self, cmd: str, *, timeout: int = 60) -> str:
        """Run cmd on the VM. Raises AssertionError on non-zero exit."""
        rc, out, err = self.ssh(cmd, timeout=timeout)
        assert rc == 0, (
            f"Command failed (rc={rc}): {cmd!r}\n"
            f"stdout: {out}\nstderr: {err}"
        )
        return out

    def shell(self, *, stdin=None, stdout=None, stderr=None) -> int:
        """Drop into an interactive SSH session on the VM.

        Passes stdin/stdout/stderr through directly so the user gets a live
        shell.  Returns the SSH exit code.  Intended for debug use only.
        """
        cmd = [
            "ssh",
            "-A",
            "-i", str(self._test_key),
            "-p", str(self.ssh_port),
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-o", "ConnectTimeout=5",
            f"{self.username}@127.0.0.1",
        ]
        return subprocess.call(
            cmd,
            env=getattr(self, "_agent_env", None),
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
        )

    def collect_logs(self, dest: Path) -> None:
        """Collect VM logs into dest/ for post-mortem analysis.

        Writes:
          journalctl-full.txt  — full journal
          cloud-init.txt       — cloud-init log
          qemu.log             — QEMU serial console (symlinked / copied)
        """
        dest = Path(dest)
        dest.mkdir(parents=True, exist_ok=True)

        rc, out, _ = self.ssh("sudo journalctl --no-pager -o short-iso", timeout=60)
        if rc == 0:
            (dest / "journalctl-full.txt").write_text(out)

        rc, out, _ = self.ssh("sudo cat /var/log/cloud-init-output.log", timeout=30)
        if rc == 0:
            (dest / "cloud-init.txt").write_text(out)

        if self._qemu_log and self._qemu_log.exists():
            shutil.copy2(self._qemu_log, dest / "qemu.log")

        print(f"Logs collected → {dest}")

    # -----------------------------------------------------------------------
    # Teardown
    # -----------------------------------------------------------------------

    def teardown(self) -> None:
        if self._qemu_proc and self._qemu_proc.poll() is None:
            self._qemu_proc.terminate()
            try:
                self._qemu_proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._qemu_proc.kill()
                self._qemu_proc.wait()

        if hasattr(self, "_qemu_log_fh"):
            self._qemu_log_fh.close()

        if hasattr(self, "_agent_env") and "SSH_AGENT_PID" in self._agent_env:
            subprocess.run(
                ["ssh-agent", "-k"],
                env=self._agent_env,
                capture_output=True,
            )

        # Temp files under tmp_dir are managed by pytest's tmp_path_factory.
        # The qemu.log is preserved there for post-mortem debugging.
