#!/usr/bin/env python3
"""Seed pre-processor for the VM test harness.

Injects an ephemeral SSH public key into a cloud-init YAML before it is
used as a VM seed.  The original file text is preserved verbatim — only
the minimum text needed to insert the key is added — so the VM receives
exactly the same bytes that would be sent to a cloud provider.

Usage:
  python3 test/seed_preprocess.py <cloud-init.yaml> --test-pubkey <key>
"""

import argparse
import re
import sys
from pathlib import Path

import yaml


def _inject_ssh_key(yaml_text: str, username: str, pubkey: str) -> str:
    """Insert pubkey into the named user's ssh_authorized_keys via text manipulation.

    Preserves every byte of the original text outside the insertion point,
    including comments.
    """
    m = re.search(
        r"^( +)- name: " + re.escape(username) + r"[ \t]*$",
        yaml_text,
        re.MULTILINE,
    )
    if m is None:
        raise ValueError(f"user {username!r} not found in YAML text")

    list_indent = m.group(1)        # spaces before the dash, e.g. "  "
    field_indent = list_indent + "  "   # user-property indent, e.g. "    "
    entry_indent = field_indent + "  "  # list-entry indent under a sequence key

    # Find where this user's property block ends: the first subsequent line
    # whose indentation is strictly less than field_indent.
    scan_from = m.end()
    block_end = len(yaml_text)
    for lm in re.finditer(r"^([ \t]*)(\S)", yaml_text[scan_from:], re.MULTILINE):
        if len(lm.group(1)) < len(field_indent):
            block_end = scan_from + lm.start()
            break

    user_block = yaml_text[m.start() : block_end]

    # Does this user already have an uncommented ssh_authorized_keys section?
    key_section = re.search(
        r"^" + re.escape(field_indent) + r"ssh_authorized_keys:[ \t]*\n",
        user_block,
        re.MULTILINE,
    )
    if key_section:
        # Find the last existing entry and append after it.
        entries_start = m.start() + key_section.end()
        entry_re = re.compile(
            r"^" + re.escape(entry_indent) + r"- .*\n",
            re.MULTILINE,
        )
        last_end = entries_start
        for em in entry_re.finditer(yaml_text, entries_start, block_end):
            last_end = em.end()
        return yaml_text[:last_end] + f"{entry_indent}- {pubkey}\n" + yaml_text[last_end:]

    # No existing section — append one before the end of the user block.
    injection = f"{field_indent}ssh_authorized_keys:\n{entry_indent}- {pubkey}\n"
    return yaml_text[:block_end] + injection + yaml_text[block_end:]


def preprocess(source_yaml: str, test_pubkey: str | None = None) -> str:
    """Return a cloud-init YAML with the test SSH key injected.

    The source text is returned verbatim except for the minimum text needed
    to add the key.  Comments (and any non-ASCII bytes within them) are
    preserved unchanged.
    """
    if not test_pubkey:
        return source_yaml

    doc = yaml.safe_load(source_yaml)
    result = source_yaml
    for user in doc.get("users", []):
        if not isinstance(user, dict) or "name" not in user:
            continue
        if test_pubkey not in user.get("ssh_authorized_keys", []):
            result = _inject_ssh_key(result, user["name"], test_pubkey)
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path, help="cloud-init output YAML to pre-process")
    parser.add_argument(
        "--test-pubkey",
        default=None,
        metavar="KEY",
        help="SSH public key to append for harness access (ephemeral test use only)",
    )
    args = parser.parse_args()
    source = args.source.read_text()
    sys.stdout.write(preprocess(source, test_pubkey=args.test_pubkey))


if __name__ == "__main__":
    main()
