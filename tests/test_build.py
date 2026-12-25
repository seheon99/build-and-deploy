import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
DIGEST = 'sha256:' + 'a' * 64


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.build = yaml.safe_load((ROOT / 'build/action.yml').read_text())
        self.steps = self.build['runs']['steps']

    def run_step(self, step, **env):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'output'
            output.touch()
            result = subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', step['run']],
                                    env=dict(os.environ, GITHUB_OUTPUT=str(output), **env),
                                    capture_output=True, text=True)
            return result, output.read_text()

    def validate(self, image='ghcr.io/example/app', push='true'):
        return self.run_step(self.steps[0], IMAGE=image, PUSH=push)[0]

    def test_accepts_lowercase_ghcr_repositories(self):
        for image in ('ghcr.io/example/app', 'ghcr.io/example/group/app',
                      'ghcr.io/my-org/my_app.web', 'ghcr.io/my--org/my__app'):
            with self.subTest(image=image):
                result = self.validate(image)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_rejects_anything_else_as_image(self):
        for image in ('', 'example/app', 'docker.io/example/app', 'ghcr.io/example',
                      'ghcr.io/Example/app', 'ghcr.io/example/App', 'GHCR.io/example/app',
                      'ghcr.io/example/app:latest', 'ghcr.io/example/app@' + DIGEST,
                      'ghcr.io/example/app/', 'ghcr.io//app', 'ghcr.io/example/-app',
                      'https://ghcr.io/example/app', 'ghcr.io.evil.com/example/app',
                      'ghcr.io/example/app,evil', 'ghcr.io/example/app\nevil',
                      ' ghcr.io/example/app'):
            with self.subTest(image=image):
                result = self.validate(image)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('image', result.stderr)

    def test_rejects_push_values_other_than_true_and_false(self):
        for push in ('true', 'false'):
            with self.subTest(push=push):
                result = self.validate(push=push)
                self.assertEqual(result.returncode, 0, result.stderr)
        for push in ('', 'False', 'no', 'false\ntrue'):
            with self.subTest(push=push):
                result = self.validate(push=push)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('push', result.stderr)

    def test_interface(self):
        inputs = {name: (definition['required'], definition.get('default'))
                  for name, definition in self.build['inputs'].items()}
        self.assertEqual(inputs, {'image': (True, None), 'context': (False, '.'),
                                  'build-args': (False, ''), 'push': (False, 'true')})
        self.assertEqual(set(self.build['outputs']), {'image'})
        self.assertEqual(self.build['outputs']['image']['value'],
                         '${{ steps.image.outputs.image }}')

    def test_output_is_digest_reference(self):
        step = next(step for step in self.steps if step.get('id') == 'image')
        result, output = self.run_step(step, IMAGE='ghcr.io/example/app', DIGEST=DIGEST)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output, f'image=ghcr.io/example/app@{DIGEST}\n')

    def test_login_and_output_are_skipped_without_push(self):
        login = [step for step in self.steps if 'login-action' in step.get('uses', '')]
        output = [step for step in self.steps if step.get('id') == 'image']
        self.assertEqual([step['if'] for step in login + output], ["inputs.push == 'true'"] * 2)
        build = next(step for step in self.steps if step.get('id') == 'build')
        self.assertEqual(build['with']['push'], '${{ inputs.push }}')

    def test_tags_only_the_commit_sha(self):
        build = next(step for step in self.steps if step.get('id') == 'build')
        self.assertEqual(build['with']['tags'], '${{ inputs.image }}:${{ github.sha }}')

    def test_leaves_checkout_and_signing_out(self):
        text = (ROOT / 'build/action.yml').read_text()
        self.assertNotIn('actions/checkout', text)
        self.assertNotIn('cosign', text)


if __name__ == '__main__':
    unittest.main()
