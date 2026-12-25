# A throwaway server with a real sshd, its own Docker daemon and Compose.
FROM docker:29.10.2-dind@sha256:2e5afaf0dca61bfd7da2939d4d446772b9fdcd2f9da0d18a4613d4a454dfb30c
RUN apk add --no-cache bash openssh \
    && adduser -D -s /bin/bash deployer && addgroup deployer docker && echo 'deployer:*' | chpasswd -e \
    && ssh-keygen -A && ssh-keygen -q -t ed25519 -N '' -f /root/key \
    && install -D -o deployer -m 600 /root/key.pub /home/deployer/.ssh/authorized_keys
ENTRYPOINT ["sh", "-c", "/usr/sbin/sshd && exec dockerd-entrypoint.sh dockerd --host unix:///var/run/docker.sock"]
