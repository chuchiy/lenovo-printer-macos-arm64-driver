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
USB = re.compile(r'usb://Lenovo/LJ2405D(?:\?\S+)?')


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


def discover():
    devices = []
    for line in output('lpinfo', '-v').splitlines():
        fields = line.split()
        if len(fields) == 2 and fields[0] == 'direct' and USB.fullmatch(fields[1]):
            devices.append(fields[1])
    require(devices, 'No direct USB LJ2405D found. Check power, USB and lpinfo -v.')
    require(len(devices) == 1, 'Multiple USB LJ2405D devices found. Connect only one.')
    return devices[0]


def usb(queue):
    line = output('lpstat', '-v', queue)
    match = re.search(r'(?:^|[\s:：])(' + USB.pattern + r')$', line)
    require(match, 'Unexpected printer URI.')
    return match.group(1)


def idle(queue):
    require(not output('lpstat', '-o', queue), f'{queue} has unfinished jobs.')


def destinations():
    # Unlike localized lpstat -v, -l -e lists name, type, printer URI and device URI.
    # An empty list is normal on a new Mac. Ignore user option instances.
    for line in output('lpstat', '-l', '-e').splitlines():
        fields = line.split()
        if fields and '/' not in fields[0]:
            yield fields[0], fields[-1]


def exists(queues=None):
    if queues is None:
        queues = destinations()
    return PPD.exists() or PPD.is_symlink() or any(
        name.lower() == TEST.lower() for name, _ in queues)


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


def check_queue(expected_uri):
    uri = usb(TEST)
    if expected_uri is not None:
        require(uri == expected_uri, 'Queue USB devices differ.')
    data = PPD.read_text()
    require('Lenovo LJ2405D ARM Test ' in data and data.count('*cupsFilter') == 1
            and f'*cupsFilter: "application/vnd.cups-raster 33 {FILTER}"' in data,
            'Refusing to manage an unrelated queue.')


def default_is(queue):
    return re.search(r'(?<![\w.-])' + re.escape(queue) + r'$', output('lpstat', '-d'))


def check_removable():
    check_files()
    require(set(DEST.iterdir()) == {FILTER}, 'Unexpected files in test directory.')


def remove_files():
    check_removable()
    admin(f'/bin/rm {FILTER} && /bin/rmdir {DEST}')


def install(variant, uri, queues):
    require(not exists(queues) and not os.path.lexists(DEST), 'Test name or directory already in use.')
    if uri is None:
        uri = discover()
    # macOS may make the first printer the default on a new system.
    previous = output('lpstat', '-d') if queues else None
    with tempfile.TemporaryDirectory() as tmp:
        ppd = Path(tmp) / 'lj2405d.ppd'
        binary = stage(variant, ppd)
        admin(f'/bin/mkdir -m 755 {DEST} && /usr/bin/install -o root -g wheel -m 755 '
              f'{shlex.quote(str(binary))} {FILTER}')
        try:
            check_files()
            require(binary.read_bytes() == FILTER.read_bytes(), 'Installed filter differs.')
            subprocess.run(['cupstestppd', ppd], check=True)
            require(not exists(), 'Test queue name now in use.')
            subprocess.run(['lpadmin', '-p', TEST, '-D', TEST, '-v', uri, '-P', ppd,
                            '-o', 'printer-is-shared=false', '-E'], check=True)
            check_queue(uri)
            subprocess.run(['cupstestppd', PPD], check=True)
            if previous is not None:
                require(output('lpstat', '-d') == previous,
                        'Default changed. Check lpstat -d and restore the previous default.')
        except (OSError, subprocess.CalledProcessError, SystemExit):
            if not exists():
                remove_files()
            else:
                print('Inspect the test queue, then use the remove command to roll back.')
            raise
    print(f'Installed {TEST} ({variant}). No jobs sent.')


def remove(expected_uri):
    check_removable()
    if exists():
        check_queue(expected_uri)
        idle(TEST)
        subprocess.run(['lpadmin', '-x', TEST], check=True)
    elif expected_uri is None:
        # Without a queue PPD, only clean up a filter matching a local build.
        builds = [ROOT / 'build' / v / FILTER.name for v in ('stock', 'trial')]
        require(any(p.is_file() and p.read_bytes() == FILTER.read_bytes() for p in builds),
                'No queue and no matching local build. Leaving filter in place.')
    require(not exists(), 'Queue still exists. Leaving filter in place.')
    remove_files()
    print('Removed test installation.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('stage', 'discover', 'install', 'check', 'restore-default', 'remove'))
    parser.add_argument('--variant', choices=('stock', 'trial'), default='stock')
    parser.add_argument('--standalone', action='store_true',
                        help='Install via USB discovery, check or remove without a Lenovo queue')
    args = parser.parse_args()
    if args.standalone and args.action not in ('install', 'check', 'remove'):
        parser.error('--standalone applies only to install, check and remove.')
    require(os.geteuid() != 0, 'Run as the desktop user without sudo.')
    if args.action == 'stage':
        stage(args.variant, ROOT / 'build' / f'{TEST}-{args.variant}.ppd')
        return
    if args.action == 'discover':
        discover()
        print('Found one direct USB LJ2405D. Nothing installed or printed.')
        return

    uri = None if args.standalone else usb(ORIGINAL)
    if args.action in ('check', 'restore-default'):
        check_files()
        check_queue(uri)
        if args.action == 'restore-default' and not default_is(ORIGINAL):
            require(default_is(TEST), 'Unrelated default. Leaving it alone.')
            output('lpoptions', '-d', ORIGINAL)
        if not args.standalone:
            require(default_is(ORIGINAL), 'Default changed. Check lpstat -d or run restore-default.')
        subprocess.run(['cupstestppd', PPD], check=True)
        print('Test filter and queue verified.')
        return

    queues = list(destinations())
    if args.standalone:
        for name, device in queues:
            if name.lower() != TEST.lower() and USB.fullmatch(device):
                idle(name)
    else:
        idle(ORIGINAL)
        require(default_is(ORIGINAL), 'Keep the original queue as default. See restore-default.')
    if args.action == 'remove':
        remove(uri)
    else:
        install(args.variant, uri, queues)


if __name__ == '__main__':
    os.environ['PATH'] = '/usr/bin:/bin:/usr/sbin:/sbin'
    try:
        main()
    except subprocess.CalledProcessError as error:
        # The lpadmin command line can contain the device serial number.
        raise SystemExit(f'{error.cmd[0]} failed (exit {error.returncode}).') from None
