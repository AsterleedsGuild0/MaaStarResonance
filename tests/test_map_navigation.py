"""重放地图识别结果，断言游戏实际会收到的输入。"""

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from maa.agent.agent_server import AgentServer
from maa.define import Rect

from agent.constant.map_point import MAP_POINT_DATA, NAVIGATE_DATA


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
        self.ctx.run_recognition.side_effect = self.recognize
        self.floor = "旷地"

    def recognize(self, node, image, pipeline_override=None):
        if node.startswith("高原"):
            hit = self.floor in node
            return SimpleNamespace(hit=hit, box=Rect(1206, 429, 49, 115) if hit else None)
        return SimpleNamespace(hit=node in {"图片识别地点是否可以直接导航", "图片识别是否在主页面"})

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

    def test_unconfirmed_floor_stops_before_selecting_a_location(self):
        self.floor = "深域"
        self.assertFalse(
            self.nav.teleport_or_navigate(self.ctx, "巴哈马尔高原", "传送-神悬御柱", "传送", MAP_POINT_DATA)
        )
        self.controller.post_click.assert_called_once_with(1230, 457)

    def test_tasks_can_still_navigate_by_location(self):
        for area, point in [(None, "阿斯特里斯-右边钓鱼点"), ("游星岛", "雀牌游戏")]:
            with self.subTest(point=point):
                self.controller.reset_mock()
                self.assertTrue(self.nav.teleport_or_navigate(self.ctx, area, point, "导航", NAVIGATE_DATA))
                target = NAVIGATE_DATA[area or "阿斯特里斯"][point]
                self.assertEqual(
                    self.controller.post_click.call_args_list, [call(target["x"], target["y"]), call(1000, 650)]
                )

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
