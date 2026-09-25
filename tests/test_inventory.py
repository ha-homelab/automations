"""Retirements must not hide accidental deletion or identity reuse."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from config_contract import read_manifest, validate_inventory


class InventoryTest(unittest.TestCase):
    def setUp(self):
        self.manifest = deepcopy(read_manifest())
        self.files = [entry['file'] for entry in self.manifest['automations']]

    def test_reviewed_retirements_keep_the_complete_original_inventory(self):
        validate_inventory(self.manifest, self.files)
        self.assertEqual(self.manifest['automation_count'], 106)

    def test_missing_rule_cannot_be_hidden_by_lowering_the_count(self):
        self.manifest['automations'].pop()
        self.manifest['automation_count'] -= 1
        self.files.pop()
        with self.assertRaisesRegex(AssertionError, 'Original automation inventory'):
            validate_inventory(self.manifest, self.files)

    def test_retirement_requires_a_reason(self):
        self.manifest['retired_automations'][0]['retirement']['reason'] = ''
        with self.assertRaisesRegex(AssertionError, 'Retirement needs'):
            validate_inventory(self.manifest, self.files)

    def test_retired_identity_cannot_be_reused(self):
        self.manifest['automations'][0]['id'] = self.manifest['retired_automations'][0]['id']
        with self.assertRaisesRegex(AssertionError, 'Duplicate original id'):
            validate_inventory(self.manifest, self.files)
