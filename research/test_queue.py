"""Isolated macOS CUPS test queue. No printing. Explicit default restoration."""
import argparse
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = 'Lenovo_LJ2405D'
TEST = 'LJ2405D_ARM_Test'
DEST = Path('/Library/Printers') / TEST
FILTER = DEST / 'rastertobrlaser'
PPD = Path('/etc/cups/ppd') / (TEST + '.ppd')
UPSTREAM = '/Library/Printers/brlaser/Filter/rastertobrlaser'


def require(value, message):
    if not value:
        raise SystemExit(message)


def output(*cmd):
    return subprocess.check_output(cmd, text=True).strip()


def admin(command):
    # macOS handles authentication in its own dialog. No passwords in the script.
    subprocess.run(['/usr/bin/osascript', '-e', 'on run argv', '-e',
                    'do shell script (item 1 of argv) with administrator privileges',
                    '-e', 'end run', command], check=True)


def usb(queue):
    match = re.search(r'usb://Lenovo/LJ2405D(?:\?\S+)?$', output('lpstat', '-v', queue))
    require(match, 'Unexpected printer URI.')
    return match.group()


def idle(queue):
    require(not output('lpstat', '-o', queue), f'{queue} has unfinished jobs.')


def exists():
    # lpstat output is localized. Check both the CUPS list and the on-disk PPD.
    return TEST.lower() in output('lpstat', '-v').lower() or PPD.exists()


def verify_binary(path):
    subprocess.run(['lipo', '-verify_arch', 'arm64', path], check=True)
    subprocess.run(['codesign', '--verify', '--strict', path], check=True)


def stage(variant, ppd):
    src = ROOT / 'build' / variant
    binary = src / 'rastertobrlaser'
    verify_binary(binary)
    source = src / ('brl2300d.ppd' if variant == 'stock' else 'lj2405d.ppd')
    data = source.read_text()
    require(data.count(UPSTREAM) == 1 and data.count('*cupsFilter') == 1,
            'Unexpected PPD filter chain.')
    require(('/cupsInteger9 2405' in data) == (variant == 'trial'), 'Wrong PPD variant.')
    data = data.replace(UPSTREAM, str(FILTER))
    data = re.sub(r'^\*(?:1284DeviceID:|(?:PageSize|PageRegion|ImageableArea|PaperDimension) (?!A4/)|Resolution (?!600dpi/)).*\n',
                  '', data, flags=re.M)
    data = data.replace('Brother HL-L2300D series', f'Lenovo LJ2405D ARM Test {variant}')
    data = data.replace('"(HL-L2300D series)"', '"(LJ2405D)"').replace('"Brother"', '"Lenovo"')
    ppd.write_text(data)
    subprocess.run(['cupstestppd', '-I', 'filters', ppd], check=True)
    return binary


def check_files():
    require(not DEST.is_symlink() and not FILTER.is_symlink(), 'Unexpected symlink.')
    for path in [DEST, FILTER]:
        info = path.stat()
        require(info.st_uid == 0 and info.st_gid == 0 and info.st_mode & 0o777 == 0o755,
                f'Unexpected owner or permissions on {path}.')
    verify_binary(FILTER)


def check_queue():
    require(usb(TEST) == usb(ORIGINAL), 'Queue USB devices differ.')
    data = PPD.read_text()
    require('Lenovo LJ2405D ARM Test ' in data and f' 33 {FILTER}"' in data,
            'Refusing to manage an unrelated queue.')


def default_is(queue):
    return re.search(r'(?<![\w.-])' + re.escape(queue) + r'$', output('lpstat', '-d'))


def remove_files():
    check_files()
    require(set(DEST.iterdir()) == {FILTER}, 'Unexpected files in test directory.')
    admin(f'/bin/rm {FILTER} && /bin/rmdir {DEST}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('stage', 'install', 'check', 'restore-default', 'remove'))
    parser.add_argument('--variant', choices=('stock', 'trial'), default='stock')
    args = parser.parse_args()
    require(os.geteuid() != 0, 'Run as the desktop user without sudo.')
    if args.action == 'stage':
        stage(args.variant, ROOT / 'build' / f'{TEST}-{args.variant}.ppd')
        return
    if args.action in ('check', 'restore-default'):
        check_files()
        check_queue()
        if args.action == 'restore-default' and not default_is(ORIGINAL):
            require(default_is(TEST), 'Unrelated default. Leaving it alone.')
            output('lpoptions', '-d', ORIGINAL)
        require(default_is(ORIGINAL), 'Default changed. Check lpstat -d or run restore-default.')
        subprocess.run(['cupstestppd', PPD], check=True)
        print('Test filter and queue verified.')
        return

    idle(ORIGINAL)
    uri = usb(ORIGINAL)
    require(default_is(ORIGINAL), 'Keep the original queue as default. See restore-default.')
    if args.action == 'remove':
        check_files()
        if exists():
            check_queue()
            idle(TEST)
            subprocess.run(['lpadmin', '-x', TEST], check=True)
        require(not exists(), 'Queue still exists. Leaving filter in place.')
        remove_files()
        print('Removed test installation.')
        return

    require(not exists() and not os.path.lexists(DEST), 'Test name or directory already in use.')
    with tempfile.TemporaryDirectory() as tmp:
        ppd = Path(tmp) / 'lj2405d.ppd'
        binary = stage(args.variant, ppd)
        admin(f'/bin/mkdir -m 755 {DEST} && /usr/bin/install -o root -g wheel -m 755 '
              f'{shlex.quote(str(binary))} {FILTER}')
        try:
            check_files()
            require(binary.read_bytes() == FILTER.read_bytes(), 'Installed filter differs.')
            subprocess.run(['cupstestppd', ppd], check=True)
            require(not exists(), 'Test queue name now in use.')
            subprocess.run(['lpadmin', '-p', TEST, '-D', TEST, '-v', uri, '-P', ppd,
                            '-o', 'printer-is-shared=false', '-E'], check=True)
            check_queue()
            require(default_is(ORIGINAL), 'Default changed. See restore-default.')
            subprocess.run(['cupstestppd', PPD], check=True)
        except (OSError, subprocess.CalledProcessError, SystemExit):
            if not exists():
                remove_files()
            else:
                print('Inspect the test queue, then use the remove command to roll back.')
            raise
    print(f'Installed {TEST} ({args.variant}). No jobs sent.')


if __name__ == '__main__':
    os.environ['PATH'] = '/usr/bin:/bin:/usr/sbin:/sbin'
    main()
