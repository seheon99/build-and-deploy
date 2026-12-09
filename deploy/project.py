import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from contextlib import ExitStack


SERVICE = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_-]*')
IMAGE = re.compile(r'[a-z0-9][a-z0-9._:/-]*@sha256:[a-f0-9]{64}')
IMAGE_KEY = re.compile(r'[A-Z][A-Z0-9_]*_IMAGE(?:_DIGEST)?')


def image_updates(images):
    if not isinstance(images, dict):
        raise ValueError('images must be a JSON object mapping services to immutable image references')
    updates = {}
    for service, image in images.items():
        if not SERVICE.fullmatch(service) or not isinstance(image, str) or not IMAGE.fullmatch(image):
            raise ValueError('images must map valid service names to repository@sha256:digest')
        key = re.sub(r'[-_]+', '_', service.upper()) + '_IMAGE'
        if not IMAGE_KEY.fullmatch(key) or key in updates:
            raise ValueError('image service names must map to distinct, valid environment variable names')
        updates[key] = image
        updates[key + '_DIGEST'] = image.split('@')[1]
    return updates


def validate(options):
    for key in ('working_directory', 'env_file', 'compose_file'):
        path = options[key]
        if not path or any(character in path for character in '\r\n\0'):
            raise ValueError('project deploy requires valid working-directory, env-file and compose-file paths')
    jobs = options['jobs']
    if any(not SERVICE.fullmatch(job) for job in jobs) or len(jobs) != len(set(jobs)):
        raise ValueError('jobs must contain distinct Compose service names')
    return image_updates(options['images'])


def managed_images(path):
    values = {}
    if path.exists():
        for line in path.read_text().splitlines():
            key, _, value = line.partition('=')
            if not IMAGE_KEY.fullmatch(key) or not value:
                raise ValueError('invalid managed image environment file')
            values[key] = value
    return values


def compose_command(compose_file, env_file, images_file, project_directory, images):
    command = ['docker', 'compose', '--project-directory', str(project_directory),
               '-f', str(compose_file), '--env-file', str(env_file)]
    if images_file is not None:
        command.extend(['--env-file', str(images_file)])

    def run(*arguments, capture=False):
        # Compose gives the process environment precedence over env files.
        return subprocess.run(command + list(arguments), check=True, text=True,
                              stdout=subprocess.PIPE if capture else None,
                              env=dict(os.environ, **images)).stdout

    return run


def stage_file(stack, destination, content, retained_backups):
    # Stage Compose beside the live file so relative references use the same base.
    backup = None
    if destination.exists():
        with tempfile.NamedTemporaryFile(prefix='.compose-deploy-previous-',
                                         dir=destination.parent, delete=False) as previous:
            backup = Path(previous.name)
        stack.callback(lambda: backup.unlink(missing_ok=True) if backup not in retained_backups else None)
        shutil.copy2(destination, backup)
    with tempfile.NamedTemporaryFile(prefix='.compose-deploy-', suffix=destination.suffix,
                                     dir=destination.parent, delete=False) as staged:
        candidate = Path(staged.name)
        stack.callback(candidate.unlink, missing_ok=True)
        staged.write(content.encode('utf-8'))
    if backup is not None:
        shutil.copymode(backup, candidate)
    return candidate, backup


def apply(options, updates):
    compose_file = Path(options['compose_file']).absolute()
    env_file = Path(options['env_file']).absolute()
    images_file = env_file.with_name(env_file.name + '.deploy-images')
    if len({path.resolve() for path in (compose_file, env_file, images_file)}) != 3:
        raise ValueError('Compose and environment paths must be distinct')
    for path in (compose_file, images_file):
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError('project deployment targets must be regular files')
    if not env_file.is_file() or (options['compose'] is None and not compose_file.is_file()):
        raise ValueError('missing server environment file or Compose file')

    values = managed_images(images_file)
    values.update(updates)
    jobs = options['jobs']
    with ExitStack() as stack:
        retained_backups = set()
        replacements = []
        staged_compose = compose_file
        if options['compose'] is not None:
            staged_compose, backup = stage_file(stack, compose_file, options['compose'], retained_backups)
            replacements.append((staged_compose, compose_file, backup))
        staged_images = images_file if images_file.exists() else None
        if updates:
            content = ''.join(f'{key}={value}\n' for key, value in sorted(values.items()))
            staged_images, backup = stage_file(stack, images_file, content, retained_backups)
            replacements.append((staged_images, images_file, backup))

        staged = compose_command(staged_compose, env_file, staged_images, compose_file.parent, values)
        active = staged('config', '--services', capture=True).splitlines()
        services = json.loads(staged('--profile', '*', 'config', '--format', 'json',
                                     capture=True))['services']
        if not active:
            raise ValueError('the Compose project must have an active service')
        if any(job in active or job not in services for job in jobs):
            raise ValueError('jobs must be Compose services in inactive profiles')
        selected = active + jobs
        for service in selected:
            model = services[service]
            if not model.get('image') or 'build' in model:
                raise ValueError(f'Compose service {service} must declare an image without a build section')
        for job in jobs:
            if set(services[job].get('depends_on', {})).difference(active):
                raise ValueError(f'Compose job {job} may only depend on active services')
        for service, image in options['images'].items():
            if service not in selected or services[service].get('image') != image:
                raise ValueError(f'Compose service {service} must use its supplied immutable image')
        staged('--profile', '*', 'pull', '--policy', 'missing', *selected)

        live = compose_command(compose_file, env_file, images_file if staged_images else None,
                               compose_file.parent, values)
        installed = []
        try:
            for candidate, destination, backup in replacements:
                installed.append((destination, backup))
                os.replace(candidate, destination)
            for job in jobs:
                live('run', '--rm', '-T', '--interactive=false', '--pull', 'never', job)
            live('up', '--wait', '--wait-timeout', '120', '--pull', 'never', '--no-build',
                 '--remove-orphans')
        except BaseException:
            print('Deployment failed. Restoring previous files. Review container and job state.',
                  file=sys.stderr)
            for destination, backup in reversed(installed):
                try:
                    if backup is None:
                        destination.unlink(missing_ok=True)
                    else:
                        os.replace(backup, destination)
                except OSError:
                    if backup is not None:
                        retained_backups.add(backup)
                        print(f'Could not restore {destination}. Restore it from {backup}.',
                              file=sys.stderr)
                    else:
                        print(f'Could not remove newly installed file {destination}.', file=sys.stderr)
            raise


def interrupted(signum, frame):
    raise SystemExit(128 + signum)


def main():
    options = json.load(sys.stdin)
    updates = validate(options)
    os.chdir(options['working_directory'])
    for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, interrupted)
    with open('.compose-deploy.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        apply(options, updates)


if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode if error.returncode > 0 else 128 - error.returncode)
    except (OSError, ValueError) as error:
        sys.exit(str(error))
