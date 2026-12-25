#!/usr/bin/env bash
set -euo pipefail
ssh-keygen -A
install -d -m 700 -o deployer -g deployer /home/deployer/.ssh
ssh-keygen -q -t ed25519 -N '' -f /root/client-key
install -m 600 -o deployer -g deployer /root/client-key.pub /home/deployer/.ssh/authorized_keys
/usr/sbin/sshd
exec dockerd-entrypoint.sh dockerd --host unix:///var/run/docker.sock
