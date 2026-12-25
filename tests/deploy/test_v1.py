"""v1 deployment in deploy/action.yml and the root action.yml.

#18 replaces both; remove this module with them.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[2]
DIGEST = 'sha256:' + 'a' * 64
IMAGE = 'ghcr.io/example/app@' + DIGEST

on_linux = unittest.skipUnless(sys.platform == 'linux', 'v1 deployment needs Bash 4 and GNU sed')


def steps(file):
    return yaml.safe_load((ROOT / file).read_text())['runs']['steps']


def step(file, name):
    return next(step for step in steps(file) if step.get('name') == name)


def resolve(**inputs):
    """Run the resolve step with valid inputs, except those given here."""
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / 'output'
        output.touch()
        env = dict(os.environ, IMAGE=IMAGE, REGISTRY='', DIGEST='', SERVICE_NAME='user-api',
                   SSH_HOST='host', SSH_USER='user', SSH_KEY='key', WORKING_DIRECTORY='.',
                   COMPOSE_FILE='', ENV_FILE='.env', GITHUB_OUTPUT=str(output))
        env.update(inputs)
        script = step('deploy/action.yml', 'Resolve and validate published image')['run']
        result = subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', script],
                                env=env, capture_output=True, text=True)
        return result, dict(line.split('=', 1) for line in output.read_text().splitlines())


@on_linux
class ResolveTest(unittest.TestCase):
    def test_accepts_image_reference(self):
        result, outputs = resolve(IMAGE='ghcr.io/example/app@sha256:' + 'a' * 64)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(outputs['image'], 'ghcr.io/example/app@sha256:' + 'a' * 64)
        self.assertEqual(outputs['digest'], 'sha256:' + 'a' * 64)

    def test_accepts_registry_and_digest(self):
        result, outputs = resolve(IMAGE='', REGISTRY='ghcr.io/example/app',
                                  DIGEST='sha256:' + 'a' * 64)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(outputs['image'], 'ghcr.io/example/app@sha256:' + 'a' * 64)
        self.assertEqual(outputs['digest'], 'sha256:' + 'a' * 64)

    def test_derives_variable_from_service_name(self):
        result, outputs = resolve(SERVICE_NAME='user-api')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(outputs['service_name'], 'user-api')
        self.assertEqual(outputs['variable'], 'USER_API')

    def test_prints_only_masks_for_the_encoded_paths(self):
        result, outputs = resolve(WORKING_DIRECTORY="/srv/private app's",
                                  COMPOSE_FILE='config/production.yml',
                                  ENV_FILE='config/private.env')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(outputs['working_directory'], 'L3Nydi9wcml2YXRlIGFwcCdz')
        self.assertEqual(outputs['compose_file'], 'Y29uZmlnL3Byb2R1Y3Rpb24ueW1s')
        self.assertEqual(outputs['env_file'], 'Y29uZmlnL3ByaXZhdGUuZW52')
        self.assertEqual(result.stdout, '::add-mask::L3Nydi9wcml2YXRlIGFwcCdz\n'
                                        '::add-mask::Y29uZmlnL3Byb2R1Y3Rpb24ueW1s\n'
                                        '::add-mask::Y29uZmlnL3ByaXZhdGUuZW52\n')

    def test_does_not_mask_an_empty_path(self):
        result, outputs = resolve(WORKING_DIRECTORY='.', COMPOSE_FILE='', ENV_FILE='.env')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(outputs['compose_file'], '')
        self.assertEqual(result.stdout, '::add-mask::Lg==\n::add-mask::LmVudg==\n')

    def test_rejects_tag(self):
        result, outputs = resolve(IMAGE='ghcr.io/example/app:latest')
        self.assertEqual(result.returncode, 1)
        self.assertIn('Provide image as repository@sha256:digest', result.stderr)
        self.assertEqual(outputs, {})

    def test_rejects_second_line_in_image(self):
        result, outputs = resolve(IMAGE='ghcr.io/example/app@sha256:' + 'a' * 64 + '\nevil')
        self.assertEqual(result.returncode, 1)
        self.assertIn('Provide image as repository@sha256:digest', result.stderr)
        self.assertEqual(outputs, {})

    def test_rejects_digest_without_registry(self):
        result, outputs = resolve(IMAGE='', REGISTRY='', DIGEST='sha256:' + 'a' * 64)
        self.assertEqual(result.returncode, 1)
        self.assertIn('Provide image as repository@sha256:digest', result.stderr)
        self.assertEqual(outputs, {})

    def test_rejects_digest_that_differs_from_image(self):
        result, outputs = resolve(IMAGE='ghcr.io/example/app@sha256:' + 'a' * 64,
                                  DIGEST='sha256:' + 'b' * 64)
        self.assertEqual(result.returncode, 1)
        self.assertIn('image conflicts with registry or digest', result.stderr)
        self.assertEqual(outputs, {})

    def test_rejects_shell_code_in_service_name(self):
        result, outputs = resolve(SERVICE_NAME='app; touch /tmp/injected')
        self.assertEqual(result.returncode, 1)
        self.assertIn('Provide a valid Docker Compose service-name', result.stderr)
        self.assertEqual(outputs, {})

    def test_rejects_missing_ssh_key(self):
        result, outputs = resolve(SSH_KEY='')
        self.assertEqual(result.returncode, 1)
        self.assertIn('ssh-host, ssh-user, and ssh-key are required', result.stderr)
        self.assertEqual(outputs, {})


class RemoteTest(unittest.TestCase):
    """Run the remote script in a temporary login directory with a `docker` command from the test."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()

    def install_docker(self, script):
        (self.home / 'docker').write_text('#!/bin/sh\n' + script)
        (self.home / 'docker').chmod(0o755)

    def run_remote_script(self, inputs=None, shell='sh', **env):
        result, outputs = resolve(**(inputs or {}))
        self.assertEqual(result.returncode, 0, result.stderr)
        script = step('deploy/action.yml', 'Deploy over SSH')['with']['script']
        for name, value in outputs.items():
            script = script.replace('${{ steps.image.outputs.' + name + ' }}', value)
        return subprocess.run([shell, '-c', script], cwd=self.home, capture_output=True, text=True,
                              env=dict(os.environ, PATH=f"{self.home}:{os.environ['PATH']}", **env))


