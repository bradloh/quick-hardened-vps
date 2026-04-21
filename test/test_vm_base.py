"""Smoke tests for a provisioned VM.

These tests verify cloud-init completion, user accounts, firewall, SSH
hardening, swap, and shell profile — the baseline assertions for every recipe.

Run via:  just vm test <recipe>
"""

import json


def test_cloud_init_done(vm):
    """cloud-init must have completed with status 'done'."""
    rc, out, _ = vm.ssh("cloud-init status")
    assert rc == 0
    assert "done" in out, f"unexpected cloud-init status: {out!r}"


def test_cloud_init_no_errors(vm):
    """cloud-init result.json must report zero errors."""
    rc, out, _ = vm.ssh("cat /run/cloud-init/result.json")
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
    default_user = default_users.get(vm.family)
    if not default_user or default_user == vm.username:
        return
    rc, _, _ = vm.ssh(f"id {default_user}")
    assert rc != 0, f"spurious default '{default_user}' user exists"


def test_user_shell(vm):
    rc, out, _ = vm.ssh(f"getent passwd {vm.username}")
    assert rc == 0
    shell = out.strip().split(":")[-1]
    assert shell == "/bin/bash", f"unexpected shell: {shell!r}"


def test_user_adm_group(vm):
    out = vm.ssh_check(f"id -nG {vm.username}")
    assert "adm" in out.split(), f"user not in adm group: {out!r}"


# ---------------------------------------------------------------------------
# Firewall
# ---------------------------------------------------------------------------


def test_ufw_active(vm):
    vm.ssh_check("sudo ufw status | grep -q '^Status: active$'")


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
    vm.ssh_check(f"grep -q '^PasswordAuthentication no' {_SSHD_CONF}")


def test_ssh_root_login_disabled(vm):
    vm.ssh_check(f"grep -q '^PermitRootLogin no' {_SSHD_CONF}")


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
    rc, out, _ = vm.ssh("grep LANG= /etc/default/locale")
    assert rc == 0
    assert vm.locale in out, f"expected {vm.locale!r} in locale config: {out!r}"


def test_timezone(vm):
    rc, out, _ = vm.ssh("cat /etc/timezone")
    assert rc == 0
    # cloud-init writes Etc/UTC for timezone: UTC; treat them as equivalent
    actual = out.strip().removeprefix("Etc/")
    expected = vm.timezone.removeprefix("Etc/")
    assert actual == expected, f"expected {vm.timezone!r}, got {out.strip()!r}"
