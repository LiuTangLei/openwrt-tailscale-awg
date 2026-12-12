#!/bin/sh
# Run in an isolated Alpine container with the source mounted at /src.
set -eu
cd /src
for f in init.sh ctl.sh webfig.sh enroll.sh; do sh -n "$f"; done
# Static RouterOS checks. install.rsc is never executed here; release.py
# substitutes payload values and @include blocks before deployment.
for text in \
    ':local finalizing ($stateDir . "finalizing")' \
    '[:len [/file/find where name=$finalizing]]=0' \
    'Type RESUME to retry sign-in and verification' \
    ':local cleanup do={'; do
    grep -Fq -- "$text" install.rsc
done
test "$(grep -Fc -- '/file/remove [find where name=$finalizing]' install.rsc)" -eq 1
# start-on-boot alone must never mean the installation is complete.
if grep -Fq 'if ([/container/get $existing start-on-boot]) do={' install.rsc; then
    exit 1
fi
# The recovery marker must cover removal of enroll, the boot switch and
# every optional policy including usb-watch (which requires boot enabled).
awk '
    /\/file\/add name=\$finalizing / { begin=NR }
    /\/file\/remove .*"enroll"/ { enroll=NR }
    /\/container\/set .*start-on-boot=yes/ && !boot { boot=NR }
    /\$persist \$drive \$net/ { persist=NR }
    /\/file\/remove .*name=\$finalizing/ { done=NR }
    END { exit !(begin > 0 && begin < enroll && enroll < boot && boot < persist && persist < done) }
' install.rsc
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export PATH="$tmp:$PATH"
export rules="$tmp/rules"
cat >"$tmp/ip" <<'EOF'
#!/bin/sh
echo 'default via 172.18.24.1 dev eth0'
EOF
cat >"$tmp/iptables-legacy" <<'EOF'
#!/bin/sh
if [ "$3" = -C ]; then test "${EXISTS:-no}" = yes; exit; fi
echo "$*" >>"$rules"
EOF
chmod +x "$tmp/ip" "$tmp/iptables-legacy"
sh webfig.sh
test ! -f "$rules"
export TS_WEBFIG_NODE=100.64.0.10
export TS_WEBFIG_ADMINS=100.64.0.11,100.64.0.12
for bad in "" 100.64.0.10 100.128.1.1 100.64.01.1 100.64.0.256 100.64.0.2, \
    100.64.0.11,100.64.0.11 100.64.0.1/32 100.64.0.11,0.0.0.0/0; do
    if TS_WEBFIG_ADMINS="$bad" sh webfig.sh 2>/dev/null; then exit 1; fi
done
test ! -f "$rules"
sh webfig.sh
test "$(wc -l <"$rules")" -eq 6
test "$(grep -c 'PREROUTING -i tailscale0 .* -d 100.64.0.10 --dport 8080 .*172.18.24.1:80' "$rules")" -eq 2
EXISTS=yes sh webfig.sh
test "$(wc -l <"$rules")" -eq 6
EXISTS=yes sh webfig.sh remove
test "$(grep -c ' -D ' "$rules")" -eq 6

# Keep this test offline. Substitute only the external daemon and CLI.
cd "$tmp"
cat >tailscale <<'EOF'
#!/bin/sh
case "$1" in
    status) exit 0 ;;
    ip) if test -f tailscaled.state; then echo 100.64.0.33; fi ;;
    up) echo 'https://login.tailscale.com/a/mock'; sleep 1; echo state >tailscaled.state ;;
    awg)
        echo '1. Sync from other (100.64.0.45)'
        echo '2. Sync from selected (100.64.0.44)'
        read -r selection
        read -r consent
        test "$selection/$consent" = 2/y || exit 1
        echo 'AWG configuration synced from selected'
        ;;
    set) echo "$*" >>settings ;;
    *) exit 1 ;;
esac
EOF
cat >daemon <<'EOF'
#!/bin/sh
echo start >>starts
exec sleep 90
EOF
chmod +x tailscale daemon
sed -e 's|^cd /var/lib/tailscale$|cd "$TEST_ROOT"|' -e 's|/ctl |sh "$TEST_ROOT/ctl" |g' /src/enroll.sh >enroll
# No DNS or TUN in this test container.
sed '/^    check)$/a\        exit "$CHECK_RESULT"' /src/ctl.sh >ctl
export TEST_ROOT="$tmp" TS_ADVERTISE=yes TS_EXIT=100.64.0.44 TS_LAN=192.168.88.0/24 CHECK_RESULT=0
sh enroll "$tmp/daemon" &
pid=$!
for i in $(seq 1 20); do
    if test -f progress && test "$(cat progress)" = ready; then break; fi
    sleep 1
done
kill "$pid" 2>/dev/null || :
wait "$pid" || :
test "$(cat progress)" = ready
test "$(cat node.ip)" = 100.64.0.33
test "$(wc -l <starts)" -eq 2
test ! -f login.url
grep -q -- '--exit-node=100.64.0.44 ' settings
grep -q -- '--advertise-routes=192.168.88.0/24' settings
# A retry must not repeat sync or advertise when exit validation fails.
: >settings
sed 's/sleep 4/sleep 0/g' enroll >retry
if CHECK_RESULT=1 sh retry "$tmp/daemon"; then exit 1; fi
grep -q '^error Exit check failed' progress
test "$(wc -l <starts)" -eq 3
if grep -q -- '--advertise-routes' settings; then exit 1; fi
echo "PASS: scoped WebFig, login, selected AWG peer, restart and exit failure"
