"""验证 PI 数字输入和 Agent 读取的同一组 attach 参数，不启动客户端。"""

import json
import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from maa.agent.agent_server import AgentServer

from agent.attach.common_attach import get_area_change_timeout, get_login_timeout
from agent.attach.fishing_attach import get_max_restart_count, get_restart_for_except
from agent.attach.little_game_attach import get_game_wait_time_limit
from agent.logger import logger
from agent.utils.param_utils import CustomActionParamError
from scripts.json_utils import remove_line_comments

ASSETS = Path(__file__).resolve().parents[1] / "assets"
LOGIN = "登录超时时长"
AREA = "场景切换超时时长"
RESTART = "最大重启游戏次数限制"
WAITS = {
    "游星岛麻将小活动": "对局开始前的最大等待时长",
    "游星岛环城载具赛小活动": "比赛开始前的最大等待时长",
}


def load_json(path):
    return json.loads(remove_line_comments(path.read_text(encoding="utf-8-sig")))


def context(nodes):
    return SimpleNamespace(get_node_data=nodes.get)


class PiInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pi = load_json(ASSETS / "interface.json")
        cls.options = pi["option"]
        cls.tasks = {task["name"]: task.get("option", []) for task in pi["task"]}

    def override(self, name, raw=None):
        """只展开这五项使用的完整整数占位符，不模拟客户端对非法输入的处理。"""
        option = self.options[name]
        self.assertEqual(option["type"], "input")
        (field,) = option["inputs"]
        self.assertEqual(field["pipeline_type"], "int")
        value = field["default"] if raw is None else raw
        self.assertRegex(value, field["verify"])
        placeholder = json.dumps("{" + field["name"] + "}")
        return json.loads(json.dumps(option["pipeline_override"]).replace(placeholder, value))

    def test_independent_timeouts(self):
        for name in (LOGIN, AREA):
            self.assertIn(name, self.tasks["重启并登录星痕共鸣"])
        for login, area, expected in [("241", "91", (241, 91)), (None, None, (240, 90))]:
            with self.subTest(login=login, area=area):
                nodes = self.override(LOGIN, login) | self.override(AREA, area)
                self.assertEqual(nodes["获取参数-登录超时时长"]["attach"], {"login_timeout": expected[0]})
                self.assertEqual(nodes["获取参数-场景切换超时时长"]["attach"], {"area_change_timeout": expected[1]})
                ctx = context(nodes)
                self.assertEqual((get_login_timeout(ctx), get_area_change_timeout(ctx)), expected)

    def test_missing_overrides_keep_resource_and_agent_defaults(self):
        general = load_json(ASSETS / "resource/base/pipeline/general.json")
        for nodes in (general, {}):
            ctx = context(nodes)
            self.assertEqual(get_login_timeout(ctx), 300)
            self.assertEqual(get_area_change_timeout(ctx), 90)
        ctx = context(general | self.override(AREA, "91"))
        self.assertEqual(get_login_timeout(ctx), 300)
        self.assertEqual(get_area_change_timeout(ctx), 91)

    def test_restart_limit_only_when_enabled(self):
        switch = "如遇到不可恢复异常是否重启游戏"
        self.assertIn(switch, self.tasks["自动钓鱼"])
        self.assertNotIn(RESTART, self.tasks["自动钓鱼"])
        option = self.options[switch]
        cases = {case["name"]: case for case in option["cases"]}
        default = cases[option["default_case"]]
        self.assertNotIn(RESTART, default.get("option", []))
        self.assertFalse(get_restart_for_except(context(default["pipeline_override"])))
        enabled = cases["是"]
        self.assertIn(RESTART, enabled["option"])
        for raw, expected in [(None, 5), ("7", 7), ("0", 0)]:
            nodes = enabled["pipeline_override"] | self.override(RESTART, raw)
            self.assertEqual(nodes["获取参数-最大重启游戏次数限制"]["attach"], {"max_restart_count": expected})
            self.assertTrue(get_restart_for_except(context(nodes)))
            self.assertEqual(get_max_restart_count(context(nodes)), expected)

    def test_game_waits_allow_explicit_zero(self):
        for task, name in WAITS.items():
            self.assertIn(name, self.tasks[task])
            for raw, expected in [(None, 0), ("0", 0), ("37", 37)]:
                with self.subTest(task=task, raw=raw):
                    nodes = self.override(name, raw)
                    self.assertEqual(nodes["获取参数-游戏等待超时时间"]["attach"], {"wait_time_limit": expected})
                    self.assertEqual(get_game_wait_time_limit(context(nodes)), expected)

    def test_pi_rejects_invalid_integer_text(self):
        for name in (LOGIN, AREA, RESTART, *WAITS.values()):
            (field,) = self.options[name]["inputs"]
            for raw in ("", " ", "abc", "1a", "-1", "0.3", "01"):
                with self.subTest(name=name, raw=raw):
                    self.assertIsNone(re.search(field["verify"], raw))

    def test_agent_rejects_invalid_values_and_accepts_legacy_integer_strings(self):
        for name, read in [
            (LOGIN, get_login_timeout),
            (AREA, get_area_change_timeout),
            (RESTART, get_max_restart_count),
            *[(name, get_game_wait_time_limit) for name in WAITS.values()],
        ]:
            nodes = self.override(name)
            (node,) = nodes.values()
            (key,) = node["attach"]
            ctx = context(nodes)
            for value in ("", "abc", " ", "-1", False, True, 0.3, 1.5, -1, None):
                with self.subTest(name=name, value=value), self.assertRaises(CustomActionParamError):
                    node["attach"][key] = value
                    read(ctx)
            for value in ("0", "37"):
                node["attach"][key] = value
                self.assertEqual(read(ctx), int(value))

    def test_invalid_options_fail_before_game_actions(self):
        # 只隔离导入时的原生注册，实际执行各动作的 run 和参数读取。
        with (
            patch.dict(sys.modules),
            patch.object(AgentServer, "register_custom_action", return_value=True),
            patch.object(AgentServer, "register_custom_recognition", return_value=True),
        ):
            from agent.custom.app_manage_action import RestartAndLoginXHGMAction
            from agent.custom.fishing_action import AutoFishingAction
            from agent.custom.little_games.maj_star import MajStarPointAction
            from agent.custom.little_games.vehicle_race import VehicleRacePointAction

        class InputOnlyContext:
            def __init__(self, nodes):
                self.get_node_data = nodes.get
                self.accessed_tasker = False

            @property
            def tasker(self):
                self.accessed_tasker = True
                raise AssertionError("参数无效时不应截图或操作游戏")

        errors = []
        self.addCleanup(logger.remove, logger.add(errors.append, level="ERROR", format="{message}"))
        argv = SimpleNamespace(custom_action_param='{"max_success_fishing_count":0,"max_game_count":0}')
        for name, action, label in [
            (LOGIN, RestartAndLoginXHGMAction, LOGIN),
            (AREA, RestartAndLoginXHGMAction, AREA),
            (RESTART, AutoFishingAction, "最大重启游戏次数"),
            ("对局开始前的最大等待时长", MajStarPointAction, "游戏等待时长"),
            ("比赛开始前的最大等待时长", VehicleRacePointAction, "游戏等待时长"),
        ]:
            with self.subTest(name=name):
                nodes = self.override(name)
                (node,) = nodes.values()
                (key,) = node["attach"]
                node["attach"][key] = -1
                ctx = InputOnlyContext(nodes)
                errors.clear()
                self.assertIs(action().run(ctx, argv), False)
                self.assertFalse(ctx.accessed_tasker)
                self.assertIn(label, "".join(errors))
                self.assertIn("-1", "".join(errors))
