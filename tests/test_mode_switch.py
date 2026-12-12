"""Exercise only extracted installer functions under a disposable filesystem."""

import hashlib
import itertools
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODES = ("persistent", "temp", "binary")
FUNCTIONS = (
    "installed_packages", "switch_registration", "switch_stop_service", "ensure_dependencies",
    "switch_install", "switch_finish",
    "switch_remove_package", "download_verified", "binary_fetch_support_files",
    "check_tailscale_install_status", "validate_install_path",
    "persistent_install", "temp_install", "binary_install",
)

# No top-level installer, real CLI, network, package, or service invocation.
MOCKS = r'''
maybe_guard_install() { return 2; }
sleep() { :; }
df() {
    echo header
    case "$FAIL $*" in
        space*) echo 'mock 1 1 0 100% /' ;;
        tight*custom) echo 'target 2049 2 2047 1% /' ;;
        *) echo 'mock 65536 0 65536 0% /' ;;
    esac
}
tailscale() { echo "cli $*" >> trace; echo '1.2.3'; }
tailscale_stoper() { echo logout >> trace; exit 91; }
pidof() { test -f running; }
cp() {
    case "$FAIL $*" in
        backup*switch.*/old/*) return 1 ;;
    esac
    command cp "$@"
}
wget() {
    echo "wget $*" >> trace
    [ "$FAIL" != offline ] || return 1
    case "$*" in
        *.sha256) echo "$DIGEST" > "$2" ;;
        */tailscale.init)
            if [ "$FAIL" = init ]; then echo 'if broken' > "$2"; else cp new-init "$2"; fi ;;
        */tailscale.conf) echo "config settings 'settings'" > "$2" ;;
        *) echo new > "$2" ;;
    esac
}
opkg() { package_mock "$@"; }
apk() { package_mock "$@"; }
package_mock() {
    echo "pm $*" >> trace
    case "$*" in
        info|list-installed)
            [ ! -f readback-error ] || return 1
            for name in libc kmod-tun ca-bundle tailscale; do
                if [ "$name" = tailscale ]; then [ -f registered ] || continue; fi
                if [ "$name" = kmod-tun ]; then [ "$FAIL" != deps ] || continue; fi
                [ "$PACKAGE_MANAGER" = apk ] && echo "$name" || echo "$name - 1.0"
            done
            return 0 ;;
        *--simulate*|*--noaction*) [ "$FAIL" != dryrun ] ;;
        update) return 1 ;;
        remove*|del*)
            [ "$FAIL" != remove-blocked ] && [ "$FAIL" != cleanup-blocked ] || return 1
            rm -f registered usr/sbin/tailscale usr/sbin/tailscaled etc/init.d/tailscale \
                etc/config/tailscale etc/tailscale/tailscaled.state
            [ "$FAIL" != package ] || [ "$SOURCE" != persistent ] ;;
        install*|add*)
            touch registered
            echo default > etc/config/tailscale
            echo new > usr/sbin/tailscaled
            chmod +x usr/sbin/tailscaled
            ln -s tailscaled usr/sbin/tailscale
            cp new-init etc/init.d/tailscale
            [ "$FAIL" != package ] ;;
        *) exit 92 ;;
    esac
}
TAILSCALE_MODE_MARKER=/usr/sbin/.tailscale_install_mode
PACKAGES_TO_CHECK="libc kmod-tun ca-bundle"
AVAILABLE_URL_HEAD=mock
TAILSCALE_URL=mock
DEVICE_TARGET=test
TAILSCALE_FILE_SIZE=1
TAILSCALE_FILE=tailscale-1.2.3-r1
CUSTOM_INSTALL_PATH="$SANDBOX/$BINARY_TARGET"
TMP_TAILSCALE='#!/bin/sh'
TMP_TAILSCALED='#!/bin/sh
# /tmp/tailscaled'
check_tailscale_install_status
[ "$TAILSCALE_INSTALL_STATUS" = "$SOURCE" ] || exit 93
"${DEST}_install" "$CONFIRM" true || exit 1
[ "$TAILSCALE_INSTALL_STATUS" = "$DEST" ] || exit 94
'''

INIT = '''#!/bin/sh
# /usr/sbin/tailscaled
echo "VERSION $1" >> trace
case "$1" in
    enabled) test -f enabled ;;
    enable) touch enabled ;;
    disable) rm -f enabled ;;
    stop)
        [ "$FAIL" = timeout ] && exit 0
        if [ VERSION = new ] && [ "$FAIL" = stuck ]; then exit 1; fi
        rm -f running
        [ "$FAIL" != stop ] ;;
    start)
        if [ VERSION = new ]; then
            case "$FAIL" in
                start|registration-read|cleanup-blocked) exit 1 ;;
                stuck) echo VERSION > running; exit 1 ;;
            esac
        elif [ "$FAIL" = registration-read ]; then
            touch readback-error
        fi
        echo VERSION > running ;;
esac
'''


