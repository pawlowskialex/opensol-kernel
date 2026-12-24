# opensol kernel build/check environment.
#
# Native arm64 on Apple Silicon (OrbStack/Docker Desktop); also works under
# qemu-user on x86_64 hosts, just slower. Builds happen inside a named Docker
# volume because the kernel tree needs a case-sensitive filesystem, which the
# default macOS APFS volume is not.
FROM debian:trixie

ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
        bc bison build-essential ca-certificates ccache clang codespell cpio \
        device-tree-compiler dwarves flex git kmod libelf-dev libssl-dev lld llvm \
        lz4 perl python3 python3-dev python3-venv python3-ply python3-git rsync swig \
        u-boot-tools xz-utils yamllint zstd \
    && rm -rf /var/lib/apt/lists/*

# dt-schema for `make dt_binding_check` / `make dtbs_check`.
RUN python3 -m venv /opt/dtschema \
    && /opt/dtschema/bin/pip install --no-cache-dir dtschema yamllint
ENV PATH=/opt/dtschema/bin:/usr/lib/ccache:$PATH \
    CCACHE_DIR=/work/.ccache \
    ARCH=arm64

RUN git config --system user.name "opensol builder" \
    && git config --system user.email "builder@opensol.invalid" \
    && git config --system --add safe.directory '*'

WORKDIR /work
