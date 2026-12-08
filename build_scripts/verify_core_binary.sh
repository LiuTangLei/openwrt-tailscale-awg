#!/bin/bash
# Verify the built core without executing a foreign-architecture binary.
set -euo pipefail
binary="$1"
makefile="$2"
report="$3"
go_tool="$4"
upx_tool="$5"
core=$(sed -n 's/^PKG_COMMIT:=//p' "$makefile")
version=$(sed -n 's/^PKG_VERSION:=//p' "$makefile")
source_version=$(sed -n 's/^PKG_SOURCE_VERSION:=//p' "$makefile")
test -n "$core" && test -n "$version"
[[ "$core" =~ ^[0-9a-f]{40}$ && "$core" != 0000000000000000000000000000000000000000 ]] || {
    echo "Invalid pinned core commit" >&2; exit 1;
}
case "$source_version" in
    "v${version}"|"v${version}-r"*) ;;
    *) echo "Source/package base version mismatch" >&2; exit 1;;
esac
[[ "$source_version" =~ ^v[0-9]+\.[0-9]+\.[0-9]+(-r[1-9][0-9]*)?$ ]] || {
    echo "Invalid source tag" >&2; exit 1;
}
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
inspect_binary="$binary"
"$go_tool" version -m "$binary" > "$scratch/info" 2>&1 || true
if ! grep -qF 'github.com/LiuTangLei/quic-go' "$scratch/info"; then
    "$upx_tool" -t "$binary" >/dev/null
    "$upx_tool" -d -o "$scratch/unpacked" "$binary" >/dev/null
    inspect_binary="$scratch/unpacked"
    "$go_tool" version -m "$scratch/unpacked" > "$scratch/info"
fi
# -trimpath omits linker flags from Go metadata. Check the linked commit value
# in the executable itself; keep dependency versions in their Go metadata.
grep -aqF "$core" "$inspect_binary" || { echo "Embedded core commit mismatch" >&2; exit 1; }
grep -qF 'go1.27.4' "$scratch/info" || { echo "Unexpected Go toolchain" >&2; exit 1; }
for pair in 'wireguard-go WIREGUARD' 'quic-go QUIC' 'utls UTLS'; do
    read -r module field <<< "$pair"
    expected=$(sed -n "s/^PKG_${field}_VERSION:=//p" "$makefile")
    test -n "$expected"
    awk -v module="github.com/LiuTangLei/$module" -v expected="$expected" \
        '($1 == "dep" || $1 == "=>") && $2 == module && $3 == expected {found=1} END {exit !found}' \
        "$scratch/info" || { echo "Core module mismatch: $module $expected" >&2; exit 1; }
done
{ printf 'Verified source: %s (%s)\n' "$source_version" "$core"; cat "$scratch/info"; } > "$report"
echo "Verified pinned source and transport modules: $binary"
