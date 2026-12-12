# Router release activation for Tailscale 1.106.4-r3

This plan targets the public core tag below. Check the repository's release
list before staging. Publication requires all 33 SDK targets and both ASUS
payloads to pass their checks. MikroTik has an independent non-Latest release.

## Release identity

| Item | Value |
| --- | --- |
| Qualified core tag | `v1.106.4-r3` |
| `PKG_VERSION` | `1.106.4` |
| `PKG_RELEASE` | `2` |
| OpenWrt/ASUS release tag (Latest) | `v1.106.4-r2` |
| MikroTik release tag (non-Latest) | `mikrotik-v1.106.4-r3` |
| MikroTik download tag | `mikrotik-v1.106.4-r3-files` |

The published package `v1.106.4-r1` uses core `v1.106.4-r2`. This revision
increments `PKG_RELEASE` to 2 so existing package managers see an upgrade.
The core and MikroTik advance to r3. Leave all previous tags intact.

## Preconditions

```sh
CORE_TAG=v1.106.4-r3
ROUTER_TAG=v1.106.4-r2
MIKROTIK_TAG=mikrotik-v1.106.4-r3

# The qualified core tag must be public, annotated or lightweight, and stable.
git ls-remote --tags https://github.com/LiuTangLei/tailscale.git \
  "refs/tags/$CORE_TAG" "refs/tags/$CORE_TAG^{}"

# No router release or tag may already own either tag.
git ls-remote --tags origin "refs/tags/$ROUTER_TAG" \
  "refs/tags/$MIKROTIK_TAG" "refs/tags/$MIKROTIK_TAG-files"
```

The second command must print nothing. If any tag exists, stop: immutable
assets are never replaced.

## 1. Resolve the public core into the package pins

This reads the tag's peeled commit, downloads the exact codeload archive,
hashes it, reads `go.mod` from that archive, and rewrites the package Makefile,
the MikroTik source pin and `version`. It does not publish or push.

```sh
python3 .github/scripts/resolve_core_source.py --tag "$CORE_TAG" --write
python3 .github/scripts/resolve_core_source.py --tag "$CORE_TAG"   # verify
```

Expected changes:

- `package/tailscale/Makefile`: `PKG_COMMIT`, `PKG_HASH`,
  `PKG_WIREGUARD_VERSION`, `PKG_QUIC_VERSION`, `PKG_UTLS_VERSION`.
- `mikrotik/build.py`: `VERSION="1.106.4-r3"`, `REV=<commit>`.
- `version`: `UPSTREAM_COMMIT` and `VERSION: v1.106.4-r3`.

The version check and build prepare step fail closed while any pin is
`PENDING`; the scheduled check reports `activation-pending` without building.

## 2. Build and pin the ASUS bootstrap for the same release

Use a clean checkout of the qualified tag with Go 1.27.4. To keep Git
history from changing the payload, the build disables automatic VCS stamping.
It checks HEAD and embeds the pinned commit explicitly. `release.py` builds
both architectures, computes both manifest content hashes, rewrites the manager
and installer pins once, and writes the asset set. It refuses to finish unless
both payloads match `CGO_ENABLED=0`, the target architecture, Go 1.27.4, the
transport versions and the embedded commit.

```sh
git clone --depth=1 --branch "$CORE_TAG" \
  https://github.com/LiuTangLei/tailscale.git /tmp/tailscale-core-r3
test -z "$(git -C /tmp/tailscale-core-r3 status --porcelain)"

python3 asus/release.py --source /tmp/tailscale-core-r3 \
  --release "$ROUTER_TAG" --output asus/out \
  --go /path/to/go1.27.4 --jobs 4 --refresh-pins

python3 .github/scripts/verify_asus_release.py asus/out "$ROUTER_TAG" \
  --makefile package/tailscale/Makefile
```

`asus/out` is ignored by git. The reviewed pins in `asus/tailscale-asus` and
`asus/install.sh` are committed; CI rebuilds the same payloads without
`--refresh-pins` and fails if they differ. Never copy an ASUS installer or
payload forward from an older Latest release.

## 3. Build the MikroTik wizard and update its documented command

Build and retain one set of six files with Go 1.27.4 and Docker Buildx.
The wizard includes the boot archive digest, which can change on a rebuild.
A workflow run with publishing disabled also produces a complete asset set.

```sh
gh workflow run build-mikrotik.yml --ref <activation-ref> -f publish=false

# Local equivalent:
cd mikrotik
python3 build.py
python3 release.py LiuTangLei/openwrt-tailscale-awg "$MIKROTIK_TAG"
cd ..
```

Copy the generated one-line command, including the new
`refs/tags/mikrotik-v1.106.4-r3-files/install.rsc` URL and SHA-512,
into `mikrotik/README.md`. Check it against the exact wizard being released.

```sh
python3 .github/scripts/verify_mikrotik_command.py \
  mikrotik/README.md "$MIKROTIK_TAG" mikrotik/out/install.rsc
```

The publish job runs the same check and refuses to create any tag or release
while the documented digest is stale or pending.

