"""离线回放收线时的触点事件，不连接设备。"""

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from maa.agent.agent_server import AgentServer

from scripts.json_utils import remove_line_comments

PIPELINE = Path(__file__).resolve().parents[1] / "assets/resource/base/pipeline/fishing/main_action.json"


class ReelReplay:
    nodes = json.loads(remove_line_comments(PIPELINE.read_text(encoding="utf-8-sig")))

    def __init__(self, *frames):
        self.frames = iter(frames)
        self.tasker = SimpleNamespace(stopping=False, controller=self)
        self.events = []
        self.auto_up = set()
        self.stop_on = None
        self.fail_on = None
        self.elapsed = 0.0

    def monotonic(self):
        return self.elapsed

    def sleep(self, seconds):
        self.elapsed += seconds

    def post_screencap(self):
        frame = next(self.frames)
        if frame is None:
            return SimpleNamespace(wait=lambda: SimpleNamespace(succeeded=False))
        image = SimpleNamespace(size=1, **frame)
        return SimpleNamespace(wait=lambda: SimpleNamespace(succeeded=True, get=lambda: image))

    def run_recognition(self, node, frame):
        if node == "检测钓鱼中图标":
            return SimpleNamespace(hit=not frame.done)
        if node == "检测张力百分比":
            return SimpleNamespace(hit=True, best_result=SimpleNamespace(text=frame.tension))
        if node == "检查向右箭头" and self.stop_on == "识别":
            self.stop()
        hit = node == f"检查向{frame.arrow}箭头"
        return SimpleNamespace(hit=hit, best_result=SimpleNamespace(score=0.95) if hit else None)

    def stop(self):
        self.tasker.stopping = True
        self.events.extend(("up", contact) for contact in sorted(self.auto_up))
        self.auto_up.clear()

    def input_job(self, event):
        self.events.append(event)
        if event == self.stop_on:
            self.stop()
        return SimpleNamespace(wait=lambda: SimpleNamespace(succeeded=event != self.fail_on))

    def run_action(self, name):
        action = self.nodes[name]["action"]
        if action["type"] != "TouchDown":
            raise AssertionError(name)
        param = action["param"]
        contact = param["contact"]
        if param.get("auto_up"):
            self.auto_up.add(contact)
        result = self.input_job(("down", contact)).wait()
        return SimpleNamespace(success=result.succeeded)

    def post_touch_up(self, contact):
        self.auto_up.discard(contact)
        return self.input_job(("up", contact))

    def post_click(self, x, y, contact, pressure):
        return self.input_job(("click", contact))


LEFT = {"arrow": "左", "tension": "40%"}
BOTH = [("down", 1), ("down", 0), ("up", 0), ("up", 1)]


class FishingReelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (
            patch.dict(sys.modules),
            patch.object(AgentServer, "register_custom_action", return_value=True),
            patch.object(AgentServer, "register_custom_recognition", return_value=True),
        ):
            from agent.custom import fishing_action

        cls.fishing = fishing_action

    def setUp(self):
        self.action = self.fishing.AutoFishingAction()
        self.action.used_bait_count = 0

    def reel(self, ctx):
        with patch.object(self.fishing, "time", ctx):
            return self.action.reel_loop(ctx)

    def test_stop_releases_only_held_contacts_and_never_presses_the_next_one(self):
        for stop, expected in [("识别", []), (("down", 1), [("down", 1), ("up", 1)]), (("down", 0), BOTH)]:
            with self.subTest(stop=stop):
                ctx = ReelReplay(LEFT)
                ctx.stop_on = stop
                self.assertFalse(self.reel(ctx))
                self.assertEqual(ctx.events, expected)
        self.assertEqual(self.action.used_bait_count, 0)

    def test_stop_during_rhythm_click_does_not_release_reel_twice(self):
        ctx = ReelReplay(LEFT, {"arrow": "左", "tension": "85%"})
        ctx.stop_on = ("click", 0)
        self.assertFalse(self.reel(ctx))
        self.assertEqual(ctx.events, [*BOTH[:3], ("click", 0), ("up", 1)])

    def test_stop_during_direction_change_does_not_press_new_direction(self):
        ctx = ReelReplay(LEFT, {"arrow": "右", "tension": "40%"})
        ctx.stop_on = ("up", 1)
        self.assertFalse(self.reel(ctx))
        self.assertEqual(ctx.events, [("down", 1), ("down", 0), ("up", 1), ("up", 0)])

    def test_stop_before_down_result_uses_native_release_for_both_directions(self):
        for arrow in ("左", "右"):
            with self.subTest(arrow=arrow):
                ctx = ReelReplay({"arrow": arrow, "tension": "40%"})
                ctx.fail_on = ctx.stop_on = ("down", 0)
                self.assertFalse(self.reel(ctx))
                self.assertEqual(ctx.events, BOTH)

    def test_capture_failure_releases_both(self):
        ctx = ReelReplay(LEFT, None)
        self.assertFalse(self.reel(ctx))
        self.assertEqual(ctx.events, BOTH)

    def test_exception_still_releases_both(self):
        ctx = ReelReplay(LEFT)
        with (
            patch.object(ctx, "sleep", side_effect=RuntimeError("中断")),
            self.assertRaisesRegex(RuntimeError, "中断"),
        ):
            self.reel(ctx)
        self.assertEqual(ctx.events, BOTH)

    def test_reel_release_exception_does_not_skip_direction_release(self):
        ctx = ReelReplay(LEFT, None)
        with (
            patch.object(self.action, "stop_reel_in", side_effect=RuntimeError("抬手异常")),
            self.assertRaisesRegex(RuntimeError, "抬手异常"),
        ):
            self.reel(ctx)
        self.assertEqual(ctx.events, [("down", 1), ("down", 0), ("up", 1)])

    def test_action_does_not_report_success_or_continue_after_reel_failure(self):
        ctx = ReelReplay({"arrow": "左"})
        ctx.get_node_data = {}.get
        ctx.run_action = lambda name: ctx.events.append(name)
        ctx.run_recognition = lambda name, img: SimpleNamespace(hit=True)
        ctx.post_click = lambda *args: ctx.input_job("点击")
        argv = SimpleNamespace(custom_action_param='{"max_success_fishing_count":1}')
        with (
            patch.object(self.fishing, "get_fish_navigation", return_value="不导航"),
            patch.object(self.action, "env_check", return_value=0),
            patch.object(self.action, "ensure_equipment"),
            patch.object(self.action, "reel_loop", return_value=False),
            patch.object(self.fishing.time, "sleep"),
        ):
            self.assertFalse(self.action.run(ctx, argv))
        self.assertEqual(ctx.events, ["点击", "点击抛竿按钮", "点击"])

    def test_natural_end_requires_both_releases(self):
        for fail in (None, ("up", 0), ("up", 1)):
            with self.subTest(fail=fail):
                ctx = ReelReplay(LEFT, {"done": True})
                ctx.fail_on = fail
                with patch.object(ctx, "sleep", side_effect=lambda _: setattr(ctx, "elapsed", 3)):
                    self.assertIs(self.reel(ctx), fail is None)
                self.assertEqual(ctx.events, BOTH)

    def test_timeout_releases_before_recovery_and_respects_stop_during_delay(self):
        for stop in (False, True):
            with self.subTest(stop=stop):
                ctx = ReelReplay(LEFT)

                def advance(seconds):
                    ctx.elapsed = 151
                    if seconds == 1:
                        self.assertEqual(ctx.events, BOTH)
                        ctx.tasker.stopping = stop

                ctx.sleep = advance
                with patch.object(self.fishing, "default_ensure_main_page") as recover:
                    self.assertIs(self.reel(ctx), not stop)
                    self.assertEqual(recover.call_count, int(not stop))
                self.assertEqual(ctx.events, BOTH)
