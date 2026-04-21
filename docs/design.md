# Design: Quick Hardened VPS

"Hardened cloud-init configs you can deploy to any VPS."
Shared templates where possible, one render script, one output file per distro target.

---

## Repo structure

```
distros.yaml        registry: distro targets, template paths, VM image URLs and checksums
prebuilt/           pre-rendered YAMLs committed to repo, one per distro; grab and deploy
src/
  render.py         renderer: reads distros.yaml and user config, renders templates, validates
  schemas/          vendored cloud-init JSON schema for validation
  templates/        shared Jinja2 templates reused across distro targets (debian-family.yaml.j2, ...)
docs/               design notes
test/
  Containerfile     QEMU-based VM harness image
  images/           downloaded VM base images and their checksum manifest files
  vm/               VM session manager and worker
  test_vm_base.py   VM integration tests
  test_vm_harness.py
  test_render.py    unit tests for render.py
user/               gitignored; holds user.yaml and rendered output
```

---

## Architecture

**`src/templates/<family>.j2`** — Jinja2 templates reused across distro families when the
behavior matches. User variables: `{{ username }}` (appears in users block, AllowUsers,
sudoers), `{{ timezone }}`, and `{{ locale }}`. Distro metadata from `distros.yaml`
(`version`, `codename`, etc.) is also forwarded into the render context for use in
Jinja2 logic as needed; templates carry no hardcoded metadata.
SSH keys are not templated — a comment in the rendered output explains the three options:
paste a key directly, let the VPS provider inject via metadata, or use `ssh_import_id`
with a GitHub username.
Packages in every template: `curl`, `fail2ban`, `mosh`, `tmux`, `ufw`,
`unattended-upgrades`, `vim`. Distro templates use the appropriate package manager and
package names.

**`src/render.py`** — reads `distros.yaml` to discover all targets. Takes
`--workspace <dir>` (default: `prebuilt/`); reads `<dir>/user.yaml` for config, falls
back to hardcoded defaults (`user`, `UTC`, `en_US.UTF-8`) if the file is absent. Renders
all targets by default, writing one output file per target into `<dir>/`; `--distro <id>`
(e.g. `ubuntu24.04` or `debian13`) renders a single target. Runs yamllint and jsonschema validation
against the vendored cloud-init schema before writing each output.
`--validate-only <file>` validates an existing YAML without rendering.

`user.yaml` sits next to its rendered output — the workspace is the unit of work:

```yaml
username: jane
timezone: America/Chicago
locale: en_US.UTF-8
```

On Debian 13, the render currently omits the top-level cloud-init `locale:` key due to a
Debian/cloud-init bug. The `locale` value still applies to Ubuntu targets and remains
part of the workspace config shape.

`prebuilt/` ships with a committed `user.yaml` (defaults) and committed rendered outputs
(`ubuntu24.04.yaml`, `ubuntu26.04.yaml`, `debian13.yaml`, ...).
`user/` is gitignored and recommended for personal configs; create it and run
`just render --workspace user/`.

**One output per target, no variants:**

- Permissive sudo (`NOPASSWD: ALL`). Secure: the account has no
  password, so there is nothing to brute-force. The threat model for sudo restrictions
  is "attacker already has a shell," which is beyond the scope of what sudo policy
  addresses on a single-user VPS. Agents and automation belong in service accounts or
  containers, not on the primary user account.

Users paste in their SSH key and deploy.

**Auto-reboot behaviour** — included in the template with comments, not flags:
- `package_reboot_if_required: true` — reboots during first boot if initial package
  installs require it.
- A commented `unattended-upgrades` reboot block (3am, kernel updates only) is present
  with a note to delete it if unattended reboots are unwanted. The audience for this
  project tends to prefer manual reboots; the comment gives explicit permission to remove
  it rather than making it a flag.

**VM harness** — dev tooling, not user-facing:
- Reads a YAML file directly via a single `yaml_path` param
- Username parsed from the YAML; no render step
- Base image resolved from the yaml filename: `ubuntu24.04.yaml` → `ubuntu24.04-cloudimg.qcow2`;
  override with `just vm shell <yaml> --image <path>` or `just vm test <yaml> --image <path>`
- `vm/setup.py` reads `distros.yaml` for image URLs and checksum URLs; downloads each
  image and its checksum manifest into `test/images/`, verifying on download
- `just vm check` re-fetches each remote checksum manifest and diffs against the local copy
  to detect whether a newer image has been published; re-run `just vm setup` to refresh
- Python deps (`pyyaml`, `yamllint`, `jsonschema`, `jinja2`) via `pyproject.toml`;
  QEMU and `cloud-localds` are host system binaries

---

## Future directions

**Multi-distro templates** — the same three user variables (`username`, `timezone`,
`locale`) drive templates for additional distro families: `centos.j2`, `leap.j2`. Each
family maps to one or more targets in `distros.yaml` (e.g. Ubuntu 24.04, Ubuntu 26.04,
and Debian 13 currently render from `debian-family.yaml.j2`, with Debian-specific locale logic
handled in-template). Adding a distro is: a new entry in
`distros.yaml`, a new or reused template, a boot-test run, and a committed prebuilt.
CentOS Stream 10 and Leap 16 use firewalld and a different package manager; those
templates require VM boot-testing before their prebuilts are considered done.
