import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
import render

SHARED_TEMPLATE = "cloud-init.yaml.j2"
UBUNTU_24 = {"version": "24.04", "display_name": "Ubuntu", "lineage": "debian", "codename": "noble", "template": SHARED_TEMPLATE}
UBUNTU_26 = {"version": "26.04", "display_name": "Ubuntu", "lineage": "debian", "codename": "resolute", "template": SHARED_TEMPLATE}
DEBIAN_13 = {"version": "13", "display_name": "Debian", "lineage": "debian", "codename": "trixie", "template": SHARED_TEMPLATE}
CENTOS_10 = {"version": "10", "display_name": "CentOS", "lineage": "rpm", "codename": "stream", "template": SHARED_TEMPLATE}
LEAP_16 = {"version": "16.0", "display_name": "openSUSE Leap", "lineage": "rpm", "codename": "leap", "template": SHARED_TEMPLATE}


def _render(target: dict = UBUNTU_24, distro: str = "ubuntu", **overrides) -> str:
    config = {**render.DEFAULTS, **overrides}
    return render.render_target(distro, target, config)


def test_load_config_missing_file():
    config = render.load_config(Path("/nonexistent/path/user.yaml"))
    assert config == render.DEFAULTS


def test_load_config_reads_values(tmp_path):
    cfg = tmp_path / "user.yaml"
    cfg.write_text("username: alice\ntimezone: America/New_York\nlocale: en_US.UTF-8\n")
    config = render.load_config(cfg)
    assert config["username"] == "alice"
    assert config["timezone"] == "America/New_York"


def test_load_config_merges_defaults(tmp_path):
    cfg = tmp_path / "user.yaml"
    cfg.write_text("username: alice\n")
    config = render.load_config(cfg)
    assert config["username"] == "alice"
    assert config["timezone"] == render.DEFAULTS["timezone"]
    assert config["locale"] == render.DEFAULTS["locale"]


def test_load_distros():
    distros = render.load_distros()
    assert "ubuntu" in distros
    assert "debian" in distros
    assert "centos" in distros
    assert "leap" in distros
    ids = [f"ubuntu{t['version']}" for t in distros["ubuntu"]]
    assert "ubuntu24.04" in ids
    assert "ubuntu26.04" in ids
    ids = [f"debian{t['version']}" for t in distros["debian"]]
    assert "debian13" in ids
    ids = [f"centos{t['version']}" for t in distros["centos"]]
    assert "centos10" in ids
    ids = [f"leap{t['version']}" for t in distros["leap"]]
    assert "leap16.0" in ids


def test_render_substitutes_username():
    rendered = _render(username="alice")
    assert "name: alice" in rendered
    assert "AllowUsers alice" in rendered
    assert "sudo: ALL=(ALL) NOPASSWD:ALL" in rendered


def test_render_substitutes_timezone():
    rendered = _render(timezone="America/Chicago")
    assert "timezone: America/Chicago" in rendered


def test_render_substitutes_locale():
    rendered = _render(locale="fr_FR.UTF-8")
    assert "locale: fr_FR.UTF-8" in rendered


def test_render_forwards_version_and_codename():
    rendered24 = _render(UBUNTU_24)
    assert "24.04" in rendered24
    assert "noble" in rendered24

    rendered26 = _render(UBUNTU_26)
    assert "26.04" in rendered26
    assert "resolute" in rendered26

    rendered13 = _render(DEBIAN_13, distro="debian")
    assert "13" in rendered13
    assert "trixie" in rendered13
    assert "# Debian 13 (trixie)" in rendered13
    assert "locale:" not in rendered13

    rendered16 = _render(LEAP_16, distro="leap")
    assert "16.0" in rendered16
    assert "leap" in rendered16
    assert "# openSUSE Leap 16.0 (leap)" in rendered16

    rendered10 = _render(CENTOS_10, distro="centos")
    assert "10" in rendered10
    assert "stream" in rendered10
    assert "# CentOS 10 (stream)" in rendered10


def test_render_no_stale_defaults_with_custom_user():
    rendered = _render(username="testuser")
    assert "name: testuser\n" in rendered
    assert "name: user\n" not in rendered
    assert "AllowUsers user\n" not in rendered


