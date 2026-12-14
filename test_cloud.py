import os
import tempfile
from pathlib import Path
from unittest import TestCase, mock

import cloud
import monitor
import smtp_transport

class TestWorkflow(TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.enterContext(mock.patch.object(cloud, "READY", root / "mail-ready"))
        self.enterContext(mock.patch.object(monitor, "STATE_FILE", root / "seen.json"))
        self.enterContext(mock.patch.dict(os.environ, {
            "QQ_EMAIL": "example@qq.com", "QQ_AUTH_CODE": "fake-test-only",
            "TO_EMAIL": "a@example.com，b@example.com, a@example.com",
        }, clear=True))
        monitor.save_state(["old"], ["post"])
        self.send = self.enterContext(mock.patch.object(monitor, "send_email"))
        self.ann = self.enterContext(mock.patch.object(monitor, "fetch_announcements",
            return_value=[dict(id="old", catalog_id=48, title="Alpha Airdrop")]))
        self.enterContext(mock.patch.object(monitor, "fetch_square_posts",
            return_value=[dict(id="post", title="Alpha Airdrop")]))

    def test_wait_for_config_without_consuming_updates(self):
        del os.environ["TO_EMAIL"]
        self.ann.return_value.append(dict(id="new", catalog_id=48, title="Binance Will List NEW"))
        self.assertEqual(cloud.run("monitor"), 0)
        self.send.assert_not_called()
        self.assertNotIn("new", monitor.load_state()[0])
        self.assertFalse(cloud.READY.exists())

    def test_startup_then_one_new_update(self):
        self.assertEqual(cloud.run("monitor"), 0)
        self.send.assert_called_once_with([], test=True)
        self.assertEqual(os.environ["TO_EMAIL"], "a@example.com, b@example.com")
        self.ann.return_value.append(dict(id="new", catalog_id=93, title="Alpha Airdrop NEW"))
        for _ in range(2):
            self.assertEqual(cloud.run("monitor"), 0)
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(self.send.call_args.args[0][0]["id"], "new")

    def test_failed_first_message(self):
        self.send.side_effect = RuntimeError("test")
        with self.assertRaises(RuntimeError):
            cloud.run("monitor")
        self.assertFalse(cloud.READY.exists())

    def test_source_check_is_read_only(self):
        state = monitor.STATE_FILE.read_bytes()
        self.assertEqual(cloud.run("check"), 0)
        self.assertEqual(state, monitor.STATE_FILE.read_bytes())
        self.send.assert_not_called()

    @mock.patch("smtp_transport.IPv4SMTP_SSL")
    @mock.patch("smtp_transport.IPv4SMTP")
    def test_ambiguous_submission_does_not_repeat(self, first, second):
        first.return_value.__enter__.return_value.send_message.side_effect = TimeoutError()
        with self.assertRaises(RuntimeError):
            smtp_transport.send_qq_message("test@example.com", "dummy", mock.Mock())
        second.assert_not_called()
