# Home Assistant automations

The private automation library for **ha-homelab**, running on the `h7` Home Assistant container in k3s. It contains all **130 active automations** imported from `/config/automations`, with readable English names, stable identities, descriptions, explicit execution modes, and five stored traces per automation.

The initial migration preserves every trigger, condition, action, delay, template, target, execution limit, and configured initial state. Existing notification text is retained because it is part of the running behavior.

## Layout

- `config/` — one automation per YAML file. Numeric filename prefixes preserve the original include order.
- `migration/automations.json` — original names, persistent entity IDs, new display names, and behavior fingerprints.
- `archive/` — five definitions that were already inactive; `.yaml.disabled` files are excluded from Home Assistant's YAML loader.
- `tools/` — offline validation, identity seed generation, and runtime verification.

The [home-assistant repository](https://github.com/ha-homelab/home-assistant) pins this repository as a submodule and assembles its `config/` contents into the runtime `/config/automations/` directory. Home Assistant uses:

```yaml
automation: !include_dir_merge_list automations/
```

## Validate locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python tools/validate.py
```

For independent comparison with the original private snapshot:

```bash
.venv/bin/python tools/validate.py --baseline /path/to/original/config
```

Validation rejects duplicate YAML keys, duplicate identities, missing files, changed registration order, and any change to the imported runtime behavior. CI runs these checks and a Gitleaks scan. Changing runtime behavior later requires deliberately reviewing and updating its fingerprint in the migration record.

## First deployment

Follow [MIGRATION.md](MIGRATION.md). **Seed identities using the original aliases before deploying the renamed configuration.** Of the 130 automations, 126 previously had no registry identity; assigning an ID and renaming one in the same first reload can change its entity ID and break dashboard references.

Deploying these files does not require restarting the Home Assistant pod. Configuration validation and controlled automation reloads are handled through the root repository's deployment workflow.

## Editing rules

1. Keep the `id` stable for the lifetime of an automation. Never regenerate it when changing a name or moving a file.
2. Keep existing `automation.*` entity IDs stable. Dashboard and integration references use those identifiers.
3. Explain the purpose and relevant timing in English. Treat thresholds, service targets, templates, and trigger IDs as runtime behavior.
4. Preserve execution modes and limits unless a separately reviewed behavior change requires otherwise.
5. Never commit tokens, passwords, `secrets.yaml`, `.storage`, or raw backups, even though this repository is private.

See [KNOWN-BASELINE.md](KNOWN-BASELINE.md) for inherited behavior and the boundary of the initial migration.
