"""Input definitions and validation in deploy/action.yml."""
import os
import subprocess
import unittest

from deploy.action import load, step, step_environment


VALID = {'image': 'ghcr.io/example/app@sha256:' + 'a' * 64, 'service': 'app',
         'remote-path': '/srv/app', 'ssh-host': 'server.example', 'ssh-user': 'deployer',
         'ssh-key': 'key', 'ssh-known-hosts': 'server.example ssh-ed25519 key',
         'tailscale-client-id': 'client', 'tailscale-audience': 'audience'}


OIDC = {'ACTIONS_ID_TOKEN_REQUEST_URL': 'https://example.com/token',
        'ACTIONS_ID_TOKEN_REQUEST_TOKEN': 'token'}


def validate(inputs, oidc=OIDC):
    validation = step('Validate inputs')
    return subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', validation['run']],
                          env={**os.environ, **step_environment(validation, inputs), **oidc},
                          capture_output=True, text=True)


class InputsTest(unittest.TestCase):
    def test_inputs_are_the_nine_required_ones(self):
        self.assertEqual({name: definition['required'] for name, definition in load()['inputs'].items()},
                         {'image': True, 'service': True, 'remote-path': True, 'ssh-host': True,
                          'ssh-user': True, 'ssh-key': True, 'ssh-known-hosts': True,
                          'tailscale-client-id': True, 'tailscale-audience': True})

    def test_validation_runs_first(self):
        self.assertEqual(load()['runs']['steps'][0]['name'], 'Validate inputs')

    def test_accepts_valid_inputs(self):
        result = validate(VALID)
        self.assertEqual((result.returncode, result.stderr), (0, ''))

    def test_requires_both_oidc_environment_variables(self):
        for name in OIDC:
            with self.subTest(name=name):
                result = validate(VALID, {**OIDC, name: ''})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('deploy requires id-token: write', result.stderr)

    def test_rejects_empty_image(self):
        result = validate({**VALID, 'image': ''})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('image is required', result.stderr)

    def test_rejects_empty_service(self):
        result = validate({**VALID, 'service': ''})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('service is required', result.stderr)

    def test_rejects_empty_remote_path(self):
        result = validate({**VALID, 'remote-path': ''})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('remote-path is required', result.stderr)

    def test_rejects_empty_ssh_host(self):
        result = validate({**VALID, 'ssh-host': ''})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('ssh-host is required', result.stderr)

    def test_rejects_empty_ssh_user(self):
        result = validate({**VALID, 'ssh-user': ''})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('ssh-user is required', result.stderr)

    def test_rejects_empty_ssh_key(self):
        result = validate({**VALID, 'ssh-key': ''})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('ssh-key is required', result.stderr)

    def test_rejects_empty_ssh_known_hosts(self):
        result = validate({**VALID, 'ssh-known-hosts': ''})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('ssh-known-hosts is required', result.stderr)

    def test_rejects_empty_tailscale_client_id(self):
        result = validate({**VALID, 'tailscale-client-id': ''})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('tailscale-client-id is required', result.stderr)

    def test_rejects_empty_tailscale_audience(self):
        result = validate({**VALID, 'tailscale-audience': ''})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('tailscale-audience is required', result.stderr)
