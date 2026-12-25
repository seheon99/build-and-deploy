"""The image output of build/action.yml."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from build.action import load, step, step_using


class OutputTest(unittest.TestCase):
    def test_image_is_the_only_output(self):
        self.assertEqual(list(load()['outputs']), ['image'])
        self.assertEqual(load()['outputs']['image']['value'], '${{ steps.image.outputs.image }}')

    def test_returns_an_image_only_when_pushing(self):
        self.assertEqual(step('Export published image')['if'], "inputs.push == 'true'")

    def test_returns_repository_and_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'output'
            subprocess.run(['bash', '-e', '-o', 'pipefail', '-c',
                            step('Export published image')['run']],
                           env=dict(os.environ, IMAGE='ghcr.io/example/app',
                                    DIGEST='sha256:' + 'a' * 64, GITHUB_OUTPUT=str(output)),
                           check=True)
            self.assertEqual(output.read_text(),
                             'image=ghcr.io/example/app@sha256:' + 'a' * 64 + '\n')

    def test_output_uses_the_digest_of_the_build(self):
        self.assertEqual(step_using('docker/build-push-action')['id'], 'build')
        self.assertEqual(step('Export published image')['id'], 'image')
        self.assertEqual(step('Export published image')['env'],
                         {'IMAGE': '${{ inputs.image }}',
                          'DIGEST': '${{ steps.build.outputs.digest }}'})
