"""build/action.yml: inputs, publishing and output."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml


ACTION = Path(__file__).resolve().parents[1] / 'build/action.yml'
IMAGE_ERROR = ('image must be a lowercase GHCR repository without a tag or digest, '
               'such as ghcr.io/owner/app\n')
PUSH_ERROR = 'push must be true or false\n'


def load():
    return yaml.safe_load(ACTION.read_text())


def step(name):
    return next(step for step in load()['runs']['steps'] if step.get('name') == name)


def step_using(action):
    return next(step for step in load()['runs']['steps']
                if step.get('uses', '').startswith(action + '@'))


def validate(image, push):
    return subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', step('Validate inputs')['run']],
                          env=dict(os.environ, IMAGE=image, PUSH=push),
                          capture_output=True, text=True)


class InterfaceTest(unittest.TestCase):
    def test_inputs_are_image_context_build_args_and_push(self):
        self.assertEqual(set(load()['inputs']), {'image', 'context', 'build-args', 'push'})

    def test_image_is_required(self):
        self.assertIs(load()['inputs']['image']['required'], True)
        self.assertNotIn('default', load()['inputs']['image'])

    def test_context_defaults_to_the_workspace(self):
        self.assertIs(load()['inputs']['context']['required'], False)
        self.assertEqual(load()['inputs']['context']['default'], '.')

    def test_build_args_default_to_empty(self):
        self.assertIs(load()['inputs']['build-args']['required'], False)
        self.assertEqual(load()['inputs']['build-args']['default'], '')

    def test_push_defaults_to_true(self):
        self.assertIs(load()['inputs']['push']['required'], False)
        self.assertEqual(load()['inputs']['push']['default'], 'true')

    def test_image_is_the_only_output(self):
        self.assertEqual(list(load()['outputs']), ['image'])
        self.assertEqual(load()['outputs']['image']['value'], '${{ steps.image.outputs.image }}')


class ImageValidationTest(unittest.TestCase):
    def test_runs_before_every_other_step(self):
        self.assertEqual(load()['runs']['steps'][0]['name'], 'Validate inputs')

    def test_accepts_owner_and_name(self):
        result = validate(image='ghcr.io/example/app', push='true')
        self.assertEqual((result.returncode, result.stderr), (0, ''))

    def test_accepts_nested_name(self):
        result = validate(image='ghcr.io/example/group/app', push='true')
        self.assertEqual((result.returncode, result.stderr), (0, ''))

    def test_accepts_single_separators(self):
        result = validate(image='ghcr.io/my-org/my_app.web', push='true')
        self.assertEqual((result.returncode, result.stderr), (0, ''))

    def test_accepts_double_hyphen_and_double_underscore(self):
        result = validate(image='ghcr.io/my--org/my__app', push='true')
        self.assertEqual((result.returncode, result.stderr), (0, ''))

    def test_rejects_empty_image(self):
        result = validate(image='', push='true')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))

    def test_rejects_missing_registry(self):
        result = validate(image='example/app', push='true')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))

    def test_rejects_another_registry(self):
        result = validate(image='docker.io/example/app', push='true')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))

    def test_rejects_registry_that_only_starts_with_ghcr_io(self):
        result = validate(image='ghcr.io.evil.com/example/app', push='true')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))

    def test_rejects_url(self):
        result = validate(image='https://ghcr.io/example/app', push='true')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))

    def test_rejects_missing_name(self):
        result = validate(image='ghcr.io/example', push='true')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))

    def test_rejects_empty_owner(self):
        result = validate(image='ghcr.io//app', push='true')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))

    def test_rejects_trailing_slash(self):
        result = validate(image='ghcr.io/example/app/', push='true')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))

    def test_rejects_name_starting_with_separator(self):
        result = validate(image='ghcr.io/example/-app', push='true')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))

    def test_rejects_uppercase_registry(self):
        result = validate(image='GHCR.io/example/app', push='true')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))

    def test_rejects_uppercase_owner(self):
        result = validate(image='ghcr.io/Example/app', push='true')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))

    def test_rejects_uppercase_name(self):
        result = validate(image='ghcr.io/example/App', push='true')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))

    def test_rejects_tag(self):
        result = validate(image='ghcr.io/example/app:latest', push='true')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))

    def test_rejects_digest(self):
        result = validate(image='ghcr.io/example/app@sha256:' + 'a' * 64, push='true')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))

    def test_rejects_comma(self):
        result = validate(image='ghcr.io/example/app,evil', push='true')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))

    def test_rejects_second_line(self):
        result = validate(image='ghcr.io/example/app\nevil', push='true')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))

    def test_rejects_leading_space(self):
        result = validate(image=' ghcr.io/example/app', push='true')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))

    def test_rejects_invalid_image_without_push(self):
        result = validate(image='ghcr.io/example/App', push='false')
        self.assertEqual((result.returncode, result.stderr), (1, IMAGE_ERROR))


class PushValidationTest(unittest.TestCase):
    def test_accepts_true(self):
        result = validate(image='ghcr.io/example/app', push='true')
        self.assertEqual((result.returncode, result.stderr), (0, ''))

    def test_accepts_false(self):
        result = validate(image='ghcr.io/example/app', push='false')
        self.assertEqual((result.returncode, result.stderr), (0, ''))

    def test_rejects_empty(self):
        result = validate(image='ghcr.io/example/app', push='')
        self.assertEqual((result.returncode, result.stderr), (1, PUSH_ERROR))

    def test_rejects_capitalized_false(self):
        result = validate(image='ghcr.io/example/app', push='False')
        self.assertEqual((result.returncode, result.stderr), (1, PUSH_ERROR))

    def test_rejects_no(self):
        result = validate(image='ghcr.io/example/app', push='no')
        self.assertEqual((result.returncode, result.stderr), (1, PUSH_ERROR))

    def test_rejects_second_line(self):
        result = validate(image='ghcr.io/example/app', push='false\ntrue')
        self.assertEqual((result.returncode, result.stderr), (1, PUSH_ERROR))


class PublishingTest(unittest.TestCase):
    def test_logs_in_only_when_pushing(self):
        self.assertEqual(step_using('docker/login-action')['if'], "inputs.push == 'true'")

    def test_publishes_only_when_pushing(self):
        self.assertEqual(step_using('docker/build-push-action')['with']['push'],
                         '${{ inputs.push }}')

    def test_tags_only_the_commit_sha(self):
        self.assertEqual(step_using('docker/build-push-action')['with']['tags'],
                         '${{ inputs.image }}:${{ github.sha }}')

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

    def test_uses_only_buildx_login_and_build_push(self):
        # In particular: no checkout, no cosign, and no second login.
        self.assertEqual([step['uses'].split('@')[0] for step in load()['runs']['steps']
                          if 'uses' in step],
                         ['docker/setup-buildx-action', 'docker/login-action',
                          'docker/build-push-action'])

    def test_runs_only_validation_and_export_as_shell(self):
        self.assertEqual([step['name'] for step in load()['runs']['steps'] if 'run' in step],
                         ['Validate inputs', 'Export published image'])
