"""Read YAML and compare the behavior of the imported automations."""

import copy
import hashlib
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
METADATA = frozenset({'id', 'alias', 'description', 'trace'})
TOP_LEVEL_ALIASES = {'trigger': 'triggers', 'condition': 'conditions', 'action': 'actions'}


class UniqueKeyLoader(yaml.SafeLoader):
    """Reject duplicate mapping keys instead of silently discarding one."""


def unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in result:
            raise ValueError(f'duplicate YAML key {key!r} on line {key_node.start_mark.line + 1}')
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)


def read_yaml(path):
    return yaml.load(Path(path).read_text(), Loader=UniqueKeyLoader)


def behavior(value):
    """Ignore reviewed metadata and normalize only documented equivalent defaults."""
    result = copy.deepcopy(value)
    for key in METADATA:
        result.pop(key, None)
    result.setdefault('mode', 'single')
    for old, new in TOP_LEVEL_ALIASES.items():
        if old in result:
            if new in result:
                raise ValueError(f'both {old} and {new} are present')
            result[new] = result.pop(old)
    return result


def fingerprint(value):
    canonical = json.dumps(behavior(value), sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(canonical.encode()).hexdigest()


def read_manifest():
    return json.loads((ROOT / 'migration/automations.json').read_text())


def seed_value(value, entry):
    """Add registry identities while retaining every original name and setting."""
    seeded = copy.deepcopy(value)
    for key in (*METADATA, 'mode'):
        seeded.pop(key, None)
    seeded.update(entry['previous_metadata'])
    seeded['id'] = entry['id']
    for old, new in TOP_LEVEL_ALIASES.items():
        if old in entry['previous_top_level_keys'] and new in seeded:
            seeded[old] = seeded.pop(new)
    return seeded
