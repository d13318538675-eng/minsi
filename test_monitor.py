import json
import tempfile
from io import BytesIO
from pathlib import Path
from unittest import TestCase, mock

import monitor


class FakeResponse(BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class MonitorTests(TestCase):
    @mock.patch("monitor.urllib.request.urlopen")
    def test_fetch_announcements_reads_every_catalog(self, urlopen):
        payload = {"data": {"catalogs": [
            {"catalogId": 48, "catalogName": "New Listing", "articles": [
                {"code": "new", "title": "New coin", "releaseDate": 2}]},
            {"catalogId": 157, "catalogName": "Maintenance", "articles": [
                {"code": "maintenance", "title": "Maintenance", "releaseDate": 3}]},
            {"catalogId": 93, "catalogName": "Activity", "articles": [
                {"code": "new", "title": "Duplicate", "releaseDate": 2},
                {"code": "alpha", "title": "Alpha Airdrop", "releaseDate": 1}]},
        ]}}
        urlopen.return_value = FakeResponse(json.dumps(payload).encode())
        self.assertEqual([item["id"] for item in monitor.fetch_announcements()],
                         ["maintenance", "new", "alpha"])

    def test_alpha_airdrops_match_both_sources(self):
        for text in (
            "币安 Alpha 空投预告，领取时间明日公布",
            "币安Alpha空投现在可申领",
            "Alpha空投：积分门槛更新",
            "Binance ALPHA: ABC Airdrop Coming Soon",
            "Eligible users with 200 Alpha Points can claim 100 ABC tokens",
            "Alpha 活动页现已开放申领 ABC 代币",
        ):
            with self.subTest(text=text):
                self.assertEqual(monitor.square_post_match_reason(text), "Alpha空投")
                self.assertEqual(monitor.announcement_match_reason(
                    {"catalog_id": 93, "title": text}), "Alpha空投")

    def test_non_airdrop_and_finished_messages_are_silent(self):
        for text in (
            "币安 Alpha 新币上线",
            "Binance Alpha Trading Competition: Share Rewards",
            "Alpha 交易赛，领取空投奖励",
            "Alpha Trading Tournament Airdrop Rewards",
            "现货交易赛，分享奖池",
            "全新项目 TGE 即将上线",
            "Binance Will List ABC",
            "Launchpool 新一期空投",
            "HODLer Airdrops: Claim ABC Tokens",
            "普通钱包空投现在可申领",
            "Alpha 空投已结束",
            "Alpha 空投领取时间已结束",
            "Binance Alpha Has Completed an Airdrop Distribution",
            "Alpha Airdrop Recap",
            "Alphabet Airdrop",
            "祝大家周末愉快",
        ):
            with self.subTest(text=text):
                self.assertIsNone(monitor.alpha_airdrop_match_reason(text))

    def test_other_useful_updates_are_retained(self):
        for text, reason in (
            ("币安 Alpha 新币上线", "Alpha新币/活动"),
            ("现货交易赛，分享奖池", "交易赛"),
            ("全新项目 TGE 即将上线", "新币上线"),
            ("Launchpool 新一期空投", "Launchpool/HODLer/Megadrop"),
            ("HODLer Airdrops: Claim ABC Tokens", "Launchpool/HODLer/Megadrop"),
            ("普通钱包空投现在可申领", "空投/申领"),
        ):
            with self.subTest(text=text):
                self.assertEqual(monitor.square_post_match_reason(text), reason)
        self.assertEqual(monitor.announcement_match_reason({
            "catalog_id": 48, "title": "Binance Will List ABC"}), "新币/新交易对")
        self.assertEqual(monitor.announcement_match_reason({
            "catalog_id": 93, "title": "Binance Alpha Trading Competition: Share Rewards"}),
            "Alpha交易赛")
        self.assertEqual(monitor.announcement_match_reason({
            "catalog_id": 93, "title": "Claim a Wallet Airdrop Now"}), "空投/申领")

    def test_finished_updates_are_excluded_from_all_sources(self):
        for text in ("Alpha 空投已结束", "Alpha 空投领取时间已结束",
                     "Alpha Airdrop Recap", "交易赛活动已结束"):
            with self.subTest(text=text):
                self.assertIsNone(monitor.square_post_match_reason(text))
                self.assertIsNone(monitor.announcement_match_reason(
                    {"catalog_id": 93, "title": text}))

    def test_maintenance_catalog_is_silent(self):
        self.assertIsNone(monitor.announcement_match_reason(
            {"catalog_id": 157, "title": "Alpha Airdrop Wallet Maintenance"}))

    def test_new_cycle_can_follow_finished_cycle(self):
        self.assertEqual(monitor.square_post_match_reason(
            "上期 Alpha 空投活动已结束，新一期 Alpha 空投现已开启"), "Alpha空投")

    def test_deduplication_and_scope_migration(self):
        items = [
            {"id": "seen", "catalog_id": 48, "title": "Alpha Airdrop OLD"},
            {"id": "new", "catalog_id": 48, "title": "Alpha Airdrop NEW"},
            {"id": "other", "catalog_id": 93, "title": "Alpha Airdrop XYZ"},
            {"id": "listing", "catalog_id": 48, "title": "Binance Will List XYZ"},
        ]
        old_scope = monitor.select_announcement_alerts(items, {"seen"}, False)
        self.assertEqual([item["id"] for item in old_scope], ["new", "listing"])
        current_scope = monitor.select_announcement_alerts(items, {"seen"}, True)
        self.assertEqual([item["id"] for item in current_scope], ["new", "other", "listing"])
        self.assertEqual(monitor.select_announcement_alerts(items, set(), False), [])

    def test_state_accepts_previous_scope_without_resetting_deduplication(self):
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(monitor, "STATE_FILE", Path(directory) / "seen.json"):
                for scope in ("all", "important_v1", "alpha_airdrop_v1", "important_v2_alpha_priority"):
                    monitor.STATE_FILE.write_text(json.dumps({
                        "seen_announcement_codes": ["old"],
                        "seen_square_post_ids": ["post"], "announcement_scope": scope}),
                        encoding="utf-8")
                    self.assertEqual(monitor.load_state(), ({"old"}, {"post"}, True, True))
                monitor.save_state(["old", "new"], ["post"])
                self.assertEqual(monitor.load_state(), ({"old", "new"}, {"post"}, True, True))

    @mock.patch("monitor.send_qq_message")
    @mock.patch.dict("monitor.os.environ", {
        "QQ_EMAIL": "example@qq.com", "QQ_AUTH_CODE": "fake-test-only",
        "TO_EMAIL": "example@qq.com"})
    def test_email_shows_exact_details_and_does_not_invent_missing_fields(self, smtp):
        text = "Alpha 空投 ABC。2026年10月10日 20:00（UTC+8）开启领取。需 200 Alpha 积分，消耗 15 积分"
        monitor.send_email([
            {"source": "币安华语广场", "title": text, "url": "https://example.com/abc", "match_reason": "Alpha空投"},
            {"source": "币安公告", "title": "Alpha 空投 XYZ 预告", "url": "https://example.com/xyz", "match_reason": "Alpha空投"},
            {"source": "币安公告", "title": "Binance Will List OTHER", "url": "https://example.com/other", "match_reason": "新币/新交易对"},
        ])
        message = smtp.call_args.args[2]
        self.assertEqual(message["Subject"], "Binance Alpha 空投 2 条｜其他动态 1 条")
        body = message.get_content()
        self.assertIn("20:00（UTC+8）", body)
        self.assertIn("需 200 Alpha 积分，消耗 15 积分", body)
        self.assertIn("当前消息未披露，请打开原文确认", body)
        self.assertIn("https://example.com/abc", body)
        self.assertLess(body.index("Alpha 空投 XYZ"), body.index("Binance Will List OTHER"))

    @mock.patch("monitor.save_state")
    @mock.patch("monitor.send_email", side_effect=RuntimeError("SMTP offline"))
    @mock.patch("monitor.load_state", return_value=({"old"}, set(), True, True))
    @mock.patch("monitor.fetch_square_posts", return_value=[])
    @mock.patch("monitor.fetch_announcements", return_value=[
        {"id": "new", "catalog_id": 93, "title": "Alpha Airdrop"}])
    def test_failed_email_keeps_alert_retryable(self, _fetch, _square, _state, _send, save):
        with self.assertRaisesRegex(RuntimeError, "SMTP offline"):
            monitor.main()
        save.assert_not_called()


if __name__ == "__main__":
    import unittest
    unittest.main()
