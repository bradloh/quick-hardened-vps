from pathlib import Path

import pytest
import yaml

from vm.harness import (
    VMHarness,
    _locale_from_doc,
    _primary_username,
    _target_metadata_from_yaml_path,
)


def test_primary_username_reads_first_named_user():
    doc = yaml.safe_load(
        """
        users:
          - default
          - name: jane
            shell: /usr/bin/bash
          - name: app
        """
    )

    assert _primary_username(doc) == "jane"


def test_primary_username_requires_named_user():
    doc = yaml.safe_load(
        """
        users:
          - default
          - "plain-string-user"
        """
    )

    with pytest.raises(ValueError, match="primary user"):
        _primary_username(doc)


def test_load_cloud_init_extracts_username(tmp_path: Path):
    yaml_path = tmp_path / "cloud-init.yaml"
    yaml_path.write_text(
        """#cloud-config
users:
  - name: deploy
"""
    )

    harness = VMHarness(yaml_path=yaml_path, tmp_dir=tmp_path / "tmp")
    harness._load_cloud_init()

    assert harness.username == "deploy"
    assert harness._cloud_init_text == yaml_path.read_text()


def test_locale_from_doc_missing_returns_none():
    assert _locale_from_doc({}) is None


def test_target_metadata_from_yaml_path_reads_known_target():
    distro, target = _target_metadata_from_yaml_path(Path("prebuilt/leap16.0.yaml"))

    assert distro == "leap"
    assert target is not None
    assert target["lineage"] == "rpm"


def test_target_metadata_from_yaml_path_falls_back_for_unknown_file(tmp_path: Path):
    distro, target = _target_metadata_from_yaml_path(tmp_path / "cloud-init.yaml")

    assert distro == "cloud"
    assert target is None


def test_harness_exposes_behavior_metadata_for_known_target(tmp_path: Path):
    harness = VMHarness(yaml_path=Path("prebuilt/leap16.0.yaml"), tmp_dir=tmp_path / "tmp")

    assert harness.distro == "leap"
    assert harness.lineage == "rpm"
    assert harness.firewall_backend == "firewalld"
    assert harness.log_reader_group == "systemd-journal"
    assert harness.auto_update_backend == "dnf-automatic"
