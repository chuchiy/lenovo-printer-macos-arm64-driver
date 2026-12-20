"""Compatibility entry point for old commands. New installs use ./build.sh --install."""
import argparse
import os
from pathlib import Path

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('stage', 'discover', 'install', 'check', 'restore-default', 'remove'))
    parser.add_argument('--variant', choices=('stock', 'trial'), default='stock')
    parser.add_argument('--standalone', action='store_true')
    args = parser.parse_args()
    command = [str(Path(__file__).resolve().parents[1] / 'build.sh'), '--' + args.action]
    if args.action in ('install', 'check', 'remove'):
        if not args.standalone:
            command.append('--from-lenovo')
    elif args.standalone:
        parser.error('--standalone applies only to install, check and remove.')
    if args.variant == 'trial' and args.action in ('stage', 'install'):
        command.append('--trial')
    os.execv(command[0], command)
