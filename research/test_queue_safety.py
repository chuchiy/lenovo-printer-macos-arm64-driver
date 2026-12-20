"""Run the real Bash queue logic with synthetic devices and isolated files."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
QUEUE = 'LJ2405D_ARM_Test'
ORIGINAL = 'Lenovo_LJ2405D'
USB = 'usb://Lenovo/LJ2405D?serial=synthetic&interface=1'

# Source functions without dispatching. No privileged or CUPS commands run.
HARNESS = r"""
source ./build.sh
dest="$sandbox/$queue"
filter="$dest/rastertobrlaser"
ppd="$sandbox/queue.ppd"
repo="$sandbox"
record() { echo "$*" >> "$sandbox/calls"; }
lpinfo() { record lpinfo; printf '%s\n' "$mock_devices"; [[ $fault != discovery ]]; }
lpstat() {
    case "$1" in
        -l)
            if [[ -n $others ]]; then echo "$others"; fi
            if [[ -f $ppd ]]; then echo "$queue permanent ipp://localhost/test $usb"; fi ;;
        -v)
            if [[ $2 == "$original" && -n $others ]]; then
                echo "device: $usb"
            elif [[ $2 == "$queue" && -f $ppd ]]; then
                echo "设备：$mock_actual"
            else return 1; fi ;;
        -o) if [[ $busy == "$2" ]]; then echo pending; fi ;;
        -d) echo "系统默认目的位置：$default" ;;
        *) return 1 ;;
    esac
}
lpoptions() { record lpoptions "$@"; default=$2; }
lpadmin() {
    record lpadmin "$@"
    if [[ $1 == -x && $2 == "$queue" ]]; then
        rm "$ppd"
    else
        [[ $1 == -p && $2 == "$queue" && $6 == "$usb" && $7 == -P ]] || return 1
        [[ $9 == -o && ${10} == printer-is-shared=false && ${11} == -E ]] || return 1
        [[ $fault != create ]] || return 1
        cp "$8" "$ppd"
        if [[ $fault == default ]]; then default=$queue; fi
    fi
}
admin() {
    record admin
    case "$1" in
        /bin/mkdir*) mkdir "$dest"; cp "$binary" "$filter" ;;
        /bin/rm*) rm "$filter"; rmdir "$dest" ;;
        *) return 1 ;;
    esac
}
stat() { echo 0:0:755; }
cupstestppd() { [[ -s ${!#} ]]; }
if [[ ${real_build:-no} != yes ]]; then
    build_filters() {
        record build "$2"
        [[ $fault != build ]] || return 1
        mkdir -p "$1/stock"
        echo synthetic > "$1/stock/rastertobrlaser"
        printf '%s\n' '*ModelName: "Brother HL-L2300D series"' \
          '*cupsFilter: "application/vnd.cups-raster 33 /Library/Printers/brlaser/Filter/rastertobrlaser"' \
          > "$1/stock/brl2300d.ppd"
    }
    lipo() { [[ -s $3 ]]; }
    codesign() { [[ -s $3 ]]; }
fi
main "$@"
"""


class QueueSafety(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ppd = self.root / 'queue.ppd'
        self.dest = self.root / QUEUE
        self.calls = self.root / 'calls'
        self.calls.touch()
        self.env = dict(sandbox=str(self.root), usb=USB, mock_actual=USB, default='', busy='',
                        mock_devices='direct ' + USB, others='', fault='', PATH=os.environ['PATH'])

    def action(self, *args, fails=False, **env):
        result = subprocess.run(['/bin/bash', '-c', HARNESS, 'offline', *args], cwd=ROOT,
                                env=dict(self.env, **env), capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, not fails, result.stdout + result.stderr)
        self.assertNotIn(USB, result.stdout + result.stderr)
        return result

    def test_fresh_lifecycle(self):
        self.action('--install')
        self.assertIn('ARM Test stock', self.ppd.read_text())
        self.action('--check', mock_devices='', default=QUEUE)
        self.action('--remove', mock_devices='', default=QUEUE)
        self.assertFalse(self.dest.exists())
        self.assertFalse(self.ppd.exists())
        calls = self.calls.read_text()
        self.assertIn('build stock', calls)
        self.assertEqual(calls.count('lpinfo'), 1)
        self.assertNotIn('lpoptions', calls)

    def test_discover_only(self):
        self.action('--discover', mock_devices='direct usb://Lenovo/LJ2405D')
        self.assertEqual(self.calls.read_text(), 'lpinfo\n')

    def test_missing_wrong_or_ambiguous_usb(self):
        for mock_devices in ('', 'direct usb://Lenovo/LJ2405DN', 'network ' + USB,
                        'direct ' + USB + '\ndirect usb://Lenovo/LJ2405D?other'):
            self.action('--install', mock_devices=mock_devices, fails=True)
        self.action('--install', fault='discovery', fails=True)
        self.assertNotIn('admin', self.calls.read_text())

    def test_standalone_preserves_other_default(self):
        self.env.update(others='office permanent ipp://localhost/office ipp://office', default='office')
        self.action('--install')
        self.action('--remove')
        self.assertNotIn('lpoptions', self.calls.read_text())

    def test_detect_default_change_without_overwriting_it(self):
        self.action('--install', others='office permanent ipp://office ipp://office',
                    default='office', fault='default', fails=True)
        self.assertTrue(self.ppd.exists() and self.dest.exists())
        self.assertNotIn('lpoptions', self.calls.read_text())

    def test_verify_exact_discovered_address(self):
        self.action('--install', mock_actual=USB + 'other', fails=True)
        self.assertTrue(self.ppd.exists() and self.dest.exists())

    def test_conflicts(self):
        self.action('--install', others=f'{ORIGINAL} permanent ipp://localhost/x {USB}',
                    busy=ORIGINAL, fails=True)
        self.action('--install', others=f'{QUEUE.lower()} permanent ipp://x ipp://x', fails=True)
        self.dest.mkdir()
        self.action('--install', fails=True)
        self.assertNotIn('admin', self.calls.read_text())

    def test_remove_guards(self):
        self.action('--install')
        self.action('--remove', mock_actual='usb://Lenovo/LJ2405DN', fails=True)
        self.action('--remove', busy=QUEUE, fails=True)
        extra = self.dest / '.other'
        extra.touch()
        self.action('--remove', fails=True)
        extra.unlink()
        self.ppd.write_text('Unrelated')
        self.action('--remove', fails=True)
        self.ppd.unlink()
        self.action('--remove', fails=True)
        self.assertNotIn('lpadmin -x', self.calls.read_text())
        self.assertTrue(self.dest.exists())

    def test_build_failure_does_not_install(self):
        self.action('--install', fault='build', fails=True)
        self.assertNotIn('admin', self.calls.read_text())

    @unittest.skipUnless(os.environ.get('LJ2405D_TEST_BUILD') == '1', 'optional native build')
    def test_native_build_with_simulated_queue(self):
        self.action('--install', real_build='yes')
        self.assertIn('ARM Test stock', self.ppd.read_text())
        self.assertIn('*cupsBackSide: "Rotated"', self.ppd.read_text())
        self.action('--remove')

    def test_creation_failure_cleans_up_filter(self):
        self.action('--install', fault='create', fails=True)
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.calls.read_text().splitlines().count('admin'), 2)

    def test_existing_lenovo(self):
        self.env.update(others=f'{ORIGINAL} permanent ipp://localhost/x {USB}',
                        default=ORIGINAL, mock_devices='')
        self.action('--install', '--from-lenovo')
        self.action('--check', '--from-lenovo')
        self.action('--remove', '--from-lenovo', busy=ORIGINAL, fails=True)
        self.action('--remove', '--from-lenovo', mock_actual=USB + 'other', fails=True)
        self.action('--remove', '--from-lenovo')
        self.assertFalse(self.dest.exists())
        self.assertNotIn('lpinfo', self.calls.read_text())

    def test_restore_only_test_default(self):
        self.env.update(others=f'{ORIGINAL} permanent ipp://localhost/x {USB}')
        self.action('--install')
        self.action('--restore-default', default='other_' + QUEUE, fails=True)
        self.action('--restore-default', default=QUEUE)
        self.assertEqual(self.calls.read_text().count('lpoptions -d ' + ORIGINAL), 1)


if __name__ == '__main__':
    unittest.main()
