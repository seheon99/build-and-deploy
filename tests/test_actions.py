import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
DIGEST = 'sha256:' + 'a' * 64
IMAGE = 'ghcr.io/example/app@' + DIGEST


class ActionsTest(unittest.TestCase):
    def test_action_boundaries(self):
        build = yaml.safe_load((ROOT / 'build/action.yml').read_text())
        self.assertEqual(set(build['outputs']), {'image', 'digest'})
        self.assertFalse(any('ssh-action' in step.get('uses', '') for step in build['runs']['steps']))

    def test_build_outputs(self):
        build = yaml.safe_load((ROOT / 'build/action.yml').read_text())
        step = next(step for step in build['runs']['steps'] if step.get('id') == 'image')
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'output'
            subprocess.run(['bash', '-e', '-c', step['run']],
                           env=dict(os.environ, IMAGE='ghcr.io/example/app', DIGEST=DIGEST,
                                    GITHUB_OUTPUT=str(output)), check=True)
            self.assertEqual(output.read_text(), f'image={IMAGE}\ndigest={DIGEST}\n')
        self.assertEqual(step['if'], "inputs.dry-run != 'true'")
        push = next(step for step in build['runs']['steps'] if step.get('id') == 'build')
        self.assertEqual(push['with']['push'], "${{ inputs.dry-run != 'true' }}")


if __name__ == '__main__':
    unittest.main()
