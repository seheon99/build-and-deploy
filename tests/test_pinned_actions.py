from pathlib import Path
import re
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
# GitHub's own actions may use a version tag; everything else needs a commit SHA.
PINNED = re.compile(r'[^@]+@[0-9a-f]{40}|docker://[^@]+@sha256:[0-9a-f]{64}'
                    r'|actions/[^@]+@v\d+(\.\d+){0,2}')


def references(node):
    """Yield every `uses:` value, from steps and from reusable workflow jobs."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == 'uses' and isinstance(value, str):
                yield value
            else:
                yield from references(value)
    elif isinstance(node, list):
        for item in node:
            yield from references(item)


def unpinned(text):
    return [reference for reference in references(yaml.safe_load(text))
            if not reference.startswith('./') and not PINNED.fullmatch(reference)]


class PinnedActionsTest(unittest.TestCase):
    def test_reports_references_that_can_move(self):
        moving = ['owner/action@v1', 'owner/action@main', 'owner/action@0123abc',
                  'owner/action', 'docker://alpine:3', 'actions/checkout', 'actions/checkout@main',
                  'actions-evil/checkout@v7', 'evil/actions/checkout@v7',
                  'owner/repo/.github/workflows/ci.yml@v1']
        allowed = ['actions/checkout@v7', 'actions/cache/restore@v4.2.0',
                   'owner/action@' + 'a' * 40, 'owner/repo/path@' + 'a' * 40, './build',
                   'docker://alpine@sha256:' + 'a' * 64]
        steps = [{'uses': reference} for reference in moving[:-1] + allowed]
        workflow = {'jobs': {'steps': {'steps': steps}, 'reusable': {'uses': moving[-1]}}}
        self.assertCountEqual(unpinned(yaml.safe_dump(workflow)), moving)

    def test_every_action_in_this_repo_is_pinned(self):
        files = [path for pattern in ('action.y*ml', '*/**/action.y*ml', '.github/workflows/*.y*ml')
                 for path in ROOT.glob(pattern)]
        self.assertIn(ROOT / 'build/action.yml', files)
        self.assertIn(ROOT / '.github/workflows/test.yml', files)
        for path in files:
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertEqual(unpinned(path.read_text()), [])


if __name__ == '__main__':
    unittest.main()
