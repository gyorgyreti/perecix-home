# The workshop of the Raspberry Pi image: everything that opens, changes and boots an image, so nothing has to be
# installed on the developer's machine. Used by tools/boot_env.py.
FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl xz-utils parted fdisk dosfstools e2fsprogs mtools rsync device-tree-compiler \
      qemu-system-arm qemu-efi-aarch64 qemu-utils python3 python3-cryptography python3-pip python3-venv python3-websockets skopeo dmsetup \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /work
