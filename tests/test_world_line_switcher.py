"""用虚拟时钟验证切线输入顺序和停止边界，不连接控制器。"""

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from maa.agent.agent_server import AgentServer

from agent.constant.key_event import ANDROID_KEY_EVENT_DATA

P = ANDROID_KEY_EVENT_DATA["KEYCODE_P"]


def attempt(line: str) -> list:
    return [P, (989, 672), line, (1217, 668), (1189, 674)]


class WorldLineSwitcherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(sys.modules), patch.object(AgentServer, "register_custom_action", return_value=True):
            from agent.custom.general import world_line_switcher

        cls.switcher = world_line_switcher

    def switch(self, hits=(), *, lines="11,12", stop_at=None, stop_on_recognition=None):
        ctx = Mock()
        ctx.get_node_data.return_value = {"attach": {"line_ids": lines}}
        ctx.tasker.stopping = stop_at == 0
        controller = ctx.tasker.controller
        self.inputs = []
        self.now = 0.0
        self.controller = controller
        ctx.run_task.side_effect = lambda entry: self.inputs.append(entry)

        def click(*args):
            self.inputs.append(args[0] if len(args) == 1 else args)
            return Mock()

        controller.post_click_key.side_effect = click
        controller.post_click.side_effect = click

        def send_text(node, pipeline_override):
            self.inputs.append(pipeline_override[node]["action"]["param"]["input_text"])

        def recognize(node, image):
            # 第一次识别省电模式，之后识别主页面。
            count = ctx.run_recognition.call_count
            if count == stop_on_recognition:
                ctx.tasker.stopping = True
            return SimpleNamespace(hit=hits[count - 1])

        def sleep(seconds):
            self.now += seconds
            if stop_at is not None and self.now >= stop_at:
                ctx.tasker.stopping = True

        ctx.run_action.side_effect = send_text
        ctx.run_recognition.side_effect = recognize
        clock = SimpleNamespace(monotonic=lambda: self.now, sleep=sleep)
        with patch.object(self.switcher, "time", clock):
            return self.switcher.SwitchLineAction().run(ctx, None)

    def test_stop_before_or_during_power_save_check(self):
        self.assertFalse(self.switch(stop_at=0))
        self.controller.post_screencap.assert_not_called()
        self.assertEqual(self.inputs, [])
        self.assertFalse(self.switch([True], stop_on_recognition=1))
        self.assertEqual(self.inputs, [])

    def test_stop_during_each_input_delay(self):
        for index in range(5):
            with self.subTest(index=index):
                stop_at = index * 3 + 0.05
                self.assertFalse(self.switch([False], stop_at=stop_at))
                self.assertEqual(self.inputs, attempt("11")[: index + 1])
                self.assertLess(self.now - stop_at, 0.2)
                self.assertEqual(self.controller.post_screencap.call_count, 1)

    def test_stop_during_recognition_skips_retry_and_back_key(self):
        for lines in ("11,12", "11"):
            with self.subTest(lines=lines):
                self.assertFalse(self.switch([False, True], lines=lines, stop_on_recognition=2))
                self.assertEqual(self.inputs, attempt("11"))

    def test_stop_while_loading_does_not_wait_or_report_success(self):
        self.assertFalse(self.switch([False, False, False], stop_at=15.05))
        self.assertLess(self.now, 15.25)
        self.assertFalse(self.switch([False, False, True], stop_on_recognition=3))
        self.assertEqual(self.inputs, attempt("11"))

    def test_wake_retry_and_wait_for_main_page(self):
        self.assertTrue(self.switch([True, True, False, False, True]))
        self.assertEqual(self.inputs, ["从省电模式唤醒", *attempt("11"), *attempt("12")])
        self.assertAlmostEqual(self.now, 32)

    def test_exhausted_lines_close_panel(self):
        self.assertFalse(self.switch([False, True, True]))
        self.assertEqual(self.inputs, [*attempt("11"), *attempt("12"), P])
        self.assertAlmostEqual(self.now, 31)
