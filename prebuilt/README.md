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

Open your chosen YAML file and pick one of these options (in order of preference):

**Option A — Provider UI (recommended)**
Most VPS providers let you inject SSH keys at server creation time via their UI. If so, leave the SSH section in the config commented out — nothing to change.

**Option B — GitHub import**
Uncomment `ssh_import_id` and replace the placeholder with your GitHub username. Your public keys are fetched from `github.com/<username>.keys` at first boot:

```yaml
ssh_import_id:
  - gh:yourgithubusername
```

**Option C — Paste directly**
Uncomment `ssh_authorized_keys` and paste your public key:

```yaml
ssh_authorized_keys:
  - ssh-ed25519 AAAA... you@host
```

To generate an SSH key pair, see the [GitHub docs](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/generating-a-new-ssh-key-and-adding-it-to-the-ssh-agent).

## Step 3 - Deploy

Create a new server and paste the YAML as user data.

> **Note:** The prebuilt config creates a user named `user`. Connect with:
> ```
> ssh user@<server-ip>
> ```

- GCP: Custom metadata → `user-data`
- DigitalOcean: Advanced options → User data
- Hetzner: User data field in the server creation form
- AWS EC2: Advanced details → User data
