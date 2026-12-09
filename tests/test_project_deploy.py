import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_actions import IMAGE, ROOT


class ProjectDeployTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.compose = self.root / 'compose.yaml'
        self.compose.write_text('old configuration\n')
        self.env = self.root / '.env'
        self.env.write_text("SECRET='multiline\nTEXT=keep'\n")
        self.images = self.root / '.env.deploy-images'
        self.images.write_text('UNCHANGED_IMAGE=keep\n')
        docker = self.root / 'docker'
        docker.write_text("""#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys

args = sys.argv[1:]
command = next(value for value in args if value in ('config', 'pull', 'run', 'up'))
with open('docker.log', 'a') as log:
    log.write(json.dumps(args) + '\\n')
if command == os.environ.get('FAIL'):
    sys.exit(23)
if command == 'config':
    if '--services' in args:
        print('api\\nweb')
    else:
        print(json.dumps({'services': {
            'api': {'image': os.environ['API_IMAGE']},
            'web': {'image': os.environ['WEB_IMAGE']},
            'migrate': {'image': os.environ['API_IMAGE']},
        }}))
""")
        docker.chmod(0o755)
        self.options = dict(working_directory=str(self.root), compose_file='compose.yaml',
                            env_file='.env', compose='new configuration\n',
                            images={'api': IMAGE, 'web': IMAGE}, jobs=['migrate'])

    def deploy(self, failure=''):
        return subprocess.run(
            [sys.executable, str(ROOT / 'deploy/project.py')],
            input=json.dumps(self.options), text=True, capture_output=True,
            env=dict(os.environ, FAIL=failure, API_IMAGE=IMAGE, WEB_IMAGE=IMAGE,
                     PATH=str(self.root) + os.pathsep + os.environ['PATH']),
        )

    def commands(self):
        return [json.loads(line) for line in (self.root / 'docker.log').read_text().splitlines()]

    def assert_original_files(self):
        self.assertEqual(self.compose.read_text(), 'old configuration\n')
        self.assertEqual(self.images.read_text(), 'UNCHANGED_IMAGE=keep\n')
        self.assertEqual(self.env.read_text(), "SECRET='multiline\nTEXT=keep'\n")

    def test_updates_images_and_runs_job_before_starting_services(self):
        result = self.deploy()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.compose.read_text(), 'new configuration\n')
        self.assertEqual(self.env.read_text(), "SECRET='multiline\nTEXT=keep'\n")
        self.assertIn('UNCHANGED_IMAGE=keep\n', self.images.read_text())
        for service in ('API', 'WEB'):
            self.assertIn(f'{service}_IMAGE={IMAGE}\n', self.images.read_text())
            self.assertIn(f'{service}_IMAGE_DIGEST={IMAGE.split("@")[1]}\n', self.images.read_text())
        commands = self.commands()
        pull = commands[-3]
        self.assertEqual(pull[pull.index('pull') + 1:][:2], ['--policy', 'missing'])
        self.assertEqual(commands[-2][-1], 'migrate')
        self.assertIn('--rm', commands[-2])
        self.assertIn('--wait', commands[-1])
        self.assertIn('--no-build', commands[-1])

    def test_compose_only_deploy(self):
        self.options.update(images={}, jobs=[])
        result = self.deploy()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.compose.read_text(), 'new configuration\n')
        self.assertEqual(self.images.read_text(), 'UNCHANGED_IMAGE=keep\n')

    def test_validation_and_pull_failures_leave_live_files_untouched(self):
        for step in ('config', 'pull'):
            with self.subTest(step=step):
                result = self.deploy(step)
                self.assertEqual(result.returncode, 23, result.stderr)
                self.assert_original_files()
                self.assertTrue(all('up' not in args for args in self.commands()))

    def test_job_and_up_failures_restore_files(self):
        for step in ('run', 'up'):
            with self.subTest(step=step):
                log = self.root / 'docker.log'
                if log.exists():
                    log.unlink()
                result = self.deploy(step)
                self.assertEqual(result.returncode, 23, result.stderr)
                self.assert_original_files()
                if step == 'run':
                    self.assertTrue(all('up' not in args for args in self.commands()))

    def test_rolls_back_first_install(self):
        self.compose.unlink()
        self.images.unlink()
        result = self.deploy('up')
        self.assertEqual(result.returncode, 23, result.stderr)
        self.assertFalse(self.compose.exists())
        self.assertFalse(self.images.exists())

    def test_generated_ssh_script_with_real_compose_validation(self):
        docker = shutil.which('docker')
        if not docker or subprocess.run([docker, 'compose', 'version'],
                                        capture_output=True).returncode:
            self.skipTest('Docker Compose CLI unavailable')
        wrapper = self.root / 'docker'
        wrapper.write_text(wrapper.read_text().replace(
            "if command == 'config':",
            f"if command == 'config':\n    os.execv({docker!r}, [{docker!r}] + args)",
        ))
        self.options['working_directory'] = str(self.root / "project's $(touch injected)")
        remote = Path(self.options['working_directory'])
        remote.mkdir()
        self.env.rename(remote / '.env')
        self.images.rename(remote / '.env.deploy-images')
        (remote / 'job.env').write_text('DEPENDENCY=keep\n')
        source = self.root / 'source.yaml'
        source.write_text("""# $(touch injected)
services:
  api:
    image: ${API_IMAGE:?required}
    env_file: job.env
  web:
    image: ghcr.io/example/app@${WEB_IMAGE_DIGEST:?required}
  migrate:
    image: ${API_IMAGE:?required}
    profiles: [jobs]
    depends_on: [api]
""")
        output = self.root / 'output'
        env = dict(os.environ, PATH=str(self.root) + os.pathsep + os.environ['PATH'],
                   IMAGE='', REGISTRY='', DIGEST='', SERVICE_NAME='', SSH_HOST='host',
                   SSH_USER='user', SSH_KEY='key', WORKING_DIRECTORY=str(remote),
                   COMPOSE_FILE='compose.yaml', ENV_FILE='.env', COMPOSE_SOURCE=source.name,
                   IMAGES=json.dumps(self.options['images']), JOBS='migrate',
                   API_IMAGE='alpine:stale', WEB_IMAGE_DIGEST='sha256:' + 'b' * 64,
                   GITHUB_WORKSPACE=str(self.root), RUNNER_TEMP=str(self.root),
                   GITHUB_OUTPUT=str(output))
        result = subprocess.run([sys.executable, str(ROOT / 'deploy/prepare-project.py')],
                                env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        script = output.read_text().strip().split('=', 1)[1]
        result = subprocess.run(['sh', script], cwd=self.root, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((remote / 'compose.yaml').read_bytes(), source.read_bytes())
        self.assertFalse((self.root / 'injected').exists())
        self.assertFalse((remote / 'injected').exists())
