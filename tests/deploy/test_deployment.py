"""The deploy step of deploy/action.yml, run against a throwaway server over real SSH."""
import subprocess
import time
import unittest

from deploy.action import ACTION, step, step_environment


OLD_DIGEST = 'sha256:141c253bc4c3fd0a201d32dc1f493bcf3fff003b6df416dea4f41046e0f37d47'  # 1.28
NEW_DIGEST = 'sha256:7b3ccabffc97de872a30dfd234fd972a66d247c8cfc69b0550f276481852627c'  # 1.36
NEW_IMAGE = 'ghcr.io/containerd/busybox@' + NEW_DIGEST


def docker(*arguments, **options):
    return subprocess.run(['docker', *arguments], capture_output=True, text=True, **options)


class DeploymentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = ACTION.parents[1] / 'tests/deploy/fixtures/server'
        docker('build', '-t', 'deploy-test-server', str(fixture), check=True)
        cls.container = docker('run', '-d', '--privileged', 'deploy-test-server', check=True).stdout.strip()
        cls.addClassCleanup(docker, 'rm', '-fv', cls.container)
        deadline = time.monotonic() + 60
        while docker('exec', cls.container, 'docker', 'info').returncode:
            if time.monotonic() > deadline:
                raise RuntimeError(docker('logs', cls.container).stderr)
            time.sleep(1)
        cls.host_key = cls.on_server('cut -d" " -f1,2 /etc/ssh/ssh_host_ed25519_key.pub')

    @classmethod
    def on_server(cls, script, **options):
        return docker('exec', '-i', cls.container, 'bash', '-euc', script, check=True, **options).stdout.strip()

    def prepare(self, compose, env):
        """Create an app with nothing running. The SSH user can write .env but not the directory."""
        self.on_server('docker ps -aq | xargs -r docker rm -f; mkdir -p /srv/app; cat > /srv/app/compose.yaml',
                       input=compose)
        self.on_server('cd /srv/app; cat > .env; chown root:deployer .env; chmod 660 .env', input=env)

    def deploy(self, image, service, known_hosts):
        """Run the deploy step inside the container, so it connects to localhost."""
        deploy = step('Deploy over SSH')
        env = {'RUNNER_TEMP': '/tmp', **step_environment(deploy, {
            'image': image, 'service': service, 'remote-path': '/srv/app',
            'ssh-host': 'localhost', 'ssh-user': 'deployer', 'ssh-key': self.on_server('cat /root/key'),
            'ssh-known-hosts': known_hosts})}
        return docker('exec', *(f'--env={name}={value}' for name, value in env.items()), self.container,
                      'bash', '-e', '-o', 'pipefail', '-c', deploy['run'])

    def test_healthy_image_is_deployed_and_only_its_digest_changes(self):
        self.prepare(compose='''\
services:
  user-api:
    image: ghcr.io/containerd/busybox@${USER_API_IMAGE_DIGEST}
    command: sh -c "sleep 3; touch /tmp/ready; exec sleep 600"
    healthcheck: {test: test -f /tmp/ready, interval: 1s, retries: 30}
    depends_on: [database]
  database:
    image: ghcr.io/containerd/busybox@${USER_API_IMAGE_DIGEST}
''', env=f'FIRST=1\nUSER_API_IMAGE_DIGEST={OLD_DIGEST}\nOLD_USER_API_IMAGE_DIGEST=keep\n')

        result = self.deploy(image=NEW_IMAGE, service='user-api',
                             known_hosts='localhost ' + self.host_key)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.on_server('docker ps -a --format "{{.Names}}"'), 'app-user-api-1')
        self.assertEqual(self.on_server('docker inspect -f "{{.Config.Image}} {{.State.Health.Status}}" '
                                        'app-user-api-1'), NEW_IMAGE + ' healthy')
        self.assertEqual(self.on_server('cat /srv/app/.env'),
                         f'FIRST=1\nUSER_API_IMAGE_DIGEST={NEW_DIGEST}\nOLD_USER_API_IMAGE_DIGEST=keep')
        self.assertEqual(self.on_server('stat -c "%U:%G %a" /srv/app/.env'), 'root:deployer 660')

    def test_image_that_does_not_become_healthy_fails_the_job(self):
        self.prepare(compose='''\
services:
  user-api:
    image: ghcr.io/containerd/busybox@${USER_API_IMAGE_DIGEST}
    command: sleep 600
    healthcheck: {test: "false", interval: 1s, retries: 1}
''', env='USER_API_IMAGE_DIGEST=\n')

        result = self.deploy(image=NEW_IMAGE, service='user-api',
                             known_hosts='localhost ' + self.host_key)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('app-user-api-1 is unhealthy', result.stderr)

    def test_missing_digest_variable_changes_nothing(self):
        self.prepare(compose='''\
services:
  user-api:
    image: ghcr.io/containerd/busybox@${USER_API_IMAGE_DIGEST}
''', env='OTHER=1\n')

        result = self.deploy(image=NEW_IMAGE, service='user-api',
                             known_hosts='localhost ' + self.host_key)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('USER_API_IMAGE_DIGEST is missing from .env', result.stderr)
        self.assertEqual(self.on_server('cat /srv/app/.env'), 'OTHER=1')
        self.assertEqual(self.on_server('docker ps -aq'), '')

    def test_wrong_host_key_stops_before_anything_runs(self):
        self.prepare(compose='''\
services:
  user-api:
    image: ghcr.io/containerd/busybox@${USER_API_IMAGE_DIGEST}
''', env='USER_API_IMAGE_DIGEST=\n')

        # A matching system-wide key must not override the supplied key.
        self.addCleanup(self.on_server, 'rm -f /etc/ssh/ssh_known_hosts')
        self.on_server('cat > /etc/ssh/ssh_known_hosts', input='localhost ' + self.host_key + '\n')

        # The client's own public key is a valid key, but not the server's.
        result = self.deploy(image=NEW_IMAGE, service='user-api',
                             known_hosts='localhost ' + self.on_server('cat /root/key.pub'))

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Host key verification failed', result.stderr)
        self.assertEqual(self.on_server('cat /srv/app/.env'), 'USER_API_IMAGE_DIGEST=')
        self.assertEqual(self.on_server('docker ps -aq'), '')
