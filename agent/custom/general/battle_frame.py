import time
from collections.abc import Iterator
from enum import Enum, auto

import numpy
from maa.context import Context, RecognitionDetail
from maa.define import OCRResult, Rect


class ReviveState(Enum):
    ALIVE = auto()
    WAITING = auto()
    CLICKED = auto()


class BattleError(Exception):
    pass


class BattleFrame:
    """同一轮复用截图，点击后由调用方切到下一帧。"""

    def __init__(self, context: Context, image: numpy.ndarray):
        self.context = context
        self.image = image

    def _recognize(self, node: str, roi: Rect | None = None) -> RecognitionDetail:
        override = {node: {"recognition": {"param": {"roi": list(roi)}}}} if roi is not None else None
        result = self.context.run_recognition(node, self.image, pipeline_override=override)
        if result is None:
            raise BattleError(f"无法执行识别：{node}")
        return result

    def _click(self, node: str, box: Rect | None) -> None:
        if self.context.tasker.stopping:
            raise BattleError("任务已停止")
        if box is None:
            raise BattleError(f"缺少点击位置：{node}")
        action = self.context.run_action(node, box)
        if not action or not action.success:
            raise BattleError(f"点击失败：{node}")

    def match(self, node: str, *, click: bool = False) -> bool:
        result = self._recognize(node)
        if result.hit and click:
            self._click(node, result.box)
        return result.hit

    def _click_center(self, node: str, box: Rect) -> None:
        x, y, width, height = box
        self._click(node, Rect(x + width // 2, y + height // 2, 1, 1))

    def in_instance(self) -> bool:
        return self.match("图片识别副本退出按钮") or self.match("组队副本退出图标")

    def confirm(self, *, allow_ocr: bool, click: bool = True) -> bool:
        return self.match("组队副本确认", click=click) or (
            allow_ocr and self.match("组队副本确认文字", click=click)
        )

    def confirm_if_still_visible(self, *, allow_ocr: bool) -> bool:
        """队长可能临时取消，首次发现确认框后只点击新截图中仍存在的按钮。"""
        time.sleep(0.5)
        if self.context.tasker.stopping:
            raise BattleError("任务已停止")
        return capture_battle_frame(self.context).confirm(allow_ocr=allow_ocr)

    def click_leave(self) -> bool:
        return self.match("点击离开副本按钮", click=True) or self.match("组队副本离开文字", click=True)

    def click_next(self) -> bool:
        return self.match("点击战斗胜利的下一步按钮", click=True) or self.match("组队副本下一步文字", click=True)

    def revive(self) -> ReviveState:
        if self.match("组队副本复活加载中"):
            return ReviveState.WAITING
        icon = self._recognize("组队副本原地复活图标")
        if icon.hit and icon.box is not None:
            # 灰色冷却图标也能匹配模板；取色只判断可用性，点击仍以完整图标为准。
            if not self._recognize("组队副本复活可用", icon.box).hit:
                return ReviveState.WAITING
            self._click_center("组队副本复活可用", icon.box)
            return ReviveState.CLICKED

        label = self._recognize("组队副本原地复活")
        if label.hit:
            # “(9)原地复活”等带倒计时的文字不能触发点击。
            if not isinstance(label.best_result, OCRResult) or label.best_result.text.strip() != "原地复活":
                return ReviveState.WAITING
            self._click_center("组队副本原地复活", label.best_result.box)
            return ReviveState.CLICKED
        if self.match("点击就近复活按钮", click=True):
            return ReviveState.CLICKED
        return ReviveState.ALIVE


class CutsceneSkipper:
    """每个任务独立计时，点击后由调用方结束本轮，避免继续操作旧画面。"""

    def __init__(self):
        self.next_check = 0.0
        self.enabled: bool | None = None

    def skip(self, frame: BattleFrame, now: float) -> bool:
        if self.enabled is None:
            node = frame.context.get_node_data("组队副本跳过动画")
            self.enabled = bool(node and node.get("enabled", True))
        if not self.enabled or now < self.next_check:
            return False
        self.next_check = now + 2
        return frame.match("组队副本跳过动画", click=True)


def capture_battle_frame(context: Context) -> BattleFrame:
    capture = context.tasker.controller.post_screencap().wait()
    image = capture.get() if capture.succeeded else None
    if image is None or not image.size:
        raise BattleError("截图失败")
    return BattleFrame(context, image)


def battle_frames(context: Context) -> Iterator[BattleFrame]:
    next_wake_check = 0.0
    while not context.tasker.stopping:
        start = time.monotonic()
        frame = capture_battle_frame(context)
        if start < next_wake_check:
            yield frame
        elif not frame.match("从省电模式唤醒", click=True):
            next_wake_check = start + 5
            yield frame
        remaining = start + 1 - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)


def run_battle_task(context: Context, entry: str) -> None:
    if context.tasker.stopping:
        raise BattleError("任务已停止")
    task = context.run_task(entry)
    if not task or not task.status.succeeded:
        raise BattleError(f"执行失败：{entry}")
