"""Third-party actions are pinned to a commit SHA in every action and workflow file."""
from pathlib import Path
import re
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[2]
SHA = '0123456789abcdef0123456789abcdef01234567'
# GitHub's own actions may use a version tag; everything else needs a commit SHA.
PINNED = re.compile(r'\./.*|[^@]+@[0-9a-f]{40}|docker://[^@]+@sha256:[0-9a-f]{64}'
                    r'|actions/[^@]+@v\d+(\.\d+){0,2}')


def is_pinned(reference):
    return PINNED.fullmatch(reference) is not None


def references(node):
    """Return every `uses:` value in parsed YAML, at any depth."""
    if isinstance(node, list):
        return [reference for item in node for reference in references(item)]
    if isinstance(node, dict):
        own = [node['uses']] if isinstance(node.get('uses'), str) else []
        return own + references(list(node.values()))
    return []


def unpinned(text):
    return [reference for reference in references(yaml.safe_load(text))
            if not is_pinned(reference)]


class RuleTest(unittest.TestCase):
    def test_accepts_third_party_commit_sha(self):
        self.assertTrue(is_pinned('owner/action@' + SHA))

    def test_accepts_third_party_commit_sha_with_path(self):
        self.assertTrue(is_pinned('owner/repo/path@' + SHA))

    def test_accepts_docker_digest(self):
        self.assertTrue(is_pinned('docker://alpine@sha256:' + 'a' * 64))

    def test_accepts_action_in_this_repository(self):
        self.assertTrue(is_pinned('./build'))

    def test_accepts_github_action_major_version(self):
        self.assertTrue(is_pinned('actions/checkout@v7'))

    def test_accepts_github_action_full_version_with_path(self):
        self.assertTrue(is_pinned('actions/cache/restore@v4.2.0'))

    def test_accepts_github_action_commit_sha(self):
        self.assertTrue(is_pinned('actions/checkout@' + SHA))

    def test_rejects_third_party_version_tag(self):
        self.assertFalse(is_pinned('owner/action@v1'))

    def test_rejects_third_party_branch(self):
        self.assertFalse(is_pinned('owner/action@main'))

    def test_rejects_third_party_short_sha(self):
        self.assertFalse(is_pinned('owner/action@0123abc'))

    def test_rejects_third_party_without_version(self):
        self.assertFalse(is_pinned('owner/action'))

    def test_rejects_third_party_reusable_workflow_version_tag(self):
        self.assertFalse(is_pinned('owner/repo/.github/workflows/ci.yml@v1'))

    def test_rejects_docker_tag(self):
        self.assertFalse(is_pinned('docker://alpine:3'))

    def test_rejects_github_action_branch(self):
        self.assertFalse(is_pinned('actions/checkout@main'))

    def test_rejects_github_action_without_version(self):
        self.assertFalse(is_pinned('actions/checkout'))

    def test_rejects_owner_that_only_starts_with_actions(self):
        self.assertFalse(is_pinned('actions-evil/checkout@v7'))

    def test_rejects_repository_named_actions(self):
        self.assertFalse(is_pinned('evil/actions/checkout@v7'))


class ReferencesTest(unittest.TestCase):
    def test_finds_actions_in_composite_steps(self):
        action = yaml.safe_load('runs: {steps: [{uses: a/one@v1}, {run: ls}, {uses: b/two@v2}]}')
        self.assertEqual(references(action), ['a/one@v1', 'b/two@v2'])

    def test_finds_actions_in_workflow_steps(self):
        workflow = yaml.safe_load('jobs: {test: {steps: [{uses: a/one@v1}]}}')
        self.assertEqual(references(workflow), ['a/one@v1'])

    def test_finds_reusable_workflows(self):
        workflow = yaml.safe_load('jobs: {call: {uses: a/one/.github/workflows/ci.yml@v1}}')
        self.assertEqual(references(workflow), ['a/one/.github/workflows/ci.yml@v1'])

    def test_reports_only_the_unpinned_action_in_a_file(self):
        self.assertEqual(unpinned(f'runs: {{steps: [{{uses: a/one@v1}}, {{uses: b/two@{SHA}}}]}}'),
                         ['a/one@v1'])


class RepositoryTest(unittest.TestCase):
    def test_root_action(self):
        self.assertEqual(unpinned((ROOT / 'action.yml').read_text()), [])

    def test_build_action(self):
        self.assertEqual(unpinned((ROOT / 'build/action.yml').read_text()), [])

    def test_deploy_action(self):
        self.assertEqual(unpinned((ROOT / 'deploy/action.yml').read_text()), [])

    def test_test_workflow(self):
        self.assertEqual(unpinned((ROOT / '.github/workflows/test.yml').read_text()), [])

    def test_action_and_workflow_files_are_exactly_those_tested_above(self):
        # For a new file, add a named test above and its path here.
        files = [*ROOT.rglob('action.yml'), *ROOT.rglob('action.yaml'),
                 *ROOT.glob('.github/workflows/*.yml'), *ROOT.glob('.github/workflows/*.yaml')]
        self.assertEqual(sorted(str(file.relative_to(ROOT)) for file in files),
                         ['.github/workflows/test.yml', 'action.yml', 'build/action.yml',
                          'deploy/action.yml'])
