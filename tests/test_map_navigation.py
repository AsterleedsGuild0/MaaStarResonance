"""重放地图识别结果，断言游戏实际会收到的输入。"""

import re
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import numpy
from maa.agent.agent_server import AgentServer
from maa.define import Rect

from agent.constant.map_point import NAVIGATE_DATA


class MapNavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(sys.modules), patch.object(AgentServer, "register_custom_action", return_value=True):
            from agent.custom import teleport_action

        cls.nav = teleport_action

    def setUp(self):
        self.enterContext(patch.object(self.nav.time, "sleep"))
        self.switch_map = self.nav.switch_map
        self.enterContext(patch.object(self.nav, "switch_map", return_value=True))
        self.enterContext(patch.object(self.nav, "get_area_change_timeout", return_value=1))
        self.ctx = Mock()
        self.ctx.tasker.stopping = False
        self.controller = self.ctx.tasker.controller
        self.controller.post_click.return_value.wait.return_value.succeeded = True
        self.controller.post_swipe.return_value.wait.return_value.succeeded = True
        self.frame = numpy.zeros((720, 1280, 3), dtype=numpy.uint8)
        self.controller.post_screencap.return_value.wait.return_value.get.side_effect = lambda: self.frame
        self.ctx.run_recognition.side_effect = self.recognize
        self.location = "巴哈马尔高原"
        self.row = "浮游之茧"
        self.title = "浮游之茧（赛季等级Lv60）"
        self.floor = "旷地"
        self.button = True
        self.panel = True

    def recognize(self, node, image, pipeline_override=None):
        box = Rect(159, 25, 40, 40)
        if node == "通用文字识别":
            params = pipeline_override[node]
            x = params["roi"][0]
            if x < 170:
                text = self.location
            elif x < 450:
                box = Rect(260, 101, 100, 20)
                text = self.row
            else:
                text = self.title
            hit = bool(re.search(params["expected"], text))
        elif node.startswith("高原"):
            hit = self.floor in node
            box = Rect(1206, 429, 49, 115)
        else:
            hit = {
                "地图标记入口": True,
                "地图标记列表标题": self.panel and self.controller.post_click.called,
                "图片识别地点是否可以直接导航": self.button,
                "图片识别是否已经打开地图": False,
                "图片识别是否在主页面": True,
            }[node]
        return SimpleNamespace(hit=hit, box=box if hit else None)

    def navigate(self, point="Lv60浮游之茧"):
        return self.nav.teleport_or_navigate(self.ctx, None, point, "导航", NAVIGATE_DATA)

    def test_map_scroll_does_not_skip_middle_rows(self):
        # 一屏能看到约 340 像素；大幅滑动会从第一页直接跳到底部。
        offset = 0

        def scroll(x, y, end_x, end_y, duration):
            nonlocal offset
            offset += y - end_y
            return SimpleNamespace(wait=lambda: SimpleNamespace(succeeded=True))

        def recognize(node, image, pipeline_override=None):
            if node == "图片识别是否已经打开地图":
                return SimpleNamespace(hit=True)
            y = 710 - offset
            return SimpleNamespace(hit=300 <= y <= 610, box=Rect(62, y, 84, 26))

        self.controller.post_swipe.side_effect = scroll
        self.ctx.run_recognition.side_effect = recognize
        self.assertTrue(self.switch_map(self.ctx, "月影之野"))
        self.assertEqual(self.controller.post_click.call_args_list, [call(150, 666), call(104, 710 - offset + 13)])

    def test_cancel_during_map_search_does_not_click_result(self):
        def recognize(node, image, pipeline_override=None):
            if node == "通用文字识别":
                self.ctx.tasker.stopping = True
            return SimpleNamespace(hit=True, box=Rect(62, 512, 84, 26))

        self.ctx.run_recognition.side_effect = recognize
        self.assertFalse(self.switch_map(self.ctx, "月影之野"))
        self.controller.post_click.assert_called_once_with(150, 666)
        self.controller.post_swipe.assert_not_called()

    def test_missing_marker_does_not_click_map_or_add_marker(self):
        self.row = "神悬御柱"
        self.assertFalse(self.navigate())
        self.assertEqual(self.controller.post_click.call_args_list, [call(179, 45)])
        self.controller.post_swipe.assert_called_once()
        self.controller.post_click_key.assert_called_once()

    def test_translucent_list_must_not_trigger_a_click_on_the_map_behind_it(self):
        self.location = "月影之野"

        def recognize(node, image, pipeline_override=None):
            if node == "地图标记列表标题":
                return SimpleNamespace(hit=True)
            return self.recognize(node, image, pipeline_override)

        self.ctx.run_recognition.side_effect = recognize
        self.assertFalse(self.navigate("Lv75浮游之茧"))
        self.controller.post_click.assert_not_called()
        self.controller.post_swipe.assert_not_called()

    def test_different_map_or_closed_list_cannot_select_an_item(self):
        self.location = "月影之野"
        self.assertFalse(self.navigate())
        self.controller.post_click.assert_not_called()
        self.location = "巴哈马尔高原"
        self.panel = False
        self.assertFalse(self.navigate())
        self.controller.post_click.assert_called_once_with(179, 45)
        self.controller.post_swipe.assert_not_called()

    def test_wrong_level_unrelated_title_and_missing_button_never_navigate(self):
        for title, button in [
            ("浮游之茧 Lv75", True),
            ("浮游之茧 Lv600", True),
            ("神悬御柱 Lv60", True),
            (self.title, False),
        ]:
            with self.subTest(title=title, button=button):
                self.title, self.button = title, button
                self.controller.reset_mock()
                self.assertFalse(self.navigate())
                self.assertEqual(self.controller.post_click.call_args_list, [call(179, 45), call(310, 111)])

    def test_new_page_with_correct_level_navigates(self):
        self.location = "月影之野"
        self.title = "浮游之茧（赛季等级Lv75）"
        self.row = "其他活动"

        def scroll(*args):
            self.frame = numpy.ones_like(self.frame)
            self.row = "浮游之茧"
            return SimpleNamespace(wait=lambda: SimpleNamespace(succeeded=True))

        self.controller.post_swipe.side_effect = scroll
        self.assertTrue(self.navigate("Lv75浮游之茧"))
        self.assertEqual(self.controller.post_click.call_args_list, [call(179, 45), call(310, 111), call(1000, 650)])

    def test_unconfirmed_floor_stops_before_selecting_a_location(self):
        self.floor = "深域"
        self.assertFalse(self.navigate())
        self.controller.post_click.assert_called_once_with(1230, 457)

    def test_floor_switch_requires_visual_confirmation_in_both_directions(self):
        for target, initial, y in [("深域", "旷地", 515), ("旷地", "深域", 457)]:
            with self.subTest(floor=target):
                self.floor = initial
                self.controller.reset_mock()

                def select(x, pos):
                    self.floor = target
                    return SimpleNamespace(wait=lambda: SimpleNamespace(succeeded=True))

                self.controller.post_click.side_effect = select
                self.assertTrue(self.nav._select_floor(self.ctx, target))
                self.assertTrue(self.nav._select_floor(self.ctx, target))
                self.controller.post_click.assert_called_once_with(1230, y)

    def test_stopping_before_next_page_prevents_followup_input(self):
        self.row = "其他活动"

        def stop(*args):
            self.ctx.tasker.stopping = True
            return SimpleNamespace(wait=lambda: SimpleNamespace(succeeded=True))

        self.controller.post_swipe.side_effect = stop
        self.assertFalse(self.navigate())
        self.controller.post_click.assert_called_once_with(179, 45)
        self.controller.post_click_key.assert_not_called()
