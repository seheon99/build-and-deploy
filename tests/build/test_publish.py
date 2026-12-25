"""Login, tags and publishing in build/action.yml."""
import unittest

from build.action import load, step_using


class PublishTest(unittest.TestCase):
    def test_logs_in_only_when_pushing(self):
        self.assertEqual(step_using('docker/login-action')['if'], "inputs.push == 'true'")

    def test_publishes_only_when_pushing(self):
        self.assertEqual(step_using('docker/build-push-action')['with']['push'],
                         '${{ inputs.push }}')

    def test_tags_only_the_commit_sha(self):
        self.assertEqual(step_using('docker/build-push-action')['with']['tags'],
                         '${{ inputs.image }}:${{ github.sha }}')

    def test_uses_only_buildx_login_and_build_push(self):
        # In particular: no checkout, no cosign, and no second login.
        self.assertEqual([step['uses'].split('@')[0] for step in load()['runs']['steps']
                          if 'uses' in step],
                         ['docker/setup-buildx-action', 'docker/login-action',
                          'docker/build-push-action'])

    def test_runs_only_validation_and_export_as_shell(self):
        self.assertEqual([step['name'] for step in load()['runs']['steps'] if 'run' in step],
                         ['Validate inputs', 'Export published image'])
