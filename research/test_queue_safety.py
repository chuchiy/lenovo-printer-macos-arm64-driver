"""Offline tests for rollback. Never call CUPS or request admin privileges."""
import sys
import unittest
from unittest.mock import patch, call

import test_queue as queue


class QueueSafety(unittest.TestCase):
    def setUp(self):
        for name in ('admin', 'check_files', 'output', 'PPD', 'DEST', 'subprocess'):
            mock = patch.object(queue, name)
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)
        self.DEST.iterdir.return_value = [queue.FILTER]
        self.PPD.exists.return_value = False
        self.PPD.read_text.return_value = f'Lenovo LJ2405D ARM Test stock 33 {queue.FILTER}"'
        self.installed = True
        self.default = queue.ORIGINAL
        self.active = None
        self.output.side_effect = self.cups
        self.subprocess.run.side_effect = self.run_command

    def cups(self, command, flag, name=None):
        if (command, flag) == ('lpoptions', '-d'):
            self.default = name
        elif flag == '-d':
            return '系统默认目的位置：' + self.default
        elif flag == '-v' and name:
            return 'device: usb://Lenovo/LJ2405D?test'
        elif flag == '-v':
            return queue.TEST if self.installed else queue.ORIGINAL
        elif flag == '-o':
            return 'pending' if name == self.active else ''
        else:
            self.fail('Unexpected CUPS command')

    def run_command(self, command, check):
        if command == ['lpadmin', '-x', queue.TEST]:
            self.installed = False
        else:
            self.assertEqual(command, ['cupstestppd', self.PPD])

    def action(self, name):
        with patch.object(sys, 'argv', ['test_queue.py', name]), patch('builtins.print'), \
                patch.object(queue.os, 'geteuid', return_value=501):
            queue.main()

    def test_remove_only_test(self):
        self.action('remove')
        self.assertFalse(self.installed)
        self.admin.assert_called_once()
        self.assertEqual(self.default, queue.ORIGINAL)

    def test_busy_or_wrong_queue(self):
        for self.active in (queue.ORIGINAL, queue.TEST):
            with self.assertRaises(SystemExit):
                self.action('remove')
        self.active = None
        self.PPD.read_text.return_value = 'Unrelated'
        with self.assertRaises(SystemExit):
            self.action('remove')
        self.subprocess.run.assert_not_called()
        self.admin.assert_not_called()

    def test_restore_only_test_default(self):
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
