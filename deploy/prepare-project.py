import json
import os
from pathlib import Path
import shlex
import tempfile

from project import validate


def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('images contains a duplicate service')
    return result


def main():
    env = os.environ
    if any(env[key] for key in ('IMAGE', 'REGISTRY', 'DIGEST', 'SERVICE_NAME')):
        raise ValueError('project mode uses images instead of single-service inputs')
    if not all(env[key] for key in ('SSH_HOST', 'SSH_USER', 'SSH_KEY')):
        raise ValueError('ssh-host, ssh-user, and ssh-key are required')

    compose = None
    if env['COMPOSE_SOURCE']:
        workspace = Path(env['GITHUB_WORKSPACE']).resolve()
        relative = Path(env['COMPOSE_SOURCE'])
        source = (workspace / relative).resolve()
        if relative.is_absolute() or not source.is_relative_to(workspace) or not source.is_file():
            raise ValueError('compose-source must be a checked-out file within GITHUB_WORKSPACE')
        compose = source.read_bytes().decode('utf-8')

    options = dict(working_directory=env['WORKING_DIRECTORY'], compose_file=env['COMPOSE_FILE'],
                   env_file=env['ENV_FILE'], compose=compose, jobs=env['JOBS'].split(),
                   images=json.loads(env['IMAGES'], object_pairs_hook=unique_keys))
    validate(options)
    code = Path(__file__).with_name('project.py').read_text()
    # The JSON occupies one line in a quoted heredoc, so Compose content is only data.
    with tempfile.NamedTemporaryFile(mode='w', dir=env['RUNNER_TEMP'], delete=False) as script:
        script.write(f"python3 -c {shlex.quote(code)} <<'DEPLOY_OPTIONS'\n")
        script.write(json.dumps(options) + '\nDEPLOY_OPTIONS\n')
    with open(env['GITHUB_OUTPUT'], 'a') as output:
        output.write(f'script_path={script.name}\n')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as error:
        # JSON exceptions can contain metadata such as the location of a malformed token.
        raise SystemExit(str(error))
