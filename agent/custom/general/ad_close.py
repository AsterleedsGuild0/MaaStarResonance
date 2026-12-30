import time
from enum import Enum, auto

import numpy
from maa.agent.agent_server import AgentServer
from maa.context import Context
from maa.custom_action import CustomAction

from agent.logger import logger


# 关闭所有广告
@AgentServer.custom_action("CloseAd")
class CloseAdAction(CustomAction):
    def run(
        self,
        context: Context,
        _,
    ) -> bool:
        return close_ad(context)


class AdResult(Enum):
    ABSENT = auto()
    CLICKED = auto()
    FAILED = auto()


def capture_frame(context: Context) -> numpy.ndarray | None:
    if context.tasker.stopping:
        return None
    job = context.tasker.controller.post_screencap().wait()
    img = job.get() if job.succeeded else None
    if img is None or not img.size:
        logger.error("截图失败，无法判断当前界面")
        return None
    return img


def click_button(context: Context, x: int, y: int) -> bool:
    if context.tasker.stopping:
        return False
    if not context.tasker.controller.post_click(x, y).wait().succeeded:
        logger.error(f"点击 ({x}, {y}) 失败")
        return False
    return not context.tasker.stopping


class _Ad(Enum):
    ABSENT = auto()
    WELCOME = auto()
    REGULAR = auto()


def _detect_ad(context: Context, img: numpy.ndarray) -> _Ad | None:
    if context.tasker.stopping:
        return None
    welcome = context.run_recognition("检测欢迎回归标题", img)
    if welcome is None:
        logger.error("无法检测欢迎回归标题")
        return None
    if welcome.hit:
        # 回归活动没有“不再弹出”，仅在标题与右上角 X 同时出现时点击。
        cross = context.run_recognition("检测欢迎回归关闭按钮", img)
        if cross is None or not cross.hit:
            logger.error("检测到欢迎回归弹窗，但未找到关闭按钮")
            return None
        return _Ad.WELCOME

    checkbox = context.run_recognition("检测今日不再弹出按钮", img)
    if checkbox is None:
        logger.error("无法检测今日不再弹出按钮")
        return None
    return _Ad.REGULAR if checkbox.hit else _Ad.ABSENT


def dismiss_ad(context: Context, img: numpy.ndarray, attempts: int) -> AdResult:
    """每次只处理一种弹窗；点击后由调用方重新截图确认。"""
    ad = _detect_ad(context, img)
    if ad is None or context.tasker.stopping:
        return AdResult.FAILED
    if ad == _Ad.ABSENT:
        return AdResult.ABSENT
    if attempts >= 5:
        logger.error("多次关闭后仍检测到广告弹窗")
        return AdResult.FAILED

    if ad == _Ad.WELCOME:
        logger.info("尝试关闭欢迎回归弹窗")
        target = (1063, 155)
    else:
        if not click_button(context, 263, 609):
            return AdResult.FAILED
        time.sleep(1)
        current = capture_frame(context)
        if current is None:
            return AdResult.FAILED
        after = _detect_ad(context, current)
        if after is None or context.tasker.stopping:
            return AdResult.FAILED
        if after != _Ad.REGULAR:
            # 勾选后画面已切换，不再点击原广告的关闭位置。
            return AdResult.CLICKED
        logger.info("尝试关闭广告弹窗")
        target = (1061, 157)
    return AdResult.CLICKED if click_button(context, *target) else AdResult.FAILED


def close_ad(context: Context) -> bool:
    """等待广告出现，逐个关闭并在新截图上确认。"""
    attempts = 0
    while not context.tasker.stopping:
        time.sleep(5)
        img = capture_frame(context)
        if img is None:
            return False
        result = dismiss_ad(context, img, attempts)
        if result != AdResult.CLICKED:
            return result == AdResult.ABSENT
        attempts += 1
    return False
