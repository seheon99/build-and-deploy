"""The Tailscale step of deploy/action.yml. Joining a real tailnet is not tested in CI."""
import unittest

from deploy.action import load, step


class TailscaleTest(unittest.TestCase):
    def test_uses_the_official_action_at_v4_4_0(self):
        self.assertEqual(step('Connect to Tailscale')['uses'],
                         'tailscale/github-action@064b10558093f38325e838ddea35486bdc6b1d5c')

    def test_joins_with_the_federated_identity(self):
        self.assertEqual(step('Connect to Tailscale')['with']['oauth-client-id'],
                         '${{ inputs.tailscale-client-id }}')
        self.assertEqual(step('Connect to Tailscale')['with']['audience'],
                         '${{ inputs.tailscale-audience }}')

    def test_joins_with_the_fixed_tag(self):
        self.assertEqual(step('Connect to Tailscale')['with']['tags'], 'tag:ci-deploy')

    def test_pings_the_ssh_host(self):
        self.assertEqual(step('Connect to Tailscale')['with']['ping'], '${{ inputs.ssh-host }}')

    def test_passes_no_other_setting(self):
        # In particular: no auth key and no OAuth client secret.
        self.assertEqual(set(step('Connect to Tailscale')['with']),
                         {'oauth-client-id', 'audience', 'tags', 'ping'})

    def test_runs_after_validation_and_before_ssh(self):
        self.assertEqual([entry['name'] for entry in load()['runs']['steps']],
                         ['Validate inputs', 'Connect to Tailscale', 'Deploy over SSH'])
