"""Tests for seed_preprocess.preprocess()."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from seed_preprocess import _inject_ssh_key, preprocess

PUBKEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI test-key"

_SIMPLE = """\
#cloud-config
---
users:
  - name: deploy
    shell: /bin/bash
    lock_passwd: true
"""

_WITH_COMMENTS = """\
#cloud-config
# Ubuntu 24.04 (noble)
---
users:
  - name: user
    shell: /bin/bash
    lock_passwd: true
    # Most VPS providers also let you inject keys via their UI — if so, you
    # can leave both sections below commented out.
    #
    # ssh_authorized_keys:
    #   - ssh-ed25519 AAAA... you@host
    #
    # at first boot — convenient if your keys are already on GitHub:
    #
    # ssh_import_id:
    #   - gh:yourgithubusername
disable_root: true
"""

_WITH_EXISTING_KEY = """\
#cloud-config
---
users:
  - name: deploy
    shell: /bin/bash
    ssh_authorized_keys:
      - ssh-ed25519 AAAAC3 existing@host
"""


# ---------------------------------------------------------------------------
# preprocess()
# ---------------------------------------------------------------------------


def test_preprocess_injects_key():
    out = preprocess(_SIMPLE, test_pubkey=PUBKEY)
    assert PUBKEY in out


def test_preprocess_no_key_returns_verbatim():
    assert preprocess(_SIMPLE) == _SIMPLE
    assert preprocess(_SIMPLE, test_pubkey=None) == _SIMPLE


def test_preprocess_idempotent():
    out1 = preprocess(_SIMPLE, test_pubkey=PUBKEY)
    out2 = preprocess(out1, test_pubkey=PUBKEY)
    assert out1 == out2


def test_preprocess_appends_to_existing_keys():
    out = preprocess(_WITH_EXISTING_KEY, test_pubkey=PUBKEY)
    assert "existing@host" in out
    assert PUBKEY in out


def test_preprocess_preserves_comments():
    """The round-trip must not strip comments — including non-ASCII chars in them."""
    out = preprocess(_WITH_COMMENTS, test_pubkey=PUBKEY)
    # em dashes in comments must survive verbatim
    assert "—" in out, "em dashes in comments were stripped"
    # key injected
    assert PUBKEY in out
    # structural content preserved
    assert "# ssh_authorized_keys:" in out
    assert "disable_root: true" in out


def test_preprocess_preserves_text_outside_injection():
    """Every byte outside the injected key block is unchanged."""
    out = preprocess(_WITH_COMMENTS, test_pubkey=PUBKEY)
    # Remove the injected lines and compare
    injected_lines = [l for l in out.splitlines() if PUBKEY in l or "ssh_authorized_keys:" in l and "#" not in l.lstrip()]
    stripped = out
    for line in injected_lines:
        stripped = stripped.replace(line + "\n", "")
    assert stripped == _WITH_COMMENTS


def test_preprocess_multiple_users():
    src = """\
#cloud-config
---
users:
  - name: alice
    shell: /bin/bash
  - name: bob
    shell: /bin/bash
"""
    out = preprocess(src, test_pubkey=PUBKEY)
    assert out.count(PUBKEY) == 2


# ---------------------------------------------------------------------------
# _inject_ssh_key()
# ---------------------------------------------------------------------------


def test_inject_creates_new_section():
    out = _inject_ssh_key(_SIMPLE, "deploy", PUBKEY)
    assert "ssh_authorized_keys:" in out
    assert f"- {PUBKEY}" in out


def test_inject_appends_to_existing_section():
    out = _inject_ssh_key(_WITH_EXISTING_KEY, "deploy", PUBKEY)
    assert "existing@host" in out
    assert PUBKEY in out
    # Both entries must appear under ssh_authorized_keys (not as separate blocks)
    lines = out.splitlines()
    key_idx = next(i for i, l in enumerate(lines) if "ssh_authorized_keys:" in l)
    entries = []
    for line in lines[key_idx + 1 :]:
        stripped = line.lstrip()
        if stripped.startswith("- "):
            entries.append(stripped)
        elif stripped and not stripped.startswith("#"):
            break
    assert len(entries) == 2


def test_inject_raises_for_unknown_user():
    with pytest.raises(ValueError, match="not found"):
        _inject_ssh_key(_SIMPLE, "nobody", PUBKEY)


# ---------------------------------------------------------------------------
# Non-ASCII gate: prebuilt files and Jinja templates must be ASCII-only
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).parent.parent


@pytest.mark.parametrize("path", sorted((_REPO_ROOT / "prebuilt").glob("*.yaml")))
def test_prebuilt_yaml_is_ascii(path: Path):
    data = path.read_bytes()
    bad = [(i, b) for i, b in enumerate(data) if b > 0x7F]
    assert not bad, (
        f"{path.name} contains non-ASCII bytes (cloud-init rejects them): "
        + ", ".join(f"offset {i} = 0x{b:02x}" for i, b in bad[:5])
    )


@pytest.mark.parametrize("path", sorted((_REPO_ROOT / "src" / "templates").glob("*.j2")))
def test_jinja_template_is_ascii(path: Path):
    data = path.read_bytes()
    bad = [(i, b) for i, b in enumerate(data) if b > 0x7F]
    assert not bad, (
        f"{path.name} contains non-ASCII bytes (cloud-init rejects them): "
        + ", ".join(f"offset {i} = 0x{b:02x}" for i, b in bad[:5])
    )
