"""Read deploy/action.yml for the tests in this folder."""
from pathlib import Path
import re

import yaml


ACTION = Path(__file__).resolve().parents[2] / 'deploy/action.yml'


def load():
    return yaml.safe_load(ACTION.read_text())


def step(name):
    return next(step for step in load()['runs']['steps'] if step['name'] == name)


def step_environment(step, inputs):
    """Fill in the inputs in a step's env, as the GitHub runner does."""
    return {name: re.sub(r'\$\{\{ inputs\.([a-z-]+) \}\}', lambda match: inputs[match[1]], value)
            for name, value in step['env'].items()}
