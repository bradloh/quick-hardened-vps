#!/usr/bin/env python3
import argparse
import json
import sys
from pathlib import Path

import yaml
import jsonschema
from jinja2 import Environment, FileSystemLoader
from yamllint import linter
from yamllint.config import YamlLintConfig

SRC_DIR = Path(__file__).parent
REPO_ROOT = SRC_DIR.parent
TEMPLATES_DIR = SRC_DIR / "templates"
SCHEMA_PATH = SRC_DIR / "schemas" / "schema-cloud-config-v1.json"
DISTROS_PATH = REPO_ROOT / "distros.yaml"
DEFAULT_WORKSPACE = REPO_ROOT / "prebuilt"
DEFAULTS = {
    "username": "user",
    "timezone": "UTC",
    "locale": "en_US.UTF-8",
    "ssh_authorized_keys": [],
    "ssh_import_id": [],
}

_YAMLLINT_CFG = YamlLintConfig(
    "extends: relaxed\nrules:\n  line-length: disable\n  comments-indentation: disable\n"
)


def load_distros(distros_path: Path = DISTROS_PATH) -> dict:
    return yaml.safe_load(distros_path.read_text())


def load_config(config_path: Path) -> dict:
    if config_path.exists():
        data = yaml.safe_load(config_path.read_text()) or {}
        return {**DEFAULTS, **data}
    return DEFAULTS.copy()


def render_target(distro: str, target: dict, config: dict) -> str:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    context = {**config, **target, "distro": distro}
    return env.get_template(target["template"]).render(**context)


def validate_yaml(content: str) -> None:
    problems = [p for p in linter.run(content, _YAMLLINT_CFG) if p.level == "error"]
    if problems:
        raise ValueError("\n".join(f"line {p.line}: {p.message}" for p in problems))


def validate_schema(content: str) -> None:
    schema = json.loads(SCHEMA_PATH.read_text())
    jsonschema.validate(yaml.safe_load(content), schema)


def main() -> None:
    parser = argparse.ArgumentParser(description="Render cloud-init YAML from template")
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--distro", metavar="ID",
                        help="render one distro target (e.g. ubuntu24.04 or debian13); default: all")
    parser.add_argument("--validate-only", type=Path, metavar="FILE",
                        help="validate an existing YAML file without rendering")
    args = parser.parse_args()

    if args.validate_only:
        content = args.validate_only.read_text()
        try:
            validate_yaml(content)
            validate_schema(content)
        except (ValueError, jsonschema.ValidationError) as e:
            print(f"invalid: {e}", file=sys.stderr)
            sys.exit(1)
        print("OK")
        return

    distros = load_distros()
    config = load_config(args.workspace / "user.yaml")

    if args.workspace.resolve() != DEFAULT_WORKSPACE.resolve():
        if not config.get("ssh_authorized_keys") and not config.get("ssh_import_id"):
            print(
                "error: user.yaml must specify ssh_authorized_keys or ssh_import_id\n"
                "       add your public key or a GitHub username to avoid being locked out",
                file=sys.stderr,
            )
            sys.exit(1)

    targets = [
        (distro, f"{distro}{target['version']}", target)
        for distro, distro_targets in distros.items()
        for target in distro_targets
    ]

    if args.distro:
        targets = [(f, i, t) for f, i, t in targets if i == args.distro]
        if not targets:
            print(f"unknown distro: {args.distro}", file=sys.stderr)
            sys.exit(1)

    args.workspace.mkdir(parents=True, exist_ok=True)

    for distro, distro_id, target in targets:
        rendered = render_target(distro, target, config)

        try:
            validate_yaml(rendered)
        except ValueError as e:
            print(f"{distro_id}: yamllint: {e}", file=sys.stderr)
            sys.exit(1)

        try:
            validate_schema(rendered)
        except jsonschema.ValidationError as e:
            print(f"{distro_id}: schema: {e.message}", file=sys.stderr)
            sys.exit(1)

        output_path = args.workspace / f"{distro_id}.yaml"
        output_path.write_text(rendered)
        print(f"Wrote {output_path}")


if __name__ == "__main__":
    main()
