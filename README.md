# Quick Hardened VPS

Ready-to-use YAML files you paste into your VPS provider's user data field at deploy time to pre-configure a hardened Linux server — no local tooling required. Prebuilts for Ubuntu 24.04, Ubuntu 26.04, Debian 13, CentOS Stream 10, and openSUSE Leap 16.0 are included.

## Quick deploy

See [prebuilt/README.md](prebuilt/README.md) for step-by-step instructions.

## What's included

See [docs/SECURITY.md](docs/SECURITY.md) for the full hardening details.

## Requirements

**Custom render** — Python 3.11+ and [uv](https://docs.astral.sh/uv/):

```sh
just setup
```

**VM testing** — additionally requires podman (or docker) and a host with KVM:

```sh
just vm setup    # download cloud images (one-time)
just vm image    # build the container image (one-time)
```

`just` is optional — see the Justfile for the equivalent `uv run python` commands.

## Custom render

To use your own username, timezone, or locale:

```sh
mkdir user
cat > user/user.yaml <<EOF
username: jane
timezone: America/Chicago
locale: en_US.UTF-8
ssh_authorized_keys:
  - ssh-ed25519 AAAA... you@host
# or:
# ssh_import_id:
#   - gh:yourgithubusername
EOF

just render --workspace user/
# Output: user/ubuntu24.04.yaml, user/ubuntu26.04.yaml, user/debian13.yaml, user/centos10.yaml

just render --workspace user/ --distro ubuntu24.04
# Output: user/ubuntu24.04.yaml (single target)

just render --workspace user/ --distro debian13
# Output: user/debian13.yaml (single target)
```

`user/` is gitignored — safe for personal configs.

`ssh_authorized_keys` (paste your public key) and `ssh_import_id` (import from GitHub, e.g. `gh:username`) are both supported; at least one is required when rendering to a custom workspace. The rendered YAML embeds the keys directly in the cloud-config — no reliance on provider key injection, which often writes to the `root` account only.

Note: Debian 13 currently omits the top-level cloud-init `locale:` setting due to a Debian/cloud-init bug. The value in `user.yaml` still applies to the Ubuntu and RPM-family targets.

Validate an existing file without re-rendering:

```sh
just render --validate-only path/to/cloud-init.yaml
```

## Testing (dev)

Unit tests:

```sh
just test
just test-vm-unit
```

VM integration tests boot a real distro cloud image via QEMU:

```sh
just vm test prebuilt/ubuntu24.04.yaml   # run integration tests
just vm shell prebuilt/ubuntu24.04.yaml  # interactive SSH session into a booted VM
just vm test prebuilt/debian13.yaml      # run integration tests against Debian 13
just vm test prebuilt/centos10.yaml      # run integration tests against CentOS Stream 10
just vm check                            # check for updated cloud images
```
