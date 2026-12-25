"""Run every test in this repository: python3 tests/test.py

Needs PyYAML, shellcheck and Docker. The deployment tests start a privileged container as their
server.
"""
from pathlib import Path
import sys
import unittest

import build.action
import build.test_inputs
import build.test_output
import build.test_publish
import deploy.action
import deploy.test_deployment
import deploy.test_inputs
import repo.test_pinned_actions
import repo.test_shell_lint


# Add each new test module here. An unlisted or empty module fails the run.
MODULES = [
    # build/action.yml
    build.test_inputs,         # input definitions and validation
    build.test_publish,        # login, tags and publishing
    build.test_output,         # the image output
    # deploy/action.yml
    deploy.test_inputs,        # input definitions and validation
    deploy.test_deployment,    # deployment to a real server over SSH
    # The whole repository
    repo.test_pinned_actions,  # third-party actions are pinned to a commit SHA
    repo.test_shell_lint,      # shellcheck on the shell in action files and scripts
]

# Modules that only support the tests in their folder. A test in one of them fails the run.
HELPERS = [
    build.action,
    deploy.action,
]


class EntryPointTest(unittest.TestCase):
    def test_every_python_file_in_tests_is_listed_above(self):
        listed = sorted(Path(module.__file__).resolve() for module in MODULES + HELPERS)
        present = sorted(path for path in Path(__file__).resolve().parent.rglob('*.py')
                         if path != Path(__file__).resolve()
                         and (path.name != '__init__.py' or path.read_text()))
        self.assertEqual(present, listed, 'Add the missing module to tests/test.py')

    def test_every_listed_module_contains_tests(self):
        empty = [module.__name__ for module in MODULES
                 if unittest.defaultTestLoader.loadTestsFromModule(module).countTestCases() == 0]
        self.assertEqual(empty, [])

    def test_helpers_contain_no_tests(self):
        with_tests = [module.__name__ for module in HELPERS
                      if unittest.defaultTestLoader.loadTestsFromModule(module).countTestCases()]
        self.assertEqual(with_tests, [])


if __name__ == '__main__':
    loader = unittest.defaultTestLoader
    suite = unittest.TestSuite([loader.loadTestsFromTestCase(EntryPointTest)])
    for module in MODULES:
        suite.addTests(loader.loadTestsFromModule(module))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(not result.wasSuccessful())
