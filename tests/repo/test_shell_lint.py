"""shellcheck on the shell in action files and on shell scripts.

actionlint checks the shell in workflow files, but it does not read action files.
"""
from pathlib import Path
import subprocess
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[2]


def shellcheck(script, shell):
    """Return what shellcheck reports, which is empty for a clean script."""
    result = subprocess.run(['shellcheck', '--severity=info', f'--shell={shell}', '-'],
                            input=script, capture_output=True, text=True)
    return result.stdout + result.stderr


def shell_steps(file):
    return [step for step in yaml.safe_load((ROOT / file).read_text())['runs']['steps']
            if 'run' in step]


def lint_step(file, name):
    step = next(step for step in shell_steps(file) if step['name'] == name)
    return shellcheck(step['run'], shell=step['shell'])


class ShellcheckTest(unittest.TestCase):
    def test_reports_an_unquoted_variable(self):
        self.assertIn('SC2086', shellcheck('echo $IMAGE\n', shell='bash'))

    def test_reports_nothing_for_a_quoted_variable(self):
        self.assertEqual(shellcheck('echo "$IMAGE"\n', shell='bash'), '')

    def test_reports_bash_syntax_in_an_sh_script(self):
        self.assertIn('SC3010', shellcheck('[[ -n "$IMAGE" ]]\n', shell='sh'))


class BuildActionTest(unittest.TestCase):
    def test_validate_inputs(self):
        self.assertEqual(lint_step('build/action.yml', 'Validate inputs'), '')

    def test_export_published_image(self):
        self.assertEqual(lint_step('build/action.yml', 'Export published image'), '')

    def test_shell_steps_are_exactly_those_tested_above(self):
        self.assertEqual([step['name'] for step in shell_steps('build/action.yml')],
                         ['Validate inputs', 'Export published image'])


class DeployActionTest(unittest.TestCase):
    def test_resolve_and_validate_published_image(self):
        self.assertEqual(
            lint_step('deploy/action.yml', 'Resolve and validate published image'), '')

    def test_shell_steps_are_exactly_those_tested_above(self):
        self.assertEqual([step['name'] for step in shell_steps('deploy/action.yml')],
                         ['Resolve and validate published image'])


class RootActionTest(unittest.TestCase):
    def test_validate_required_inputs(self):
        self.assertEqual(
            lint_step('action.yml', 'Validate required inputs (non dry-run)'), '')

    def test_sign_the_published_image(self):
        self.assertEqual(
            lint_step('action.yml', 'Sign the published Docker image (skip on dry-run)'), '')

    def test_resolve_and_validate_published_image(self):
        self.assertEqual(
            lint_step('action.yml', 'Resolve and validate published image'), '')

    def test_shell_steps_are_exactly_those_tested_above(self):
        self.assertEqual([step['name'] for step in shell_steps('action.yml')],
                         ['Validate required inputs (non dry-run)',
                          'Sign the published Docker image (skip on dry-run)',
                          'Resolve and validate published image'])


class RepositoryTest(unittest.TestCase):
    def test_actions_are_exactly_those_tested_above(self):
        # For a new action, add a test class above and its path here.
        files = [*ROOT.rglob('action.yml'), *ROOT.rglob('action.yaml')]
        self.assertEqual(sorted(str(file.relative_to(ROOT)) for file in files),
                         ['action.yml', 'build/action.yml', 'deploy/action.yml'])

    def test_there_are_no_shell_scripts_yet(self):
        # For a new script, add a named test that lints it and its path here.
        self.assertEqual(sorted(str(file.relative_to(ROOT)) for file in ROOT.rglob('*.sh')), [])
