from pathlib import Path

import pytest
import yaml

from vm.harness import VMHarness, _locale_from_doc, _primary_username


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
