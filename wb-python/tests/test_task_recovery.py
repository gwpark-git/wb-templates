"""Local task recovery without provider or installed Profile fixtures."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from wb_python.api_cli import main
from wb_python.api_workbench import ApiSession, ApiWorkbench
from wb_python.errors import WorkbenchError


class TaskRecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.log = self.root / 'events.jsonl'
        self.session = str(uuid4())
        self.wb = object.__new__(ApiWorkbench)
        # Replace only the already-tested Profile-to-Session lookup.
        lookup = patch.object(self.wb, '_recovery_directory', return_value=self.root)
        self.addCleanup(lookup.stop)
        lookup.start()
        self.writer = ApiSession(self.wb, 'fixture', None, 'local-test', self.session,
                                 self.root, record_text=False)
        # Profile activation is out of scope; use the actual local writer and reader.
        self.writer.state = 'ACTIVE'

    def checkpoint(self):
        state = dict(objective='Recover a local task.', progress='Saved the candidate.',
                     next_action='Verify the candidate.', status='active', workdirs=[])
        receipt = self.writer.save_task_checkpoint(state)
        key = receipt['checkpoint']
        path = self.root / 'task-checkpoints' / (key + '.json')
        return dict(state, session=self.session, checkpoint=key), path

    def recover(self):
        return self.wb.recover_task_checkpoint('fixture', self.session)

    def test_recovers_latest_commit_across_large_journal_and_partial_tail(self):
        self.checkpoint()
        expected, _ = self.checkpoint()
        for _ in range(2100):
            self.writer.record('model_completed', {'note': 'x' * 4096})
        with self.log.open('ab') as journal:
            journal.write(b'{"kind": "task_checkpoint_saved"')
        self.assertGreater(self.log.stat().st_size, 8 * 1024 * 1024)
        self.assertEqual(expected, self.recover())
        # Run argument parsing, local recovery and JSON output without a live
        # provider. Installed config/Profile resolution is a separate gate.
        with patch('wb_python.api_cli.ApiWorkbench.from_file', return_value=self.wb), \
                patch('wb_python.api_cli.openai_client') as connect, redirect_stdout(StringIO()) as output:
            result = main(['--workspace', str(self.root), '--config', 'fixture.json',
                           'recover-task', '--profile', 'fixture', '--session', self.session])
        self.assertEqual(0, result)
        self.assertEqual(expected, json.loads(output.getvalue()))
        connect.assert_not_called()

    def test_does_not_fall_back_after_latest_checkpoint_changes(self):
        self.checkpoint()
        _, latest = self.checkpoint()
        latest.write_text('{}')
        with self.assertRaises(WorkbenchError) as changed:
            self.recover()
        self.assertEqual('checkpoint_changed', changed.exception.code)

    def test_checkpoint_event_is_reassembled_across_block_boundaries(self):
        expected, _ = self.checkpoint()
        with patch('wb_python.api_workbench.JOURNAL_SCAN_BLOCK', 13):
            self.assertEqual(expected, self.recover())

    def test_valid_event_above_the_old_byte_cutoff_does_not_block_recovery(self):
        expected, _ = self.checkpoint()
        with self.log.open('ab') as journal:
            journal.write(b'{"kind":"fixture","data":"' + b'x' * (9 * 1024 * 1024) + b'"}\n')
        self.assertEqual(expected, self.recover())

    def test_oversized_partial_tail_is_ignored(self):
        expected, _ = self.checkpoint()
        with self.log.open('ab') as journal:
            journal.write(b'x' * 500)
        with patch('wb_python.api_workbench.JOURNAL_SCAN_BLOCK', 64):
            self.assertEqual(expected, self.recover())

    def test_partial_only_journal_is_uncommitted(self):
        with self.log.open('ab') as journal:
            journal.write(b'{"kind": "task_checkpoint_saved"}')
        with self.assertRaises(WorkbenchError) as missing:
            self.recover()
        self.assertEqual('checkpoint_unavailable', missing.exception.code)