@on_linux
class RemoteUpdateTest(RemoteTest):
    def setUp(self):
        super().setUp()
        # Record the directory and each argument, and fail on the subcommand named by $FAIL.
        self.install_docker('{ printf "%s:" "$PWD"; printf " [%s]" "$@"; echo; } >> "$LOG"\n'
                            'case " $* " in *" $FAIL "*) exit 42;; esac\n')

    def deploy(self, inputs=None, shell='sh', fail='nothing'):
        return self.run_remote_script(inputs, shell, LOG=str(self.home / 'docker.log'), FAIL=fail)

    def commands(self):
        """Return the recorded commands, with the random candidate suffix replaced."""
        log = self.home / 'docker.log'
        text = log.read_text() if log.exists() else ''
        return re.sub(r'\.env\.\w{6}\]', '.env.CANDIDATE]', text).splitlines()

    def test_changes_only_the_service_image(self):
        (self.home / '.env').write_text('OTHER=keep\nUSER_API_IMAGE_DIGEST=old\n')
        result = self.deploy()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.home / '.env').read_text(),
                         f'OTHER=keep\nUSER_API_IMAGE_DIGEST={DIGEST}\n\nUSER_API_IMAGE={IMAGE}\n')

    def test_validates_then_pulls_then_starts_the_service(self):
        (self.home / '.env').write_text('USER_API_IMAGE_DIGEST=old\n')
        result = self.deploy()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.commands(), [
            f'{self.home}: [compose] [--env-file] [.env.CANDIDATE] [config] [--quiet]',
            f'{self.home}: [compose] [--env-file] [.env] [pull] [user-api]',
            f'{self.home}: [compose] [--env-file] [.env] [up] [-d] [--no-deps] [--no-build] [user-api]',
        ])

    def test_second_deployment_leaves_the_same_environment(self):
        (self.home / '.env').write_text('OTHER=keep\nUSER_API_IMAGE_DIGEST=old\n')
        first = self.deploy()
        second = self.deploy()
        self.assertEqual((first.returncode, second.returncode), (0, 0), second.stderr)
        self.assertEqual((self.home / '.env').read_text(),
                         f'OTHER=keep\nUSER_API_IMAGE_DIGEST={DIGEST}\n\nUSER_API_IMAGE={IMAGE}\n')
        self.assertEqual(self.commands(), [
            f'{self.home}: [compose] [--env-file] [.env.CANDIDATE] [config] [--quiet]',
            f'{self.home}: [compose] [--env-file] [.env] [pull] [user-api]',
            f'{self.home}: [compose] [--env-file] [.env] [up] [-d] [--no-deps] [--no-build] [user-api]',
            f'{self.home}: [compose] [--env-file] [.env.CANDIDATE] [config] [--quiet]',
            f'{self.home}: [compose] [--env-file] [.env] [pull] [user-api]',
            f'{self.home}: [compose] [--env-file] [.env] [up] [-d] [--no-deps] [--no-build] [user-api]',
        ])

    def test_works_when_the_login_shell_is_bash(self):
        (self.home / '.env').write_text('OTHER=keep\nUSER_API_IMAGE_DIGEST=old\n')
        result = self.deploy(shell='bash')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.home / '.env').read_text(),
                         f'OTHER=keep\nUSER_API_IMAGE_DIGEST={DIGEST}\n\nUSER_API_IMAGE={IMAGE}\n')

    def test_relative_paths_with_shell_characters(self):
        app = self.home / "remote app's $(touch injected)"
        (app / 'config').mkdir(parents=True)
        (app / "config/production's.env").write_text('OTHER=keep\nUSER_API_IMAGE_DIGEST=old\n')
        (self.home / '.env').write_text('OTHER=untouched\n')
        result = self.deploy({'WORKING_DIRECTORY': "remote app's $(touch injected)",
                              'COMPOSE_FILE': 'config/compose production.yml',
                              'ENV_FILE': "config/production's.env"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((app / "config/production's.env").read_text(),
                         f'OTHER=keep\nUSER_API_IMAGE_DIGEST={DIGEST}\n\nUSER_API_IMAGE={IMAGE}\n')
        self.assertEqual((self.home / '.env').read_text(), 'OTHER=untouched\n')
        self.assertFalse((self.home / 'injected').exists())
        self.assertEqual(self.commands(), [
            f"{app}: [compose] [--env-file] [config/production's.env.CANDIDATE]"
            ' [-f] [config/compose production.yml] [config] [--quiet]',
            f"{app}: [compose] [--env-file] [config/production's.env]"
            ' [-f] [config/compose production.yml] [pull] [user-api]',
            f"{app}: [compose] [--env-file] [config/production's.env]"
            ' [-f] [config/compose production.yml] [up] [-d] [--no-deps] [--no-build] [user-api]',
        ])

    def test_absolute_paths_with_shell_characters(self):
        app = self.home / "remote app's $(touch injected)"
        (app / 'config').mkdir(parents=True)
        (app / "config/production's.env").write_text('OTHER=keep\nUSER_API_IMAGE_DIGEST=old\n')
        result = self.deploy({'WORKING_DIRECTORY': f'{app}',
                              'COMPOSE_FILE': f'{app}/config/compose production.yml',
                              'ENV_FILE': f"{app}/config/production's.env"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((app / "config/production's.env").read_text(),
                         f'OTHER=keep\nUSER_API_IMAGE_DIGEST={DIGEST}\n\nUSER_API_IMAGE={IMAGE}\n')
        self.assertFalse((self.home / 'injected').exists())
        self.assertEqual(self.commands(), [
            f"{app}: [compose] [--env-file] [{app}/config/production's.env.CANDIDATE]"
            f' [-f] [{app}/config/compose production.yml] [config] [--quiet]',
            f"{app}: [compose] [--env-file] [{app}/config/production's.env]"
            f' [-f] [{app}/config/compose production.yml] [pull] [user-api]',
            f"{app}: [compose] [--env-file] [{app}/config/production's.env]"
            f' [-f] [{app}/config/compose production.yml] [up] [-d] [--no-deps] [--no-build] [user-api]',
        ])

    def test_env_file_starting_with_a_hyphen(self):
        app = self.home / "remote app's $(touch injected)"
        app.mkdir()
        (app / '-production.env').write_text('USER_API_IMAGE_DIGEST=old\n')
        result = self.deploy({'WORKING_DIRECTORY': "remote app's $(touch injected)",
                              'COMPOSE_FILE': 'config/compose production.yml',
                              'ENV_FILE': '-production.env'})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((app / '-production.env').read_text(),
                         f'USER_API_IMAGE_DIGEST={DIGEST}\n\nUSER_API_IMAGE={IMAGE}\n')
        self.assertFalse((self.home / 'injected').exists())
        self.assertEqual(self.commands(), [
            f'{app}: [compose] [--env-file] [-production.env.CANDIDATE]'
            ' [-f] [config/compose production.yml] [config] [--quiet]',
            f'{app}: [compose] [--env-file] [-production.env]'
            ' [-f] [config/compose production.yml] [pull] [user-api]',
            f'{app}: [compose] [--env-file] [-production.env]'
            ' [-f] [config/compose production.yml] [up] [-d] [--no-deps] [--no-build] [user-api]',
        ])

    def test_missing_working_directory_stops_before_docker(self):
        (self.home / '.env').write_text('USER_API_IMAGE_DIGEST=old\n')
        result = self.deploy({'WORKING_DIRECTORY': 'missing'})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.commands(), [])
        self.assertEqual((self.home / '.env').read_text(), 'USER_API_IMAGE_DIGEST=old\n')

    def test_missing_env_file_stops_before_docker(self):
        (self.home / '.env').write_text('USER_API_IMAGE_DIGEST=old\n')
        result = self.deploy({'ENV_FILE': 'missing.env'})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.commands(), [])
        self.assertEqual((self.home / '.env').read_text(), 'USER_API_IMAGE_DIGEST=old\n')

    def test_missing_digest_variable_stops_before_docker(self):
        (self.home / '.env').write_text('OTHER=keep\n')
        result = self.deploy()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr,
                         'Missing required digest variable: USER_API_IMAGE_DIGEST\n')
        self.assertEqual(self.commands(), [])
        self.assertEqual((self.home / '.env').read_text(), 'OTHER=keep\n')
        self.assertEqual(list(self.home.glob('.env.*')), [])

    def test_rejected_compose_file_leaves_the_environment_unchanged(self):
        (self.home / '.env').write_text('USER_API_IMAGE_DIGEST=old\n')
        result = self.deploy(fail='config')
        self.assertEqual(result.returncode, 42)
        self.assertEqual((self.home / '.env').read_text(), 'USER_API_IMAGE_DIGEST=old\n')
        self.assertEqual(list(self.home.glob('.env.*')), [])
        self.assertEqual(self.commands(), [
            f'{self.home}: [compose] [--env-file] [.env.CANDIDATE] [config] [--quiet]',
        ])

    def test_failed_pull_does_not_start_the_service(self):
        (self.home / '.env').write_text('USER_API_IMAGE_DIGEST=old\n')
        result = self.deploy(fail='pull')
        self.assertEqual(result.returncode, 42)
        self.assertEqual(list(self.home.glob('.env.*')), [])
        self.assertEqual(self.commands(), [
            f'{self.home}: [compose] [--env-file] [.env.CANDIDATE] [config] [--quiet]',
            f'{self.home}: [compose] [--env-file] [.env] [pull] [user-api]',
        ])

    def test_failed_start_fails_the_deployment(self):
        (self.home / '.env').write_text('USER_API_IMAGE_DIGEST=old\n')
        result = self.deploy(fail='up')
        self.assertEqual(result.returncode, 42)
        self.assertEqual(list(self.home.glob('.env.*')), [])


@on_linux
class RemoteComposeTest(RemoteTest):
    """Validate with the real `docker compose config`; every other command only leaves a file."""

    def setUp(self):
        super().setUp()
        real_docker = shutil.which('docker')
        self.assertIsNotNone(real_docker, 'Install the Docker CLI to run this test')
        self.install_docker(
            'case " $* " in\n'
            f'*" config "*) "{real_docker}" "$@" || exit\n'
            f'  "{real_docker}" compose --env-file "$3" config --images > validated-image;;\n'
            '*) touch deployed;;\n'
            'esac\n')

    def test_valid_compose_file_uses_the_new_digest_over_a_stale_variable(self):
        (self.home / '.env').write_text('USER_API_IMAGE_DIGEST=old\n')
        (self.home / 'compose.yaml').write_text(
            'services:\n'
            '  user-api:\n'
            '    image: ghcr.io/example/app@${USER_API_IMAGE_DIGEST}\n'
            '    env_file: .env\n')
        result = self.run_remote_script(USER_API_IMAGE_DIGEST='stale')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.home / 'validated-image').read_text(), IMAGE + '\n')
        self.assertTrue((self.home / 'deployed').exists())
        self.assertIn(f'USER_API_IMAGE_DIGEST={DIGEST}\n', (self.home / '.env').read_text())
        self.assertEqual(list(self.home.glob('.env.*')), [])

    def test_service_name_starting_with_a_digit(self):
        (self.home / '.env').write_text('1API_IMAGE_DIGEST=old\n')
        (self.home / 'compose.yaml').write_text(
            'services:\n'
            '  1api:\n'
            f'    image: {IMAGE}\n'
            '    env_file: .env\n')
        result = self.run_remote_script({'SERVICE_NAME': '1api'})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.home / 'validated-image').read_text(), IMAGE + '\n')
        self.assertTrue((self.home / 'deployed').exists())
        self.assertIn(f'1API_IMAGE_DIGEST={DIGEST}\n', (self.home / '.env').read_text())

    def test_invalid_compose_file_is_not_deployed(self):
        (self.home / '.env').write_text('USER_API_IMAGE_DIGEST=old\n')
        (self.home / 'compose.yaml').write_text(
            'services:\n'
            '  user-api:\n'
            '    image: ghcr.io/example/app@${USER_API_IMAGE_DIGEST}\n'
            '    invalid_property: true\n')
        result = self.run_remote_script()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.home / 'deployed').exists())
        self.assertEqual((self.home / '.env').read_text(), 'USER_API_IMAGE_DIGEST=old\n')
        self.assertEqual(list(self.home.glob('.env.*')), [])


