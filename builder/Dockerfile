# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
#
# The Builder's think job runs Claude in this image (decision 0011). Built
# each run from pinned inputs; it holds no credentials.
FROM ubuntu:26.04@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl git \
 && rm -rf /var/lib/apt/lists/*
# Match the runner's uid so the mounted workspace stays writable.
RUN userdel -r ubuntu 2>/dev/null; useradd -m -u 1001 builder
USER builder
WORKDIR /home/builder
ARG CLAUDE_CODE_VERSION
RUN curl -fsSL https://claude.ai/install.sh | bash -s -- "$CLAUDE_CODE_VERSION"
COPY --chown=builder mise /home/builder/.local/bin/mise
# Named volumes take these directories' ownership on first mount.
RUN mkdir -p /home/builder/.local/share/mise /home/builder/.cache
# mise ignores a repository's mise.toml until it is trusted. `mise trust`
# writes to ~/.local/state/mise, which setup and the session don't share, so
# trust the workspace here, for both.
ENV PATH=/home/builder/.local/bin:/home/builder/.local/share/mise/shims:$PATH \
    MISE_TRUSTED_CONFIG_PATHS=/work \
    DISABLE_AUTOUPDATER=1 \
    CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 \
    GIT_AUTHOR_NAME=hive-builder GIT_AUTHOR_EMAIL=hive-builder@users.noreply.github.com \
    GIT_COMMITTER_NAME=hive-builder GIT_COMMITTER_EMAIL=hive-builder@users.noreply.github.com
