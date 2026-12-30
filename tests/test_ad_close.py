"""按截图回放识别结果，不连接设备或注册原生回调。"""

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from maa.agent.agent_server import AgentServer

TITLE = "检测欢迎回归标题"
CROSS = "检测欢迎回归关闭按钮"
AD = "检测今日不再弹出按钮"
HOME = "图片识别是否在主页面"
WELCOME = {TITLE, CROSS}


class Replay:
    def __init__(self, *frames):
        self.frames = iter(frames)
        self.tasker = SimpleNamespace(stopping=False, controller=self)
        self.clicks = []
        self.nodes = []
        self.get_node_data = {}.get
        self.failed_click = None
        self.failed_node = None

    def post_screencap(self):
        hits = next(self.frames)
        frame = SimpleNamespace(size=1, hits=hits) if hits is not None else None
        return SimpleNamespace(wait=lambda: SimpleNamespace(succeeded=True, get=lambda: frame))

    def run_recognition(self, node, frame, **kwargs):
        self.nodes.append(node)
        if node == self.failed_node:
            self.failed_node = None
            return None
        return SimpleNamespace(hit=node in frame.hits, all_results=[])

    def post_click(self, x, y):
        self.clicks.append((x, y))
        return SimpleNamespace(wait=lambda: SimpleNamespace(succeeded=(x, y) != self.failed_click))

    def post_start_app(self, package):
        return SimpleNamespace(wait=lambda: SimpleNamespace(succeeded=True))

    post_stop_app = post_start_app


class AdCloseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (
            patch.dict(sys.modules),
            patch.object(AgentServer, "register_custom_action", return_value=True),
            patch.object(AgentServer, "register_custom_recognition", return_value=True),
        ):
            from agent.custom import app_manage_action, fishing_action
            from agent.custom.general import ad_close

        cls.app = app_manage_action
        cls.ads = ad_close
        cls.fishing = fishing_action

    def setUp(self):
        self.sleep = self.enterContext(patch("time.sleep"))

    def test_welcome_then_regular_ad_then_clear(self):
        ctx = Replay(WELCOME, {AD}, {AD}, set())
        self.assertTrue(self.ads.CloseAdAction().run(ctx, None))
        self.assertEqual(ctx.clicks, [(1063, 155), (263, 609), (1061, 157)])

    def test_regular_ad_rechecks_after_checkbox(self):
        for next_frame, success in [(WELCOME, True), (set(), True), (None, False)]:
            with self.subTest(next_frame=next_frame):
                ctx = Replay({AD}, next_frame, set())
                self.assertIs(self.ads.close_ad(ctx), success)
                self.assertEqual(ctx.clicks, [(263, 609)])

    def test_unrelated_cross_and_incomplete_welcome_are_not_clicked(self):
        for hits, expected in [({CROSS}, True), ({TITLE}, False), (set(), True)]:
            with self.subTest(hits=hits):
                ctx = Replay(hits)
                self.assertIs(self.ads.close_ad(ctx), expected)
                self.assertEqual(ctx.clicks, [])

    def test_failed_recognition_is_not_a_miss(self):
        for node in (TITLE, CROSS, AD):
            with self.subTest(node=node):
                ctx = Replay(WELCOME if node == CROSS else set())
                ctx.failed_node = node
                self.assertFalse(self.ads.close_ad(ctx))
                self.assertEqual(ctx.clicks, [])

    def test_failed_click_or_failed_confirmation_stops(self):
        ctx = Replay({AD})
        ctx.failed_click = (263, 609)
        self.assertFalse(self.ads.close_ad(ctx))
        self.assertEqual(ctx.clicks, [(263, 609)])
        ctx = Replay(WELCOME, None)
        self.assertFalse(self.ads.close_ad(ctx))
        self.assertEqual(ctx.clicks, [(1063, 155)])

    def test_stopping_during_delay_prevents_next_click(self):
        for delay, clicks in [(5, []), (1, [(263, 609)])]:
            with self.subTest(delay=delay):
                ctx = Replay({AD})
                self.sleep.side_effect = lambda seconds: setattr(ctx.tasker, "stopping", seconds == delay)
                self.assertFalse(self.ads.close_ad(ctx))
                self.assertEqual(ctx.clicks, clicks)

    def test_persistent_popup_fails_in_both_flows(self):
        for login in (False, True):
            with self.subTest(login=login):
                ctx = Replay(*([WELCOME] * 10))
                if login:
                    self.assertFalse(self.app.wait_for_switch(ctx, 91, handle_ads=True))
                else:
                    self.assertFalse(self.ads.close_ad(ctx))
                self.assertTrue(ctx.clicks)
                self.assertLess(len(ctx.clicks), 10)

    def test_login_requires_fresh_home_after_close(self):
        for last, success in [({HOME}, True), (None, False)]:
            with self.subTest(last=last):
                ctx = Replay({"点击连接开始"}, {"点击进入游戏"}, WELCOME | {HOME}, {HOME}, last)
                self.assertIs(self.app.RestartAndLoginXHGMAction().run(ctx, None), success)
                self.assertEqual(ctx.clicks, [(639, 602), (1103, 632), (1063, 155)])

    def test_late_regular_ad_invalidates_initial_home(self):
        ctx = Replay({HOME}, {AD, HOME}, {AD}, {HOME}, set(), {HOME}, {HOME})
        self.assertTrue(self.app.wait_for_switch(ctx, 91, handle_ads=True))
        self.assertEqual(ctx.clicks, [(263, 609), (1061, 157)])
        self.assertEqual(ctx.nodes.count(HOME), 5)
        self.assertEqual(self.sleep.call_args_list[0].args, (5,))

    def test_home_seen_before_timeout_gets_one_bounded_confirmation(self):
        for timeout, first, last, expected in [
            (0, [], {HOME}, True),
            (5, [], {HOME}, True),
            (3, [set()], {HOME}, True),
            (3, [set()], set(), False),
        ]:
            with self.subTest(timeout=timeout, expected=expected):
                ctx = Replay(*first, {HOME}, last)
                now = 0

                def advance(seconds):
                    nonlocal now
                    now += seconds

                self.sleep.side_effect = advance
                with patch.object(self.app.time, "monotonic", side_effect=lambda: now):
                    self.assertIs(self.app.wait_for_switch(ctx, timeout, handle_ads=True), expected)
                self.assertEqual(now, 2 * len(first) + 5)
                self.assertEqual(ctx.clicks, [])

    def test_stop_during_login_confirmation(self):
        ctx = Replay({HOME})
        self.sleep.side_effect = lambda _: setattr(ctx.tasker, "stopping", True)
        self.assertFalse(self.app.wait_for_switch(ctx, 91, handle_ads=True))
        self.assertEqual(ctx.clicks, [])

    def test_normal_scene_change_retries_transient_failures_without_ads(self):
        ctx = Replay(None, {HOME}, {HOME})
        ctx.failed_node = HOME
        self.assertTrue(self.app.wait_for_switch(ctx, 91))
        self.assertEqual(ctx.nodes, [HOME, HOME])
        self.assertEqual(ctx.clicks, [])

    def test_fishing_does_not_repeat_confirmed_login(self):
        ctx = Replay({"点击进入游戏"}, {HOME}, {HOME})
        action = self.fishing.AutoFishingAction()
        action.except_count = action.restart_count = 0
        self.assertEqual(action.env_check(ctx), 1)
        self.assertEqual(ctx.clicks, [(1103, 632)])

    def test_fishing_propagates_failed_login_and_late_popup_failure(self):
        for frames in [({"点击进入游戏"}, None), ({"点击进入游戏"}, WELCOME, {HOME}, None), (set(), None)]:
            with self.subTest(frames=frames):
                ctx = Replay(*frames)
                action = self.fishing.AutoFishingAction()
                action.except_count = action.restart_count = 0
                self.assertEqual(action.env_check(ctx), -1)

    def test_fishing_stop_after_environment_check_skips_retry_delay(self):
        ctx = Replay()
        action = self.fishing.AutoFishingAction()

        def stop(*args):
            ctx.tasker.stopping = True
            return 30

        argv = SimpleNamespace(custom_action_param='{"max_success_fishing_count":0}')
        with (
            patch.object(self.fishing, "get_fish_navigation", return_value="不导航"),
            patch.object(action, "env_check", stop),
        ):
            self.assertFalse(action.run(ctx, argv))
        self.assertNotIn((30,), [call.args for call in self.sleep.call_args_list])
        self.assertEqual(ctx.clicks, [(640, 10)])