def test_render_all_targets():
    distros = render.load_distros()
    for distro, targets in distros.items():
        for target in targets:
            rendered = render.render_target(distro, target, render.DEFAULTS)
            assert rendered.startswith("#cloud-config")
            distro_id = f"{distro}{target['version']}"
            render.validate_yaml(rendered)
            render.validate_schema(rendered)


def test_validate_yaml_passes():
    rendered = _render()
    render.validate_yaml(rendered)


def test_validate_yaml_fails_on_bad_yaml():
    with pytest.raises(ValueError):
        render.validate_yaml("key: [unclosed")


def test_validate_schema_passes():
    rendered = _render()
    render.validate_schema(rendered)


def test_render_includes_hardening_components():
    rendered = _render()
    assert "PermitRootLogin no" in rendered
    assert "PasswordAuthentication no" in rendered
    assert "fail2ban" in rendered
    assert "ufw" in rendered
    assert "mosh" in rendered
    assert "unattended-upgrades" in rendered


def test_render_includes_new_packages():
    rendered = _render()
    assert "curl" in rendered
    assert "vim" in rendered
    assert "tmux" in rendered


def test_render_leap_uses_firewalld_and_dnf_automatic():
    rendered = _render(LEAP_16, distro="leap")
    assert "firewalld" in rendered
    assert "dnf-automatic" in rendered
    assert "groups: [systemd-journal]" in rendered
    assert "/etc/dnf/automatic.conf" in rendered
    assert "systemctl enable --now dnf-automatic.timer" in rendered
    assert "systemctl enable --now firewalld" in rendered
    assert "firewall-cmd --permanent --add-service=ssh" in rendered
    assert "firewall-cmd --permanent --add-port=60000-61000/udp" in rendered
    assert "firewall-cmd --permanent --direct --add-rule ipv4 filter OUTPUT 0 -p tcp --dport 25 -j REJECT" in rendered
    assert "firewall-cmd --permanent --direct --add-rule ipv6 filter OUTPUT 0 -p tcp --dport 25 -j REJECT" in rendered
    assert "ufw" not in rendered
    assert "unattended-upgrades" not in rendered


def test_render_leap_uses_journal_group_instead_of_adm():
    rendered = _render(LEAP_16, distro="leap")
    assert "groups: [adm]" not in rendered
    assert "groups: [systemd-journal]" in rendered


def test_render_centos_uses_rpm_features():
    rendered = _render(CENTOS_10, distro="centos")
    assert "firewalld" in rendered
    assert "dnf-automatic" in rendered
    assert "groups: [systemd-journal]" in rendered
    assert "yum_repos:" in rendered
    assert "metalink: https://mirrors.fedoraproject.org/metalink?repo=epel${releasever_minor:+-z}-$releasever&arch=$basearch" in rendered
    assert "gpgkey: https://dl.fedoraproject.org/pub/epel/RPM-GPG-KEY-EPEL-10" in rendered
    assert "systemctl enable --now firewalld" in rendered
    assert "firewall-cmd --permanent --add-service=ssh" in rendered
    assert "ufw" not in rendered
    assert "unattended-upgrades" not in rendered


def test_render_no_keys_shows_warning_and_commented_examples():
    rendered = _render()
    assert "# WARNING:" in rendered
    assert "# ADD YOUR SSH KEY BEFORE DEPLOYING" in rendered
    assert "# ssh_authorized_keys:" in rendered
    assert "# ssh_import_id:" in rendered
    assert "    ssh_authorized_keys:\n" not in rendered
    assert "    ssh_import_id:\n" not in rendered


def test_render_with_authorized_keys():
    key = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI test@host"
    rendered = _render(ssh_authorized_keys=[key])
    assert f"ssh_authorized_keys:" in rendered
    assert f"      - {key}" in rendered
    assert "# WARNING:" not in rendered
    assert "# ADD YOUR SSH KEY BEFORE DEPLOYING" not in rendered
    render.validate_yaml(rendered)
    render.validate_schema(rendered)


def test_render_with_ssh_import_id():
    rendered = _render(ssh_import_id=["gh:octocat"])
    assert "ssh_import_id:" in rendered
    assert "      - gh:octocat" in rendered
    assert "# WARNING:" not in rendered
    assert "# ADD YOUR SSH KEY BEFORE DEPLOYING" not in rendered
    render.validate_yaml(rendered)
    render.validate_schema(rendered)