class ActionTest(unittest.TestCase):
    def test_deploy_action_only_resolves_and_deploys(self):
        self.assertEqual([step['name'] for step in steps('deploy/action.yml')],
                         ['Resolve and validate published image', 'Deploy over SSH'])

    def test_deploy_action_dry_run_skips_validation(self):
        self.assertEqual(step('deploy/action.yml', 'Resolve and validate published image')['if'],
                         "inputs.dry-run != 'true'")

    def test_deploy_action_dry_run_skips_deployment(self):
        self.assertEqual(step('deploy/action.yml', 'Deploy over SSH')['if'],
                         "inputs.dry-run != 'true'")

    def test_root_action_checks_required_inputs_first(self):
        self.assertEqual(steps('action.yml')[0]['name'], 'Validate required inputs (non dry-run)')

    def test_resolved_values_reach_the_deployment_in_both_actions(self):
        self.assertEqual(step('deploy/action.yml', 'Resolve and validate published image')['id'],
                         'image')
        self.assertEqual(step('action.yml', 'Resolve and validate published image')['id'], 'image')

    def test_root_action_validates_like_the_deploy_action(self):
        self.assertEqual(step('action.yml', 'Resolve and validate published image')['run'],
                         step('deploy/action.yml', 'Resolve and validate published image')['run'])

    def test_root_action_deploys_like_the_deploy_action(self):
        self.assertEqual(step('action.yml', 'Deploy over SSH')['with']['script'],
                         step('deploy/action.yml', 'Deploy over SSH')['with']['script'])

    def test_root_action_does_not_put_inputs_into_its_validation_script(self):
        self.assertNotIn('${{', step('action.yml', 'Validate required inputs (non dry-run)')['run'])
