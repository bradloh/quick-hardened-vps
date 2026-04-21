# Cloud-init schema source

Vendored from upstream for cloud-init YAML validation.

Source upstream:

- Repository: `canonical/cloud-init`
- Path: `cloudinit/config/schemas/schema-cloud-config-v1.json`
- URL: `https://raw.githubusercontent.com/canonical/cloud-init/main/cloudinit/config/schemas/schema-cloud-config-v1.json`

## Update process

Download the latest upstream schema:

```bash
curl -fsSL "https://raw.githubusercontent.com/canonical/cloud-init/main/cloudinit/config/schemas/schema-cloud-config-v1.json" -o "src/schemas/schema-cloud-config-v1.json"
```

If upstream makes breaking schema changes, pin to a specific cloud-init tag or commit and note that in this file.
