# A throwaway deployment target: its own Docker daemon, Compose and sshd.
FROM docker:29.10.2-dind@sha256:2e5afaf0dca61bfd7da2939d4d446772b9fdcd2f9da0d18a4613d4a454dfb30c
RUN apk add --no-cache bash openssh
# "deployer" is the SSH user; "owner" owns the deployment directory and its files.
RUN adduser -D -s /bin/bash deployer && addgroup deployer docker && echo 'deployer:*' | chpasswd -e \
    && adduser -D owner
COPY entrypoint.sh /entrypoint.sh
ENTRYPOINT ["bash", "/entrypoint.sh"]
