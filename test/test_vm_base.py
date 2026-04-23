"""Smoke tests for a provisioned VM.

These tests verify cloud-init completion, user accounts, firewall, SSH
hardening, swap, and shell profile — the baseline assertions for every recipe.

Run via:  just vm test <recipe>
"""

import json

import pytest


def _require_vm_behavior(value: str | None, behavior: str) -> str:
    if value is None:
        pytest.skip(f"VM did not expose {behavior}")
    return value


def _assert_firewall_active(vm) -> None:
    backend = _require_vm_behavior(vm.firewall_backend, "firewall backend")
    if backend == "ufw":
        vm.ssh_check("sudo ufw status | grep -q '^Status: active$'")
        return
    if backend == "firewalld":
        state = vm.ssh_check("sudo firewall-cmd --state").strip()
        assert state == "running", f"unexpected firewalld state: {state!r}"
        services = vm.ssh_check("sudo firewall-cmd --list-services")
        assert "ssh" in services.split(), f"ssh not allowed in firewalld services: {services!r}"
        return
    pytest.fail(f"unsupported firewall backend: {backend!r}")


def _assert_auto_updates_ready(vm) -> None:
    backend = _require_vm_behavior(vm.auto_update_backend, "auto-update backend")
    if backend == "unattended-upgrades":
        vm.ssh_check("dpkg-query -W -f='${Status}' unattended-upgrades | grep -q 'install ok installed'")
        return
    if backend == "dnf-automatic":
        vm.ssh_check("systemctl is-enabled dnf-automatic.timer")
        vm.ssh_check("systemctl is-active dnf-automatic.timer")
        return
    pytest.fail(f"unsupported auto-update backend: {backend!r}")


def _read_configured_lang(vm) -> str:
    cmd = (
        "if [ -f /etc/default/locale ]; then "
        "grep '^LANG=' /etc/default/locale; "
        "elif [ -f /etc/locale.conf ]; then "
        "grep '^LANG=' /etc/locale.conf; "
        "else "
        "locale | grep '^LANG='; "
        "fi"
    )
    rc, out, _ = vm.ssh(cmd)
    assert rc == 0, "could not read locale from a known config source"
    return out.strip().split("=", 1)[1]


def _read_configured_timezone(vm) -> str:
    return vm.ssh_check("timedatectl show --property=Timezone --value").strip()


def test_cloud_init_done(vm):
    """cloud-init must have completed with status 'done'."""
    rc, out, _ = vm.ssh("sudo cloud-init status")
    assert rc == 0
    assert "done" in out, f"unexpected cloud-init status: {out!r}"


def test_cloud_init_no_errors(vm):
    """cloud-init result.json must report zero errors."""
    rc, out, _ = vm.ssh("sudo cat /run/cloud-init/result.json")
    assert rc == 0, "could not read /run/cloud-init/result.json"
    result = json.loads(out)
    errors = result.get("v1", {}).get("errors", [])
    assert errors == [], f"cloud-init errors: {errors}"


# ---------------------------------------------------------------------------
# User accounts
# ---------------------------------------------------------------------------


def test_primary_user_exists(vm):
    vm.ssh_check(f"id {vm.username}")


def test_no_default_cloud_user(vm):
    default_users = {"ubuntu": "ubuntu", "debian": "debian"}
    default_user = default_users.get(vm.distro)
    if not default_user or default_user == vm.username:
        return
    rc, _, _ = vm.ssh(f"id {default_user}")
    assert rc != 0, f"spurious default '{default_user}' user exists"


def test_user_shell(vm):
    rc, out, _ = vm.ssh(f"getent passwd {vm.username}")
    assert rc == 0
    shell = out.strip().split(":")[-1]
    assert shell == "/bin/bash", f"unexpected shell: {shell!r}"


def test_user_log_reader_group(vm):
    out = vm.ssh_check(f"id -nG {vm.username}")
    expected_group = _require_vm_behavior(vm.log_reader_group, "log-reader group")
    assert expected_group in out.split(), f"user not in {expected_group} group: {out!r}"


# ---------------------------------------------------------------------------
# Firewall
# ---------------------------------------------------------------------------


def test_firewall_active(vm):
    _assert_firewall_active(vm)


def test_auto_updates_ready(vm):
    _assert_auto_updates_ready(vm)


# ---------------------------------------------------------------------------
# fail2ban
# ---------------------------------------------------------------------------


def test_fail2ban_running(vm):
    vm.ssh_check("systemctl is-active fail2ban")


def test_fail2ban_sshd_jail(vm):
    out = vm.ssh_check("sudo fail2ban-client status")
    assert "sshd" in out.lower(), "fail2ban sshd jail not found in status output"


def test_fail2ban_sshd_config(vm):
    bantime = vm.ssh_check("sudo fail2ban-client get sshd bantime").strip()
    findtime = vm.ssh_check("sudo fail2ban-client get sshd findtime").strip()
    maxretry = vm.ssh_check("sudo fail2ban-client get sshd maxretry").strip()
    assert bantime == "3600", f"expected bantime 3600, got {bantime!r}"
    assert findtime == "600", f"expected findtime 600, got {findtime!r}"
    assert maxretry == "3", f"expected maxretry 3, got {maxretry!r}"


# ---------------------------------------------------------------------------
# SSH hardening
# ---------------------------------------------------------------------------

_SSHD_CONF = "/etc/ssh/sshd_config.d/99-hardened.conf"


def test_ssh_password_auth_disabled(vm):
    vm.ssh_check(f"sudo grep -q '^PasswordAuthentication no' {_SSHD_CONF}")


def test_ssh_root_login_disabled(vm):
    vm.ssh_check(f"sudo grep -q '^PermitRootLogin no' {_SSHD_CONF}")


# ---------------------------------------------------------------------------
# System configuration
# ---------------------------------------------------------------------------


def test_swap_active(vm):
    rc, out, _ = vm.ssh("cat /proc/swaps")
    assert rc == 0
    lines = [line for line in out.splitlines() if line.strip()]
    assert len(lines) > 1, "no active swap"


def test_locale(vm):
    if vm.locale is None:
        return
    actual = _read_configured_lang(vm)
    assert actual == vm.locale, f"expected {vm.locale!r}, got {actual!r}"


def test_timezone(vm):
    actual = _read_configured_timezone(vm).removeprefix("Etc/")
    # cloud-init writes Etc/UTC for timezone: UTC; treat them as equivalent
    expected = vm.timezone.removeprefix("Etc/")
    assert actual == expected, f"expected {vm.timezone!r}, got {actual!r}"
