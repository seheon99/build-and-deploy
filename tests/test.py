"""Run every test in this repository: python3 tests/test.py

Needs PyYAML, shellcheck, and the Docker CLI with Compose. The v1 deployment tests run on Linux
only and are shown as skipped elsewhere.
"""
from pathlib import Path
import sys
import unittest

import test_build_action
import test_deploy_v1
import test_pinned_actions
import test_shell_lint


# Add each new test module here. An unlisted or empty module fails the run.
MODULES = [
    test_build_action,    # build/action.yml: inputs, publishing and output
    test_deploy_v1,       # deploy/action.yml and action.yml, until #18 replaces them
    test_pinned_actions,  # third-party actions are pinned to a commit SHA
    test_shell_lint,      # shellcheck on the shell in action files and scripts
]


class EntryPointTest(unittest.TestCase):
    def test_every_python_file_in_tests_is_listed_above(self):
        listed = sorted(Path(module.__file__).resolve() for module in MODULES)
        present = sorted(path for path in Path(__file__).resolve().parent.rglob('*.py')
                         if path != Path(__file__).resolve())
        self.assertEqual(present, listed, 'Add the missing module to MODULES in tests/test.py')

    def test_every_listed_module_contains_tests(self):
        empty = [module.__name__ for module in MODULES
                 if unittest.defaultTestLoader.loadTestsFromModule(module).countTestCases() == 0]
        self.assertEqual(empty, [])


if __name__ == '__main__':
    loader = unittest.defaultTestLoader
    suite = unittest.TestSuite([loader.loadTestsFromTestCase(EntryPointTest)])
    for module in MODULES:
        suite.addTests(loader.loadTestsFromModule(module))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(not result.wasSuccessful())
