"""Run the deploy action's own steps against a throwaway server.

One container runs a real sshd and its own Docker daemon with Compose. A second one stands in for
the GitHub runner, so the server has nothing on it except what arrives over SSH.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
ACTION = yaml.safe_load((ROOT / 'deploy/action.yml').read_text())
REPOSITORY = 'ghcr.io/containerd/busybox'
OLD_DIGEST = 'sha256:141c253bc4c3fd0a201d32dc1f493bcf3fff003b6df416dea4f41046e0f37d47'  # 1.28
NEW_DIGEST = 'sha256:7b3ccabffc97de872a30dfd234fd972a66d247c8cfc69b0550f276481852627c'  # 1.36
NEW_IMAGE = f'{REPOSITORY}@{NEW_DIGEST}'
REMOTE_PATH = '/srv/app'
# How the GitHub runner starts a step with "shell: bash".
SHELL = ['bash', '--noprofile', '--norc', '-eo', 'pipefail', '-c']

COMPOSE = f'''\
name: shop
services:
  user-api:
    image: {REPOSITORY}@${{USER_API_IMAGE_DIGEST}}
    command: ["sh", "-c", "touch /tmp/ready; exec sleep 600"]
    init: true
    healthcheck: {{test: ["CMD", "test", "-f", "/tmp/ready"], interval: 1s, retries: 3}}
'''


def docker(*arguments, check=True, input=None):
    # Decode here because text mode would turn \r\n into \n.
    result = subprocess.run(['docker', *arguments], input=input and input.encode(), capture_output=True)
    result.stdout, result.stderr = result.stdout.decode(), result.stderr.decode()
    if check and result.returncode:
        raise RuntimeError(f'docker {arguments[0]} failed: {result.stdout}{result.stderr}')
    return result


def action_inputs(host, key, host_key, overrides):
    return {'image': NEW_IMAGE, 'service': 'user-api', 'remote-path': REMOTE_PATH, 'ssh-host': host,
            'ssh-user': 'deployer', 'ssh-key': key, 'ssh-known-hosts': f'{host} {host_key}', **overrides}


def step_environment(step, inputs):
    """Resolve a step's env the way the runner does."""
    return {name: re.sub(r'\$\{\{ inputs\.([a-z-]+) \}\}', lambda match: inputs[match[1]], value)
            for name, value in step.get('env', {}).items()}


class ValidationTest(unittest.TestCase):
    """The first step checks every input on the runner, so a bad one never reaches the server."""

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            for name, passphrase in (('key', ''), ('locked', 'secret')):
                subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', passphrase, '-C', '',
                                '-f', f'{directory}/{name}'], check=True)
            cls.key, cls.public_key, cls.locked_key = (
                Path(directory, name).read_text().rstrip('\n') for name in ('key', 'key.pub', 'locked'))

    def validate(self, **overrides):
        inputs = action_inputs('server.example', self.key, self.public_key, overrides)
        step = ACTION['runs']['steps'][0]
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([*SHELL, step['run']],
                                    env=dict(os.environ, RUNNER_TEMP=directory,
                                             **step_environment(step, inputs)),
                                    capture_output=True, text=True)
            self.assertEqual(os.listdir(directory), [], 'the private key was left on the runner')
        return result

    def test_inputs_are_exactly_the_required_ones(self):
        self.assertEqual({name for name, definition in ACTION['inputs'].items()
                          if definition['required'] and 'default' not in definition},
                         {'image', 'service', 'remote-path', 'ssh-host', 'ssh-user', 'ssh-key',
                          'ssh-known-hosts'})
        self.assertEqual(len(ACTION['inputs']), 7)

    def test_valid_inputs_are_accepted(self):
        for inputs in ({}, {'service': 'Web_2'}, {'remote-path': "/srv/it's an app"},
                       {'ssh-user': 'first.last'}, {'ssh-key': self.key + '\n'},
                       {'ssh-known-hosts': f'server.example,192.0.2.1 {self.public_key}\n'}):
            with self.subTest(inputs):
                result = self.validate(**inputs)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_invalid_inputs_are_named(self):
        for name, values in {
            'image': ('', 'ghcr.io/example/app:latest', 'ghcr.io/example/app', NEW_IMAGE + '\nx',
                      NEW_IMAGE + '0', NEW_IMAGE.replace('busybox', 'BusyBox'), '@' + NEW_DIGEST,
                      'docker.io/library/busybox@' + NEW_DIGEST, 'ghcr.io/a$(id)@' + NEW_DIGEST),
            'service': ('', 'app; id', '-app', 'app\nid', '.*'),
            'remote-path': ('', 'srv/app', './app', '~/app', '/srv/app\nid'),
            'ssh-host': ('', '-oProxyCommand=id', 'user@server.example', 'server.example:22', 'a b'),
            'ssh-user': ('', '-l', 'a b', 'a\nb'),
            'ssh-key': ('', 'not a key', self.public_key, self.locked_key),
            'ssh-known-hosts': ('', self.public_key, 'other.example ' + self.public_key),
        }.items():
            for value in values:
                with self.subTest(name=name, value=value):
                    result = self.validate(**{name: value})
                    self.assertNotEqual(result.returncode, 0)
                    self.assertRegex(result.stderr, f'^{name} ')
                    self.assertNotIn('PRIVATE KEY', result.stdout + result.stderr)


class DeployTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        name = f'deploy-test-{os.getpid()}'
        cls.server, cls.runner = name + '-server', name + '-runner'
        docker('build', '-q', '-t', 'deploy-test-server', str(ROOT / 'tests/server'))
        docker('network', 'create', name)
        cls.addClassCleanup(docker, 'network', 'rm', name)
        docker('run', '-d', '--privileged', '--name', cls.server, '--network', name, 'deploy-test-server')
        cls.addClassCleanup(docker, 'rm', '-fv', cls.server)
        docker('run', '-d', '--init', '--name', cls.runner, '--network', name, '--entrypoint', 'sleep',
               'deploy-test-server', 'infinity')
        cls.addClassCleanup(docker, 'rm', '-fv', cls.runner)
        docker('cp', str(ROOT / 'deploy'), cls.runner + ':/action')
        for _ in range(60):
            if docker('exec', cls.server, 'docker', 'info', check=False).returncode == 0:
                break
            time.sleep(1)
        else:
            logs = docker('logs', cls.server)
            raise RuntimeError('The server did not start: ' + logs.stdout + logs.stderr)
        cls.key = cls.on_server('cat /root/client-key')
        cls.host_key = cls.on_server('cut -d" " -f1,2 /etc/ssh/ssh_host_ed25519_key.pub').strip()

    @classmethod
    def on_server(cls, script, **options):
        return docker('exec', '-i', cls.server, 'bash', '-euc', script, **options).stdout

    def prepare(self, compose=COMPOSE, env='USER_API_IMAGE_DIGEST=\n', path=REMOTE_PATH):
        """Replace the app with one whose .env is the only thing the SSH user can write."""
        self.on_server(f'''
            docker ps -aq | xargs -r docker rm -f
            rm -rf {REMOTE_PATH}; mkdir -p "{path}"; cd "{path}"
            cat > compose.yaml
            touch .env; chown -R owner:deployer .; chmod 755 .; chmod 644 compose.yaml; chmod 660 .env
        ''', input=compose)
        self.on_server(f'cat > "{path}/.env"', input=env)

    def deploy(self, **overrides):
        inputs = action_inputs(self.server, self.key, self.host_key, overrides)
        for step in ACTION['runs']['steps']:
            env = {'GITHUB_ACTION_PATH': '/action', 'RUNNER_TEMP': '/tmp', **step_environment(step, inputs)}
            result = docker('exec', *(f'--env={name}={value}' for name, value in env.items()), self.runner,
                            *SHELL, step['run'], check=False)
            if result.returncode:
                break
        return result

    def containers(self):
        """Every container on the server, by Compose service name."""
        ids = self.on_server('docker ps -aq').split()
        if not ids:
            return {}
        return {item['Config']['Labels']['com.docker.compose.service']: item
                for item in json.loads(self.on_server('docker inspect ' + ' '.join(ids)))}

    def env_file(self):
        return self.on_server(f'cat {REMOTE_PATH}/.env')

    def assertDeployed(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        container = self.containers()['user-api']
        self.assertEqual(container['Config']['Image'], NEW_IMAGE)
        self.assertEqual(container['State']['Health']['Status'], 'healthy')

    def assertStopped(self, result, *messages):
        self.assertNotEqual(result.returncode, 0)
        for message in messages:
            self.assertIn(message, result.stderr)
        self.assertEqual(self.containers(), {})

    def test_healthy_image_is_deployed(self):
        self.prepare()
        self.assertDeployed(self.deploy())

    def test_only_the_requested_service_changes(self):
        # The build context does not exist, so an attempt to build would fail the deployment.
        self.prepare(COMPOSE + f'''\
    build: ./missing
    depends_on: [database]
  database:
    image: {REPOSITORY}@{OLD_DIGEST}
  worker:
    image: {REPOSITORY}@{OLD_DIGEST}
    command: sleep 600
    init: true
''')
        self.on_server(f'cd {REMOTE_PATH}; docker compose up -d worker')
        worker = self.containers()['worker']

        self.assertDeployed(self.deploy())

        containers = self.containers()
        self.assertEqual(set(containers), {'user-api', 'worker'})
        self.assertEqual(containers['worker']['Id'], worker['Id'])
        self.assertEqual(containers['worker']['State']['StartedAt'], worker['State']['StartedAt'])

    def test_job_waits_until_the_service_is_healthy(self):
        self.prepare(COMPOSE.replace('touch /tmp/ready;', 'sleep 4; touch /tmp/ready;')
                     .replace('retries: 3', 'retries: 30'))
        self.assertDeployed(self.deploy())

    def test_service_that_never_becomes_healthy_fails_the_job(self):
        self.prepare(COMPOSE.replace('touch /tmp/ready;', ''))
        result = self.deploy()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('Deployed', result.stdout)
        self.assertIn('user-api did not become healthy', result.stderr)

    def test_project_name_comes_from_the_compose_file(self):
        for line in ('name: shop', 'name: "shop"', "name: 'shop'  # the shop"):
            with self.subTest(line):
                self.prepare(COMPOSE.replace('name: shop', line),
                             'COMPOSE_PROJECT_NAME=other\nUSER_API_IMAGE_DIGEST=\n')
                self.assertDeployed(self.deploy())
                labels = self.containers()['user-api']['Config']['Labels']
                self.assertEqual(labels['com.docker.compose.project'], 'shop')

    def test_missing_project_name_stops_the_job(self):
        self.prepare(COMPOSE.replace('name: shop\n', ''))
        self.assertStopped(self.deploy(), 'compose.yaml needs a top-level name:')
        self.assertEqual(self.env_file(), 'USER_API_IMAGE_DIGEST=\n')

    def test_only_the_digest_value_changes_in_the_environment_file(self):
        before = ('# settings\r\n\nQUOTED="a|b & \\\\1 $HOME"\nOLD_USER_API_IMAGE_DIGEST=keep\n'
                  'USER_API_IMAGE_DIGEST={}  # set by CI\n  SPACED = value \nLAST=no newline{}')
        for ending in ('', '\n', '\n\n\n'):
            with self.subTest(ending=ending):
                self.prepare(env=before.format(OLD_DIGEST, ending))
                stat = f'stat -c "%i %U:%G %a" {REMOTE_PATH}/.env'
                attributes = self.on_server(stat)
                self.assertDeployed(self.deploy())
                self.assertEqual(self.env_file(), before.format(NEW_DIGEST, ending))
                self.assertEqual(self.on_server(stat), attributes)

    def test_digest_line_keeps_its_form(self):
        for line in ('USER_API_IMAGE_DIGEST={}  # set by CI', 'export USER_API_IMAGE_DIGEST={}'):
            for old in ('', OLD_DIGEST, ' ' + OLD_DIGEST, f'"{OLD_DIGEST}"'):
                with self.subTest(line=line, old=old):
                    self.prepare(env=line.format(old) + '\n')
                    self.assertDeployed(self.deploy())
                    self.assertEqual(self.env_file(), line.format(NEW_DIGEST) + '\n')

    def test_directory_that_the_ssh_user_cannot_write(self):
        self.prepare()
        self.on_server(f'! su deployer -c "touch {REMOTE_PATH}/new" 2>/dev/null')
        self.assertDeployed(self.deploy())
        self.assertEqual(self.on_server(f'ls -A {REMOTE_PATH}').split(), ['.env', 'compose.yaml'])

    def test_missing_or_duplicated_digest_variable_stops_the_job(self):
        for env, problem in (('OTHER=1\nMY_USER_API_IMAGE_DIGEST=\n', 'found 0'),
                             ('USER_API_IMAGE_DIGEST=\nUSER_API_IMAGE_DIGEST=\n', 'found 2'),
                             ('USER_API_IMAGE_DIGEST=\nexport USER_API_IMAGE_DIGEST=\n', 'found 2'),
                             ('USER_API_IMAGE_DIGEST=\n  USER_API_IMAGE_DIGEST = x\n', 'found 2')):
            with self.subTest(problem):
                self.prepare(env=env)
                self.assertStopped(self.deploy(), 'USER_API_IMAGE_DIGEST must appear exactly once in .env',
                                   problem)
                self.assertEqual(self.env_file(), env)

    def test_compose_file_that_does_not_use_the_image_fails_the_job(self):
        # A dependency that does use the image must not hide the problem.
        self.prepare(COMPOSE.replace('${USER_API_IMAGE_DIGEST}', OLD_DIGEST) + f'''\
    depends_on: [migrate]
  migrate:
    image: {REPOSITORY}@${{USER_API_IMAGE_DIGEST}}
''')
        self.assertStopped(self.deploy(), f'compose.yaml does not use {NEW_IMAGE} for user-api')

    def test_wrong_host_key_stops_before_anything_runs(self):
        self.prepare()
        other_key = docker('exec', self.runner, 'sh', '-c', 'rm -f /tmp/other*; ssh-keygen -q -t ed25519 '
                           '-N "" -f /tmp/other; cut -d" " -f1,2 /tmp/other.pub').stdout.strip()
        result = self.deploy(**{'ssh-known-hosts': f'{self.server} {other_key}'})
        self.assertStopped(result, 'Host key verification failed')
        self.assertEqual(self.env_file(), 'USER_API_IMAGE_DIGEST=\n')

    def test_remote_path_is_never_run_as_a_command(self):
        path = f"{REMOTE_PATH}/it's $(touch injected); touch injected"
        self.prepare(path=path.replace('$', r'\$'))
        self.assertDeployed(self.deploy(**{'remote-path': path}))
        self.assertEqual(self.on_server('find / -name injected -not -path "/proc/*"'), '')

    def test_files_the_ssh_user_cannot_use_stop_the_job(self):
        for command in ('rm compose.yaml', 'chmod 600 compose.yaml', 'rm .env', 'chmod 640 .env'):
            with self.subTest(command):
                self.prepare()
                self.on_server(f'cd {REMOTE_PATH}; {command}')
                self.assertStopped(self.deploy(), 'must hold a readable compose.yaml and a writable .env')


if __name__ == '__main__':
    unittest.main()
