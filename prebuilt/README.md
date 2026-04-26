# Quickstart

Deploy a pre-rendered config to a new server with no local dependencies.

## Step 1 - Pick your distro

| File | Distro |
|---|---|
| `ubuntu24.04.yaml` | Ubuntu 24.04 LTS (Noble Numbat) |
| `ubuntu26.04.yaml` | Ubuntu 26.04 LTS (Resolute Raccoon) |
| `debian13.yaml` | Debian 13 (Trixie) |
| `centos10.yaml` | CentOS Stream 10 |
| `leap16.0.yaml` | openSUSE Leap 16.0 |

## Step 2 - Add your SSH key

Open your chosen YAML file and uncomment one of the two options below `groups:`.

> **Do not rely on your provider's SSH key UI.** Some providers inject keys to the
> `root` account only. Root login is disabled in this config, so those keys may not
> work and you could be locked out.

**Option A — Paste your public key directly:**

```yaml
ssh_authorized_keys:
  - ssh-ed25519 AAAA... you@host
```

To generate an SSH key pair, see the [GitHub docs](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/generating-a-new-ssh-key-and-adding-it-to-the-ssh-agent).

**Option B — Import from GitHub at first boot:**

```yaml
ssh_import_id:
  - gh:yourgithubusername
```

Your public keys are fetched from `github.com/<username>.keys` at boot.

## Step 3 - Deploy

Create a new server and paste the YAML as user data.

> **Note:** The prebuilt config creates a user named `user`. Connect with:
> ```
> ssh user@<server-ip>
> ```

- DigitalOcean: Advanced options → User data
- Hetzner: User data field in the server creation form
- AWS EC2: Advanced details → User data
- GCP: Custom metadata → `user-data`

## Custom username, timezone, or locale

The prebuilt configs use `username: user`, `timezone: UTC`, and `locale: en_US.UTF-8`. To change these, use the render path — see [Custom render](../README.md#custom-render) in the root README. Your SSH key is embedded in the rendered output; no in-file editing required.