def extract(script):
    text = (ROOT / script).read_text()
    parts = []
    for name in FUNCTIONS:
        end = r"\)" if name == "switch_install" else r"\}"
        parts.append(re.search(rf"(?ms)^{name}\(\) [{{(]\n.*?^{end}$", text).group())
    return "\n".join(parts) + "\n" + MOCKS


def snapshot(root, backup=None):
    result = {}
    for folder in ("etc", "usr", "tmp", "custom"):
        for p in (root / folder).rglob("*"):
            if backup in p.parents:
                continue
            if p.is_symlink():
                result[p.relative_to(root)] = os.readlink(p)
            elif p.is_file():
                result[p.relative_to(root)] = (p.read_bytes(), p.stat().st_mode)
    return result


class ModeSwitch(unittest.TestCase):
    def run_case(self, code, manager, src, dest, fail, binary_target="custom"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            tmp = str(root)
            # Redirect every installer path, including paths embedded in heredocs,
            # init scripts, sed expressions, and fragments of snapshot paths.
            def isolate(text):
                return re.sub(r"/(?:etc|usr|tmp)\b", lambda m: tmp + m.group(), text)

            def put(name, data):
                path = root / name
                path.write_text(data)
                path.chmod(0o755)

            for folder in ("etc/init.d", "etc/config", "etc/tailscale", "usr/bin", "usr/sbin", "tmp", "custom"):
                (root / folder).mkdir(parents=True)
            put("etc/config/tailscale", "my custom settings")
            put("etc/tailscale/tailscaled.state", "old identity")
            put("etc/init.d/tailscale", isolate(INIT.replace("VERSION", "old")))
            put("new-init", isolate(INIT.replace("VERSION", "new")))
            put("installer", "#!/bin/sh\n")
            put("running", "old\n")
            put("enabled", "")
            sbin = root / "usr/sbin"
            if binary_target.startswith("alias-"):
                (root / binary_target).symlink_to(sbin if binary_target == "alias-sbin" else root / "tmp")
            if fail == "tight":
                put("custom/tailscaled", "x" * 2048)
            if src == "temp":
                put("tmp/tailscaled", "old daemon")
                (root / "tmp/tailscale").symlink_to("tailscaled")
                put("usr/sbin/tailscaled", isolate("#!/bin/sh\n# /tmp/tailscaled"))
                put("usr/sbin/tailscale", "#!/bin/sh")
            elif src == "binary":
                old = root / "custom/old *"
                old.mkdir()
                put("custom/old */tailscaled", "old daemon")
                (old / "tailscale").symlink_to("tailscaled")
                for name in ("tailscale", "tailscaled"):
                    (sbin / name).symlink_to(old / name)
                put("usr/sbin/.tailscale_install_mode", f"binary:{old}")
                (root / "custom/old other").mkdir()
                put("custom/old other/tailscaled", "unrelated")
            else:
                put("registered", "")
                put("usr/sbin/tailscaled", "old daemon")
                (sbin / "tailscale").symlink_to("tailscaled")

            before = snapshot(root)
            was_registered = (root / "registered").exists()
            digest = hashlib.sha256(b"new\n").hexdigest()
            env = dict(PATH="/bin:/usr/bin:/sbin:/usr/sbin", SANDBOX=tmp, PACKAGE_MANAGER=manager,
                       SOURCE=src, DEST=dest, FAIL=fail, BINARY_TARGET=binary_target,
                       DIGEST="0" * 64 if fail == "checksum" else digest,
                       TS_FROM_MODE="true" if manager == "apk" else "false",
                       CONFIRM="" if manager == "apk" else "true")
            p = subprocess.run(["sh", "-c", isolate(code), f"{tmp}/installer"], cwd=tmp,
                               env=env, capture_output=True, text=True, timeout=10)
            trace = (root / "trace").read_text()
            detail = p.stdout + p.stderr + trace
            self.assertEqual(p.returncode, 1 if fail else 0, detail)
            self.assertNotRegex(trace, r"logout|cli down", detail)
            self.assertTrue((root / "enabled").exists(), detail)
            self.assertEqual((root / "etc/config/tailscale").read_text(), "my custom settings")
            self.assertEqual((root / "etc/tailscale/tailscaled.state").read_text(), "old identity")
            self.assertEqual((root / "running").read_text().strip(), "old" if fail and fail != "stuck" else "new", detail)
            registered = (root / "registered").exists()
            backups = list(root.rglob("*tailscale-switch.*"))
            backup = None
            registration_lost = src == "persistent" and fail in ("package", "start")
            if registration_lost or fail in ("registration-read", "cleanup-blocked", "stuck"):
                self.assertEqual(len(backups), 1, detail)
                backup = backups[0]
                self.assertIn(str(backup), p.stdout)
                self.assertRegex(p.stdout, "回滚未完成|Incomplete rollback")
                state = backup / "old" / str(root).lstrip("/") / "etc/tailscale/tailscaled.state"
                self.assertEqual(state.read_text(), "old identity")
                if fail == "stuck":
                    self.assertRegex(p.stdout, "新服务进程未退出|new daemon is still running")
                else:
                    self.assertRegex(p.stdout, "包登记|package registration")
            else:
                self.assertFalse(backups, detail)
                self.assertNotRegex(p.stdout, "回滚未完成|Incomplete rollback")
            if src == "binary":
                self.assertEqual((root / "custom/old other/tailscaled").read_text(), "unrelated")
            if fail:
                self.assertEqual(snapshot(root, backup), before, detail)
                if registration_lost or fail == "cleanup-blocked":
                    self.assertNotEqual(registered, was_registered, detail)
                else:
                    self.assertEqual(registered, was_registered, detail)
            if fail in ("offline", "checksum", "init", "space", "deps", "dryrun", "backup", "tight"):
                self.assertNotIn("old stop", trace, detail)
                if fail == "tight":
                    self.assertRegex(p.stdout, "切换模式时不能使用紧凑替换|Tight replacement is unavailable")
                    self.assertNotRegex(p.stdout, "将使用紧凑替换|Using the tight replacement")
                    self.assertNotIn("wget", trace)
                if fail in ("offline", "checksum"):
                    self.assertEqual(trace.count("wget "), 3 if fail == "offline" else 6, detail)
            else:
                self.assertIn("old stop", trace, detail)
                self.assertNotIn("wget", trace.split("old stop", 1)[1], detail)
                if fail in ("timeout", "stuck"):
                    self.assertNotIn("old start", trace, detail)
                    if fail == "stuck":
                        self.assertIn("new stop", trace, detail)
                elif fail:
                    self.assertEqual(trace.count("old start"), 1, detail)
                else:
                    self.assertEqual(registered, dest == "persistent")
                    if dest == "binary":
                        canonical = (root / binary_target).resolve()
                        self.assertEqual((sbin / ".tailscale_install_mode").read_text().strip(), f"binary:{canonical}")
                    if src == "binary":
                        self.assertFalse((root / "custom/old */tailscaled").exists())

    def test_rollback_and_targets(self):
        for script, manager in itertools.product(("install.sh", "install_en.sh"), ("opkg", "apk")):
            code = extract(script)
            for src, dest, fail in (("persistent", "temp", "remove-blocked"),
                                    ("temp", "persistent", "cleanup-blocked"),
                                    ("temp", "binary", "registration-read"),
                                    ("temp", "binary", "stuck"),
                                    ("persistent", "binary", "tight")):
                with self.subTest(script=script, manager=manager, fail=fail):
                    self.run_case(code, manager, src, dest, fail)
            for target in ("usr/sbin/.", "alias-sbin", "alias-tmp"):
                with self.subTest(script=script, manager=manager, target=target):
                    self.run_case(code, manager, "temp", "binary", "", target)

    def test_stop_errors(self):
        for script in ("install.sh", "install_en.sh"):
            for fail in ("stop", "timeout"):
                with self.subTest(script=script, fail=fail):
                    self.run_case(extract(script), "opkg", "binary", "temp", fail)

    def test_switches(self):
        for script in ("install.sh", "install_en.sh"):
            code = extract(script)
            for manager, (src, dest) in itertools.product(("opkg", "apk"), itertools.permutations(MODES, 2)):
                cases = ["", "offline", "checksum", "space", "deps", "start", "backup"]
                if dest != "persistent":
                    cases.append("init")
                if "persistent" in (src, dest):
                    cases.extend(("package", "dryrun"))
                for fail in cases:
                    with self.subTest(script=script, manager=manager, src=src, dest=dest, fail=fail):
                        self.run_case(code, manager, src, dest, fail)


if __name__ == "__main__":
    unittest.main()
