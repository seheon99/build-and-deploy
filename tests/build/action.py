"""Read build/action.yml for the tests in this folder."""
from pathlib import Path

import yaml


ACTION = Path(__file__).resolve().parents[2] / 'build/action.yml'


def load():
    return yaml.safe_load(ACTION.read_text())


def step(name):
    return next(step for step in load()['runs']['steps'] if step.get('name') == name)


def step_using(action):
    return next(step for step in load()['runs']['steps']
                if step.get('uses', '').startswith(action + '@'))
