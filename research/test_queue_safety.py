"""Offline queue lifecycle tests. Never call CUPS or request admin privileges."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, call

import test_queue as queue


USB = 'usb://Lenovo/LJ2405D?serial=synthetic&interface=1'


class QueueSafety(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for name, value in [('ROOT', root), ('DEST', root / queue.TEST),
                            ('FILTER', root / queue.TEST / 'rastertobrlaser'),
                            ('PPD', root / 'queue.ppd')]:
            mock = patch.object(queue, name, value)
            mock.start()
            self.addCleanup(mock.stop)
        for name in ('admin', 'check_files', 'output', 'stage', 'subprocess'):
            mock = patch.object(queue, name)
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)
        self.subprocess.CalledProcessError = subprocess.CalledProcessError
        self.devices = {queue.ORIGINAL: USB}
        self.discovery = 'direct ' + USB
        self.default = queue.ORIGINAL
        self.active = None
        self.output.side_effect = self.cups
        self.subprocess.run.side_effect = self.run_command
        self.admin.side_effect = self.files
        self.stage.return_value = root / 'binary'
        self.stage.return_value.write_bytes(b'synthetic')
        self.create = None

    def files(self, command):
        if command.startswith('/bin/mkdir '):
            queue.DEST.mkdir()
            queue.FILTER.write_bytes(b'synthetic')
        else:
            self.assertEqual(command, f'/bin/rm {queue.FILTER} && /bin/rmdir {queue.DEST}')
            queue.FILTER.unlink()
            queue.DEST.rmdir()

    def installed(self):
        queue.DEST.mkdir(exist_ok=True)
        queue.FILTER.write_bytes(b'synthetic')
        self.devices[queue.TEST] = USB
        queue.PPD.write_text('*ModelName: "Lenovo LJ2405D ARM Test stock"\n'
                             f'*cupsFilter: "application/vnd.cups-raster 33 {queue.FILTER}"\n')

    def cups(self, command, flag, name=None):
        if (command, flag) == ('lpinfo', '-v'):
            return self.discovery
        if (command, flag) == ('lpoptions', '-d'):
            self.default = name
            return ''
        self.assertEqual(command, 'lpstat')
        if flag == '-d':
            return '系统默认目的位置：' + self.default if self.default else '无默认目的位置'
        if flag == '-l' and name == '-e':
            return '\n'.join(f'{q} permanent ipp://localhost/printers/{q} {uri}'
                             for q, uri in self.devices.items())
        if flag == '-v':
            return 'device: ' + self.devices[name]
        if flag == '-o':
            self.assertIn(name, self.devices)
            return 'pending' if name == self.active else ''
        self.fail('Unexpected CUPS command')

    def run_command(self, command, check):
        self.assertTrue(check)
        if command == ['lpadmin', '-x', queue.TEST]:
            del self.devices[queue.TEST]
            queue.PPD.unlink()
        elif command[:2] == ['lpadmin', '-p']:
            self.create = command
            self.installed()
        else:
            self.assertEqual(command[0], 'cupstestppd')

    def action(self, *args):
        with patch.object(sys, 'argv', ['test_queue.py', *args]), patch('builtins.print'), \
                patch.object(queue.os, 'geteuid', return_value=501):
            queue.main()

    def test_fresh_lifecycle(self):
        self.devices.clear()
        self.default = None
        self.discovery = 'network ipp://example.invalid\ndirect ' + USB
        self.action('install', '--standalone')
        self.stage.assert_called_once_with('stock', self.create[8])
        self.assertEqual(self.create, ['lpadmin', '-p', queue.TEST, '-D', queue.TEST,
                                       '-v', USB, '-P', self.create[8],
                                       '-o', 'printer-is-shared=false', '-E'])
        self.assertIsNone(self.default)
        self.default = queue.TEST
        self.discovery = ''
        self.action('check', '--standalone')
        self.action('remove', '--standalone')
        self.assertFalse(self.devices)
        self.assertFalse(queue.DEST.exists())
        self.assertEqual(self.output.call_args_list.count(call('lpinfo', '-v')), 1)
        self.assertFalse(any(c.args[0] == 'lpoptions' for c in self.output.call_args_list))

    def test_discover_only(self):
        self.discovery = 'direct usb://Lenovo/LJ2405D'
        self.action('discover')
        self.output.assert_called_once_with('lpinfo', '-v')
        self.admin.assert_not_called()
        self.subprocess.run.assert_not_called()

    def test_missing_wrong_or_ambiguous_usb(self):
        for self.discovery in ('', 'direct usb://Lenovo/LJ2405DN', 'network ' + USB,
                               'direct ' + USB + '\ndirect usb://Lenovo/LJ2405D?other'):
            with self.assertRaises(SystemExit):
                self.action('install', '--standalone')
        self.admin.assert_not_called()
        self.subprocess.run.assert_not_called()

    def test_standalone_preserves_other_default(self):
        self.devices = {'office': 'ipp://example.invalid/print'}
        self.default = 'office'
        self.action('install', '--standalone')
        self.action('check', '--standalone')
        self.action('remove', '--standalone')
        self.assertEqual(self.default, 'office')
        self.assertEqual(list(self.devices), ['office'])

    def test_detect_default_change_without_overwriting_it(self):
        def change_default(command, check):
            self.run_command(command, check)
            if command[0] == 'lpadmin':
                self.default = queue.TEST

        self.subprocess.run.side_effect = change_default
        with self.assertRaisesRegex(SystemExit, 'Default changed'):
            self.action('install', '--standalone')
        self.assertIn(queue.TEST, self.devices)
        self.assertTrue(queue.FILTER.exists())
        self.assertFalse(any(c.args[0] == 'lpoptions' for c in self.output.call_args_list))

    def test_verify_exact_discovered_address(self):
        self.discovery = 'direct usb://Lenovo/LJ2405D?serial=another'
        with self.assertRaisesRegex(SystemExit, 'Queue USB devices differ'):
            self.action('install', '--standalone')
        self.assertIn(queue.TEST, self.devices)
        self.assertTrue(queue.FILTER.exists())

    def test_standalone_conflicts(self):
        self.active = queue.ORIGINAL
        with self.assertRaises(SystemExit):
            self.action('install', '--standalone')
        self.active = None
        self.devices[queue.TEST.lower()] = 'ipp://example.invalid/print'
        with self.assertRaises(SystemExit):
            self.action('install', '--standalone')
        self.devices.clear()
        queue.DEST.mkdir()
        with self.assertRaises(SystemExit):
            self.action('install', '--standalone')
        self.admin.assert_not_called()
        self.subprocess.run.assert_not_called()

    def test_standalone_refuses_unrelated_or_busy_queue(self):
        self.devices.clear()
        self.installed()
        self.devices[queue.TEST] = 'usb://Lenovo/LJ2405DN'
        with self.assertRaises(SystemExit):
            self.action('remove', '--standalone')
        self.devices[queue.TEST] = USB
        self.active = queue.TEST
        with self.assertRaises(SystemExit):
            self.action('remove', '--standalone')
        self.active = None
        queue.PPD.write_text('Unrelated')
        with self.assertRaises(SystemExit):
            self.action('remove', '--standalone')
        queue.PPD.unlink()
        self.devices.clear()
        with self.assertRaises(SystemExit):
            self.action('remove', '--standalone')
        self.subprocess.run.assert_not_called()
        self.admin.assert_not_called()

    def test_creation_failure_cleans_up_filter(self):
        def fail_create(command, check):
            if command[0] == 'lpadmin':
                raise OSError('simulated failure')

        self.subprocess.run.side_effect = fail_create
        with self.assertRaises(OSError):
            self.action('install', '--standalone')
        self.assertFalse(queue.DEST.exists())
        self.assertEqual(list(self.devices), [queue.ORIGINAL])

    def test_remove_only_test(self):
        self.discovery = ''
        self.action('install')
        self.action('check')
        self.action('remove')
        self.assertEqual(list(self.devices), [queue.ORIGINAL])
        self.assertEqual(self.admin.call_count, 2)
        self.assertEqual(self.default, queue.ORIGINAL)

    def test_busy_or_wrong_queue(self):
        self.installed()
        for self.active in (queue.ORIGINAL, queue.TEST):
            with self.assertRaises(SystemExit):
                self.action('remove')
        self.active = None
        self.devices[queue.TEST] = 'usb://Lenovo/LJ2405D?other'
        with self.assertRaises(SystemExit):
            self.action('remove')
        self.devices[queue.TEST] = USB
        queue.PPD.write_text('Unrelated')
        with self.assertRaises(SystemExit):
            self.action('remove')
        self.subprocess.run.assert_not_called()
        self.admin.assert_not_called()

    def test_restore_only_test_default(self):
        self.installed()
        self.default = 'other_' + queue.TEST
        with self.assertRaises(SystemExit):
            self.action('restore-default')
        self.default = queue.TEST
        self.action('restore-default')
        self.assertEqual(self.default, queue.ORIGINAL)
        self.assertEqual(self.output.call_args_list.count(call('lpoptions', '-d', queue.ORIGINAL)), 1)
        self.admin.assert_not_called()


if __name__ == '__main__':
    unittest.main()
