#!/usr/bin/env python3
"""Validate identities, ordering, YAML structure and imported runtime behavior."""

import argparse
import json
import re
from pathlib import Path

from config_contract import ROOT, fingerprint, read_manifest, read_yaml, seed_value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, help='Private original /config snapshot for independent comparison')
    args = parser.parse_args()
    manifest = read_manifest()
    entries = manifest['automations']
    files = sorted(str(path.relative_to(ROOT)) for path in (ROOT / 'config').rglob('*.yaml'))
    assert len(entries) == manifest['automation_count'] == 130, 'Unexpected automation count'
    assert files == [entry['file'] for entry in entries], 'Include order or file inventory changed'
    ids, aliases, entities = set(), set(), set()
    baseline_cache = {}
    for number, entry in enumerate(entries, 1):
        path = ROOT / entry['file']
        config = read_yaml(path)
        assert isinstance(config, list) and len(config) == 1, f'{path}: expected one-item automation list'
        value = config[0]
        assert isinstance(value, dict), f'{path}: automation must be a mapping'
        assert entry['order'] == number, f'{path}: registration order changed'
        for field, seen in [('id', ids), ('alias', aliases)]:
            assert isinstance(value.get(field), str) and value[field].strip(), f'{path}: missing {field}'
            assert value[field] == entry[field], f'{path}: {field} differs from migration map'
            assert value[field] not in seen, f'{path}: duplicate {field}'
            seen.add(value[field])
        assert entry['entity_id'] not in entities, f'{path}: duplicate existing entity ID'
        entities.add(entry['entity_id'])
        if entry['previous_id'] is not None:
            assert value['id'] == entry['previous_id'], f'{path}: existing registry identity changed'
        else:
            assert re.fullmatch(r'ha_homelab_[a-z0-9_]+', value['id']), f'{path}: invalid new identity'
        assert isinstance(value.get('description'), str) and value['description'].strip(), f'{path}: missing description'
        assert value.get('mode') in {'single', 'restart', 'queued', 'parallel'}, f'{path}: invalid mode'
        assert value.get('trace', {}).get('stored_traces') == 5, f'{path}: unexpected trace retention'
        assert 'triggers' in value and 'actions' in value, f'{path}: missing trigger/action section'
        assert fingerprint(value) == entry['behavior_sha256'], f'{path}: runtime behavior differs from imported baseline'
        seeded = seed_value(value, entry)
        assert seeded['alias'] == entry['previous_alias'], f'{path}: seed changed the original alias'
        assert fingerprint(seeded) == entry['behavior_sha256'], f'{path}: seed changed runtime behavior'
        if args.baseline:
            source = args.baseline / entry['source_file']
            if source not in baseline_cache:
                baseline_cache[source] = read_yaml(source)
            original = baseline_cache[source][entry['source_index']]
            assert fingerprint(original) == fingerprint(value), f'{path}: independent original comparison failed'
            original_with_id = dict(original, id=entry['id'])
            assert seeded == original_with_id, f'{path}: seed changes more than the new ID'
    for archived in manifest['inactive_sources']:
        path = ROOT / archived['file']
        assert path.is_file() and path.name.endswith('.yaml.disabled'), f'{path}: archive is missing or active'
        assert not path.is_relative_to(ROOT / 'config'), f'{path}: archive is in the active include tree'
    print(json.dumps({'automations': len(entries), 'preserved_existing_ids': manifest['preserved_existing_ids'],
                      'new_ids': len(entries) - manifest['preserved_existing_ids'], 'behavior': 'unchanged',
                      'seed': 'only missing IDs added', 'independent_baseline_checked': bool(args.baseline)}))


if __name__ == '__main__':
    main()
