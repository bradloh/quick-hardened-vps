#!/usr/bin/env python3
"""Seed pre-processor for the VM test harness.

Injects an ephemeral SSH public key into a cloud-init YAML before it is
used as a VM seed.

Usage:
  python3 test/seed_preprocess.py <cloud-init.yaml> --test-pubkey <key>
"""

import argparse
import sys
from pathlib import Path

import yaml


class _SeedDumper(yaml.Dumper):
    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow=flow, indentless=False)


def _str_representer(dumper, data):
    if "\n" in data:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", data)


_SeedDumper.add_representer(str, _str_representer)


def preprocess(source_yaml: str, test_pubkey: str | None = None) -> str:
    """Return a modified cloud-init YAML with the test SSH key injected.

    Does not modify the source file.  The returned YAML is valid cloud-init
    user-data suitable for passing to cloud-localds.
    """
    doc = yaml.safe_load(source_yaml)

    if test_pubkey:
        for user in doc.get("users", []):
            if not isinstance(user, dict) or "name" not in user:
                continue
            keys = user.setdefault("ssh_authorized_keys", [])
            if test_pubkey not in keys:
                keys.append(test_pubkey)

    return "#cloud-config\n---\n" + yaml.dump(
        doc,
        Dumper=_SeedDumper,
        default_flow_style=False,
        allow_unicode=True,
        sort_keys=False,
        width=float("inf"),
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path, help="cloud-init output YAML to pre-process")
    parser.add_argument("--test-pubkey", default=None, metavar="KEY",
                        help="SSH public key to append for harness access (ephemeral test use only)")
    args = parser.parse_args()
    source = args.source.read_text()
    sys.stdout.write(preprocess(source, test_pubkey=args.test_pubkey))


if __name__ == "__main__":
    main()
