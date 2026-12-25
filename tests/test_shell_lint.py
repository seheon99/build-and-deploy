"""shellcheck on the shell in action files and on shell scripts.

actionlint checks the shell in workflow files, but it does not read action files.
"""
from pathlib import Path
import subprocess
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]


def shellcheck(script):
    """Return what shellcheck reports, which is empty for a clean script."""
    result = subprocess.run(['shellcheck', '--severity=info', '--shell=bash', '-'],
                            input=script, capture_output=True, text=True)
    return result.stdout + result.stderr


def shell_steps(file):
    return {step['name']: step['run']
            for step in yaml.safe_load((ROOT / file).read_text())['runs']['steps'] if 'run' in step}


class ShellcheckTest(unittest.TestCase):
    def test_reports_an_unquoted_variable(self):
        self.assertIn('SC2086', shellcheck('echo $IMAGE\n'))

    def test_reports_nothing_for_a_quoted_variable(self):
        self.assertEqual(shellcheck('echo "$IMAGE"\n'), '')


class BuildActionTest(unittest.TestCase):
    def test_validate_inputs(self):
        self.assertEqual(shellcheck(shell_steps('build/action.yml')['Validate inputs']), '')

    def test_export_published_image(self):
        self.assertEqual(shellcheck(shell_steps('build/action.yml')['Export published image']), '')

    def test_every_shell_step_has_a_test_above(self):
        self.assertEqual(list(shell_steps('build/action.yml')),
                         ['Validate inputs', 'Export published image'])


class DeployActionTest(unittest.TestCase):
    def test_resolve_and_validate_published_image(self):
        self.assertEqual(shellcheck(
            shell_steps('deploy/action.yml')['Resolve and validate published image']), '')

    def test_every_shell_step_has_a_test_above(self):
        self.assertEqual(list(shell_steps('deploy/action.yml')),
                         ['Resolve and validate published image'])


class RootActionTest(unittest.TestCase):
    def test_validate_required_inputs(self):
        self.assertEqual(shellcheck(
            shell_steps('action.yml')['Validate required inputs (non dry-run)']), '')

    def test_sign_the_published_image(self):
        self.assertEqual(shellcheck(
            shell_steps('action.yml')['Sign the published Docker image (skip on dry-run)']), '')

    def test_resolve_and_validate_published_image(self):
        self.assertEqual(shellcheck(
            shell_steps('action.yml')['Resolve and validate published image']), '')

    def test_every_shell_step_has_a_test_above(self):
        self.assertEqual(list(shell_steps('action.yml')),
                         ['Validate required inputs (non dry-run)',
                          'Sign the published Docker image (skip on dry-run)',
                          'Resolve and validate published image'])


class RepositoryTest(unittest.TestCase):
    def test_every_action_has_a_test_class_above(self):
        files = [*ROOT.rglob('action.yml'), *ROOT.rglob('action.yaml')]
        self.assertEqual(sorted(str(file.relative_to(ROOT)) for file in files),
                         ['action.yml', 'build/action.yml', 'deploy/action.yml'])

    def test_every_shell_script_has_a_test(self):
        # Add a named test for each script and list it here.
        self.assertEqual(sorted(str(file.relative_to(ROOT)) for file in ROOT.rglob('*.sh')), [])
