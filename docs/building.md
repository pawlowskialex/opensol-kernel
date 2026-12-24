# Building opensol

Everything is built in a container. You need Docker (on macOS, OrbStack or
Docker Desktop), about 10 GB of disk space, and an arm64 or x86_64 computer.
arm64 is much faster: the container runs natively there and emulates nothing.

```sh
scripts/opensol image                    # the container image (once)
scripts/opensol workspace                # Linux v7.4-rc2 and U-Boot (once)
scripts/opensol series                   # patches/ -> branch opensol/v7.4
scripts/opensol kernel opensol-test1     # kernel, devicetree, modules
scripts/opensol release opensol-test1    # U-Boot, then out/opensol-dc1-opensol-test1.tar.gz
```

Install the result like a downloaded release: [install.md](install.md). The
kernel's name must start with `opensol` and should be new for every build,
because it names the module directory.

Sources and builds are in the Docker volume `opensol-work`, not in this
directory: a kernel tree needs a case-sensitive filesystem.
`scripts/opensol shell` opens a shell there, at `/work`:

| | |
|---|---|
| `/work/wt/series` | the kernel source, branch `opensol/v7.4` |
| `/work/wt/uboot` | the U-Boot source, branch `opensol/dc1` |
| `/work/build/<name>` | build trees |
| `/work/out/<name>` | `Image`, `dtbs/`, `modules.tar.zst`, `config` |

**Without the container:** clone
[`opensol/v7.4`](https://github.com/pawlowskialex/dc-1-linux-kernel/tree/opensol/v7.4)
and build it with `configs/dc1-display.config` and `LLVM=1`.

**Is this what the release contains?** Yes, except for timestamps. A rebuild
of the kernel opensol120 from these patches gave the same devicetree byte for
byte, and an `Image` that differs from the original in 87 of 27.8 million
bytes, all of them build times.

## Quick experiments

Commit on a branch of your own in `/work/wt/series` and build it with:

```sh
scripts/opensol kbuild BRANCH /opensol/configs/dc1-display.config -opensol-test2 opensol-test2
```

`scripts/opensol series` recreates `opensol/v7.4` and that directory, so don't
leave uncommitted work there.

If you have SSH access to the tablet, `scripts/dc1-test-kernel` and
`scripts/tools/boot-trials.sh` start a test kernel on the spare slot without
installing it: [dev-loop.md](dev-loop.md).

## Changing a patch

The files in `patches/NN-*/` are generated; don't edit them. Most series come
from a generator, `patches/make-*.py`, which reads new drivers and larger
changes from `patches/files/`. [patches/README.md](../patches/README.md) says
which generator makes which series.

```sh
scripts/opensol workspace --generators   # once: branches 01, 02, 03, 05 and a source tree
# edit patches/make-*.py or patches/files/, then, in scripts/opensol shell:
bash /opensol/scripts/in-container/m2-integration.sh     # -> opensol/m2-integration
bash /opensol/scripts/in-container/export-m2.sh          # -> /work/out/patches
bash /opensol/scripts/in-container/check-export-sync.sh  # patches/ == the branch?
```

Copy the series you changed from `/work/out/patches` to `patches/`, and update
`patches/series` if you added, removed or renamed a patch. Series 01, 02, 03
and 05 are taken from their patches as they are; their READMEs say how they
were made.

Before proposing a kernel change, run on the touched files:
- `scripts/checkpatch.pl --strict`;
- a build with `W=1`;
- `make dt_binding_check DT_SCHEMA_FILES=...` for bindings;
- `make CHECK_DTBS=y mediatek/mt8781-daylight-dc1.dtb`, which must stay silent.

## Tests that need no tablet

- `uboot/qemu-smoke.sh`: U-Boot in QEMU, up to the handover to a kernel.
- `scripts/tests/installer-test.sh`: the installer on simulated partitions,
  with dc-1-pmos's real slot tool and boot image.
