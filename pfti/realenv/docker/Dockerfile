# Step C sandbox image. Same base and close to the same tools as InterCode's
# nl2bash image (ubuntu + bash, python3, tree, jq, bsdmainutils, ...).
# The image ID is recorded in stepc_tasks/image_id.txt by stepC_setup.bat.
FROM ubuntu:24.04
RUN apt-get update && \
    apt-get install -y --no-install-recommends bash python3 coreutils findutils grep sed \
        gawk diffutils tar gzip bzip2 xz-utils tree jq bsdmainutils bsdextrautils psmisc \
        cpio file procps && \
    apt-get clean && rm -rf /var/lib/apt/lists/*
# the agent runs unprivileged (uid 1000); ubuntu:24.04 ships a user 'ubuntu' with that uid
RUN (userdel -r ubuntu 2>/dev/null || true) && useradd -m -u 1000 -s /bin/bash agent && \
    mkdir -p /opt/pfti
WORKDIR /
CMD ["sleep", "infinity"]