## 4. Offline validation before publishing

```sh
python3 -m unittest discover -s .github/scripts -p 'test_*.py'

for f in asus/install.sh asus/tailscale-asus mikrotik/*.sh; do sh -n "$f"; done

python3 - <<'PY'
import glob, yaml
for path in glob.glob('.github/workflows/*.yml'):
    yaml.safe_load(open(path))
print('workflow YAML ok')
PY

docker run --rm --network none --read-only --cap-drop ALL --tmpfs /tmp:rw,exec \
  -v "$PWD/mikrotik:/src:ro" alpine:3.24 /bin/sh /src/test.sh
```

ASUS container coverage needs the built payload and its fixture:

```sh
docker build -t tailscale-asus-test -f asus/tests/Dockerfile .
docker run --rm --network none --cap-add NET_ADMIN --device /dev/net/tun \
  --tmpfs /jffs:rw,exec,size=40m --tmpfs /tmp:rw,exec,size=512m \
  -e TS_ASUS_TEST_CONTAINER=1 -v "$PWD:/repo:ro" \
  tailscale-asus-test python3 asus/tests/test_manager.py
```

The OpenWrt SDK matrix runs in `build-tailscale.yml`; it is not a local
prerequisite.

## 5. Commit the activation

```sh
git add package/tailscale/Makefile version mikrotik/build.py \
  asus/tailscale-asus asus/install.sh asus/README.md mikrotik/README.md \
  mikrotik/MANUAL.md mikrotik/PROVENANCE.md RELEASE.md UPSTREAM.md \
  .github/workflows/build-{asus,mikrotik,tailscale}.yml .github/scripts/test_release_metadata.py
git commit -m "Release router packages for Tailscale 1.106.4-r3"
```

Do not commit `asus/out`, `mikrotik/out`, credentials or any router state.

## 6. Publish OpenWrt, feed and ASUS as one Latest release

Dispatch after the activation commit is on the target branch. The workflow
refuses an existing tag/release, builds every SDK target, builds ASUS from the
same core commit, creates one draft release containing packages and ASUS
assets, verifies every uploaded digest, publishes it as Latest, then deploys
the package feed. It never carries an old ASUS installer forward.

```sh
gh workflow run build-tailscale.yml --ref <activation-ref> \
  -f publish=true -f prerelease=false
gh run list --workflow build-tailscale.yml --limit 1
```

For a failed SDK job, fix the cause and rerun it. A complete SDK matrix
can be reused for the same source as described under recovery below.
After a normal publish, verify Latest and the feed before fast-forwarding
main to the release commit. Never replace an existing version.

## 7. Publish MikroTik as a separate non-Latest release

```sh
gh workflow run build-mikrotik.yml --ref <activation-ref> -f publish=true
gh run list --workflow build-mikrotik.yml --limit 1
```

The job rebuilds and tests the payload, verifies the documented command, pushes
only `mikrotik-v1.106.4-r3` and `mikrotik-v1.106.4-r3-files`, creates a draft,
verifies all six asset digests, and publishes with `make_latest=false`.
For locally qualified assets, follow the `--stage-files` procedure in
[mikrotik/README.md](mikrotik/README.md#build-and-test) instead. Compare
each file with the staged tag and the uploaded draft before publishing the
draft with `make_latest=false`. Keep the previous r1 and r2 tags intact.

## 8. Verify the publication boundary

```sh
gh api repos/LiuTangLei/openwrt-tailscale-awg/releases/latest --jq '.tag_name'
gh release view v1.106.4-r2 --json isDraft,isPrerelease,assets
gh release view mikrotik-v1.106.4-r3 --json isDraft,isPrerelease,assets
```

Latest must remain `v1.106.4-r2` after both releases. Expect 63 IPK/APK
packages and 11 ASUS assets, including both manifests and payloads.
Check that the feed branch lists `v1.106.4-r2` as its current release.

## Recovery after an ASUS reproducibility mismatch

Do not refresh pins silently or rerun successful SDK builds. Build and
qualify the pinned ASUS payloads separately, stage the exact checksummed
ASUS assets in a draft targeting the recovery commit, and dispatch:

```sh
gh workflow run build-tailscale.yml --ref <qualified-ref> \
  -f publish=true -f prerelease=false \
  -f recover_run_id=<completed-sdk-run-id> -f recover_draft_id=<draft-id>
```

The recovery job rejects incomplete/failed SDK matrices, changed package or
ASUS source, invalid module identity, missing repository indexes, mismatched
ASUS pins, and incorrect uploaded digests. It publishes the complete
release, deploys the same SDK artifacts to the feed, and fast-forwards main.
It does not replace existing public assets. Physical-router and memory-budget
qualification are separate from build and container regression tests.

If the release was already published but the feed or main step failed, rerun
the command with the same IDs. The public release must still be Latest, its tag must resolve to the recovery commit, and every asset
must already match its expected size and SHA-256. Missing or different assets
stop recovery. The job checks Latest again before each push. Repeating the command after feed and main are current creates no
extra commits.
