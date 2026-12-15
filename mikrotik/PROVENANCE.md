# MikroTik source history

The RouterOS support was contributed by **william-aqn** in
[tailscale-awg-installer PR #23](https://github.com/LiuTangLei/tailscale-awg-installer/pull/23).
Its four `mikrotik/` commits were imported into this repository with their
original author names, author dates and commit messages. Only this directory
was imported; the unrelated installer project is not part of this repository.

| Original installer commit | Imported router commit | Change |
| --- | --- | --- |
| `ed2c89fc6b8772b1bebbb11a30a5632b22665201` | `6477f9b1e734fbca18beb34924e18acb72783896` | RouterOS ARMv7 installer by william-aqn |
| `17e7940fce0da9e1cc131a295bccc76bb3ce130c` | `66251d5d83e140d5a7123d8eaad65d4d622a023a` | Raw downloads compatible with RouterOS fetch by william-aqn |
| `a7912e088dc3f04133095be4132da801eeee3234` | `d3cc92095b728bcffb5d0fd733fd91ddd93592d2` | Recover from finalization errors without deleting node identity |
| `2747458a39b1c0435ce4cf0fc33185c6b0a877b1` | `aad51e701772b15855b7bb5f256b8b0e492f5ff2` | Pin the original 1.106.4 payload and document its validation scope |

The imported `mikrotik/` tree exactly matched the original tree
`25db0c63020cb17d7e62f75d331876f5963f706a` before migration changes.
New platform builds, download tags and releases are maintained in
[`LiuTangLei/openwrt-tailscale-awg`](https://github.com/LiuTangLei/openwrt-tailscale-awg).
The general installer repository provides the installation entry point.

## Release references

Each release has a source tag and a separate `-files` tag with the six immutable
download files. The latter is a parentless commit, so binary payloads do not
enter the source branch history. GitHub release assets and the `-files` tree
contain identical bytes. The generated wizard pins the payload digests; the
terminal bootstrap pins the wizard's SHA-512.

MikroTik releases use `make_latest=false` to preserve the existing OpenWrt and
ASUS `releases/latest` installation entry points. The v1.106.6-fix.1 release uses
the `mikrotik-v1.106.6-fix.1` source tag and the `mikrotik-v1.106.6-fix.1-files`
download tag. Previously published assets remain unchanged.
