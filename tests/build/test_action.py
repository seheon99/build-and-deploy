"""build/action.yml: interface, publishing and the image output."""
from pathlib import Path
import unittest

import yaml


ACTION = yaml.safe_load((Path(__file__).resolve().parents[2] / 'build/action.yml').read_text())
BUILDX, LOGIN, BUILD = ACTION['runs']['steps']


class BuildActionTest(unittest.TestCase):
    def test_image_is_the_only_required_input(self):
        self.assertEqual({name: ACTION['inputs'][name]['required'] for name in ACTION['inputs']},
                         {'image': True, 'context': False, 'build-args': False, 'push': False})

    def test_input_defaults(self):
        self.assertEqual(ACTION['inputs']['context']['default'], '.')
        self.assertEqual(ACTION['inputs']['build-args']['default'], '')
        self.assertEqual(ACTION['inputs']['push']['default'], 'true')

    def test_logs_in_only_when_pushing_outside_pull_requests(self):
        self.assertIn('docker/login-action@', LOGIN['uses'])
        self.assertEqual(LOGIN['id'], 'login')
        self.assertEqual(LOGIN['if'], "inputs.push == 'true'"
                         " && github.event_name != 'pull_request'"
                         " && github.event_name != 'pull_request_target'")

    def test_publishes_only_when_pushing(self):
        self.assertIn('docker/build-push-action@', BUILD['uses'])
        self.assertEqual(BUILD['with']['push'], "${{ steps.login.outcome == 'success' }}")

    def test_tags_only_the_commit_sha(self):
        self.assertEqual(BUILD['with']['tags'], '${{ inputs.image }}:${{ github.sha }}')

    def test_only_output_is_digest_reference_or_empty_without_push(self):
        self.assertEqual(set(ACTION['outputs']), {'image'})
        self.assertEqual(BUILD['id'], 'build')
        self.assertEqual(ACTION['outputs']['image']['value'],
                         "${{ steps.login.outcome == 'success' && steps.build.outputs.digest"
                         " && format('{0}@{1}', inputs.image, steps.build.outputs.digest) || '' }}")
