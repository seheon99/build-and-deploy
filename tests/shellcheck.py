"""Run shellcheck on the shell steps of every action and on every tracked shell script.

actionlint covers the shell in workflow files, but it does not read action files.
"""
from pathlib import Path
import subprocess
import sys

import yaml


ROOT = Path(__file__).resolve().parents[1]
SHELLCHECK = ('shellcheck', '--severity=info')


def tracked(*patterns):
    files = subprocess.run(['git', 'ls-files', '-z', '--', *patterns], cwd=ROOT,
                           capture_output=True, text=True, check=True).stdout
    return [name for name in files.split('\0') if name]


failed = False
for name in tracked('*.sh'):
    print(name, flush=True)
    failed |= subprocess.run([*SHELLCHECK, name], cwd=ROOT).returncode != 0
for name in tracked('action.yml', 'action.yaml', '*/action.yml', '*/action.yaml'):
    for index, step in enumerate(yaml.safe_load((ROOT / name).read_text())['runs'].get('steps', [])):
        if 'run' in step:
            print(f"{name}: {step.get('name', f'step {index + 1}')}", flush=True)
            failed |= subprocess.run([*SHELLCHECK, '--shell', step['shell'], '-'],
                                     input=step['run'], text=True).returncode != 0
sys.exit(failed)
