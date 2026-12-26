import time
from collections.abc import Iterator
from enum import Enum, auto

import numpy
from maa.agent.agent_server import AgentServer
from maa.context import Context
from maa.custom_action import CustomAction

from agent.attach.common_attach import get_area_change_timeout
from agent.custom.general.move_battle import attack_rotate_view
from agent.custom.general.power_saving_mode import exit_power_saving_mode
from agent.logger import logger
from agent.utils.param_utils import CustomActionParam, CustomActionParamError


_IDLE_TIMEOUT = 3 * 24 * 3600
_CONFIRM_TIMEOUT = 300
_SETTLE_TIMEOUT = 20
_REVIVE_TIMEOUT = 35  # 30 秒冷却，预留按钮加载时间
_MAX_ROTATION_FAILURES = 3


class _Phase(Enum):
    IDLE = "等待邀请或副本确认"
    JOINED = "已接受邀请，等待队长发起副本"
    LOADING = "等待进入副本"
    FIGHTING = "副本战斗中"
    SETTLING = "等待离开副本"
    LEAVING = "等待返回主界面"


class _Revive(Enum):
    ALIVE = auto()
    WAITING = auto()
    CLICKED = auto()


class _BattleError(Exception):
    pass


class _Frame:
    """同一轮复用截图，点击后由调用方切到下一帧。"""

    def __init__(self, context: Context, image: numpy.ndarray):
        self.context = context
        self.image = image

    def match(self, node: str, *, click: bool = False) -> bool:
        result = self.context.run_recognition(node, self.image)
        if result is None:
            raise _BattleError(f"无法执行识别：{node}")
        if not result.hit:
            return False
        if click:
            if self.context.tasker.stopping:
                raise _BattleError("任务已停止")
            if result.box is None:
                raise _BattleError(f"缺少点击位置：{node}")
            action = self.context.run_action(node, result.box)
            if not action or not action.success:
                raise _BattleError(f"点击失败：{node}")
        return True

    def in_instance(self) -> bool:
        return self.match("图片识别副本退出按钮") or self.match("组队副本退出图标")

    def confirm(self, *, allow_ocr: bool, click: bool = True) -> bool:
        return self.match("组队副本确认", click=click) or (
            allow_ocr and self.match("组队副本确认文字", click=click)
        )

    def revive(self) -> _Revive:
        if self.match("组队副本复活加载中"):
            return _Revive.WAITING
        if self.match("组队副本原地复活图标"):
            if self.match("组队副本复活可用", click=True):
                return _Revive.CLICKED
            return _Revive.WAITING
        if self.match("组队副本原地复活", click=True) or self.match("点击就近复活按钮", click=True):
            return _Revive.CLICKED
        return _Revive.ALIVE


def _frames(context: Context) -> Iterator[_Frame]:
    next_wake_check = 0.0
    while not context.tasker.stopping:
        start = time.monotonic()
        capture = context.tasker.controller.post_screencap().wait()
        image = capture.get() if capture.succeeded else None
        if image is None or not image.size:
            raise _BattleError("截图失败")
        frame = _Frame(context, image)
        if start < next_wake_check:
            yield frame
        elif not frame.match("从省电模式唤醒", click=True):
            next_wake_check = start + 5
            yield frame
        remaining = start + 1 - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)


def _run_task(context: Context, entry: str) -> None:
    if context.tasker.stopping:
        raise _BattleError("任务已停止")
    task = context.run_task(entry)
    if not task or not task.status.succeeded:
        raise _BattleError(f"执行失败：{entry}")


class _Combat:
    """每次进本重新创建。复活不重置开局连招与冲刺。"""

    def __init__(self, now: float, rotate_interval: int):
        self.rotate_interval = rotate_interval
        self.combo_checks = 0
        self.next_combo = now + 2
        self.next_rotation = 0.0
        self.rotation_failures = 0
        self.next_revive = 0.0
        self.revive_since: float | None = None

    def reviving(self, frame: _Frame, now: float) -> bool:
        # 平时每两秒检查；准备操作前也要确认未倒地。
        rotation_due = self.combo_checks == 2 and self.rotate_interval > 0 and now >= self.next_rotation
        if self.revive_since is None and now < self.next_revive and now < self.next_combo and not rotation_due:
            return False
        result = frame.revive()
        if result == _Revive.WAITING:
            if self.revive_since is None:
                self.revive_since = now
            elif now - self.revive_since >= _REVIVE_TIMEOUT:
                raise _BattleError("等待复活超时")
            return True
        self.revive_since = None
        if result == _Revive.CLICKED:
            logger.info("已点击复活，等待恢复战斗")
            return True
        self.next_revive = now + 2
        return False

    def tick(self, frame: _Frame, now: float) -> None:
        context = frame.context
        if self.combo_checks < 2:
            if now >= self.next_combo:
                _run_task(context, "打开一键连招")
                self.combo_checks += 1
                self.next_combo = time.monotonic() + 2
                if self.combo_checks == 2:
                    _run_task(context, "E-冲刺")
                    self.next_rotation = time.monotonic() + self.rotate_interval
                    self.next_combo = time.monotonic() + 8
            return

        if now >= self.next_combo:
            self.next_combo = now + 8
            # 仅在功能页明确显示关闭时点击，不能根据“未识别到开启”反推。
            if frame.match("功能页展示状态") and frame.match("一键连招关闭状态"):
                _run_task(context, "点击一键连招按钮")
                return

        if not self.rotate_interval or now < self.next_rotation:
            return
        self.next_rotation = now + self.rotate_interval
        if attack_rotate_view(context, rotate_times=1, interval=0):
            self.rotation_failures = 0
        elif context.tasker.stopping:
            raise _BattleError("任务已停止")
        else:
            self.rotation_failures += 1
            if self.rotation_failures >= _MAX_ROTATION_FAILURES:
                raise _BattleError(f"连续 {self.rotation_failures} 次旋转战斗视角失败")
            logger.warning(f"旋转视角失败（连续 {self.rotation_failures} 次），下一周期重试")


class _TeamBattle:
    def __init__(self, context: Context, first_wait: int, rotate_interval: int):
        self.switch_timeout = get_area_change_timeout(context)
        self.rotate_interval = rotate_interval
        self.enter(_Phase.IDLE, first_wait)

    def enter(self, phase: _Phase, timeout: int) -> None:
        self.phase = phase
        now = time.monotonic()
        self.deadline = now + timeout
        self.main_since: float | None = None
        self.team_seen = False
        self.confirm_visible = phase == _Phase.LOADING
        self.combat = _Combat(now, self.rotate_interval) if phase == _Phase.FIGHTING else None
        logger.info(f"协助组队：{phase.value}")

    def back_on_main(self, frame: _Frame, now: float) -> bool:
        if not frame.match("图片识别是否在主页面"):
            self.main_since = None
            return False
        if self.main_since is None:
            self.main_since = now
        return now - self.main_since >= 2 or now >= self.deadline

    def lobby(self, frame: _Frame, now: float) -> None:
        if frame.match("同意申请与邀请入队", click=True):
            self.enter(_Phase.JOINED, _CONFIRM_TIMEOUT)
        elif frame.confirm(allow_ocr=self.phase != _Phase.IDLE):
            self.enter(_Phase.LOADING, self.switch_timeout)
        elif self.phase == _Phase.LEAVING:
            if frame.match("图片识别是否在主页面"):
                self.enter(_Phase.IDLE, _IDLE_TIMEOUT)
        elif frame.in_instance():
            if not self.settlement(frame):
                self.enter(_Phase.FIGHTING, self.switch_timeout)
        elif self.phase == _Phase.JOINED:
            if now >= self.deadline:
                # 公共退队流程也能识别已无队伍并关闭组队页。
                _run_task(frame.context, "退出队伍")
                self.enter(_Phase.IDLE, _IDLE_TIMEOUT)
            elif frame.match("当前在五人队伍中"):
                self.team_seen = True
                self.main_since = None
            elif self.team_seen and self.back_on_main(frame, now):
                self.enter(_Phase.IDLE, _IDLE_TIMEOUT)

    def settlement(self, frame: _Frame) -> bool:
        if frame.match("点击离开副本按钮", click=True) or frame.match("组队副本离开文字", click=True):
            self.enter(_Phase.LEAVING, self.switch_timeout)
        elif self.phase == _Phase.SETTLING:
            if frame.match("图片识别是否在主页面"):
                self.enter(_Phase.IDLE, _IDLE_TIMEOUT)
            else:
                frame.revive()
        elif frame.match("点击战斗胜利的下一步按钮", click=True) or frame.match("组队副本下一步文字", click=True):
            self.enter(_Phase.SETTLING, _SETTLE_TIMEOUT)
        else:
            return False
        return True

    def loading(self, frame: _Frame, now: float) -> None:
        if frame.in_instance():
            self.enter(_Phase.FIGHTING, self.switch_timeout)
            return
        # 上次确认框消失后才接受新确认，避免动画期间重复点击、刷新超时。
        if self.confirm_visible:
            self.confirm_visible = frame.confirm(allow_ocr=True, click=False)
            if self.confirm_visible:
                return
        elif frame.confirm(allow_ocr=True):
            self.enter(_Phase.LOADING, self.switch_timeout)
            return
        if frame.match("同意申请与邀请入队", click=True):
            self.enter(_Phase.JOINED, _CONFIRM_TIMEOUT)
        elif self.back_on_main(frame, now):
            logger.info("进本取消或已离队，返回待命")
            self.enter(_Phase.IDLE, _IDLE_TIMEOUT)

    def tick(self, frame: _Frame) -> None:
        now = time.monotonic()
        if self.phase in (_Phase.IDLE, _Phase.JOINED, _Phase.LEAVING):
            self.lobby(frame, now)
        elif not self.settlement(frame):
            if self.phase == _Phase.LOADING:
                self.loading(frame, now)
            elif self.combat is not None:
                if self.combat.reviving(frame, now):
                    self.main_since = None
                elif frame.in_instance():
                    self.deadline = now + self.switch_timeout
                    self.main_since = None
                    self.combat.tick(frame, now)
                elif self.back_on_main(frame, now):
                    self.enter(_Phase.IDLE, _IDLE_TIMEOUT)
        if now >= self.deadline:
            raise _BattleError(f"{self.phase.value}超时")


@AgentServer.custom_action("TeamBattle")
class TeamBattleAction(CustomAction):
    @exit_power_saving_mode()
    def run(self, context: Context, argv: CustomAction.RunArg) -> bool:
        try:
            params = CustomActionParam(argv.custom_action_param)
            # 共用此动作的开拓局委托未配置旋转，保持原行为。
            rotate_interval = params.data.get("rotate_interval", 0)
            if not isinstance(rotate_interval, int) or rotate_interval < 0:
                raise CustomActionParamError("视角旋转间隔必须是非负整数")
            battle = _TeamBattle(context, params.data.get("first_wait_seconds", _IDLE_TIMEOUT), rotate_interval)
            for frame in _frames(context):
                battle.tick(frame)
        except (CustomActionParamError, _BattleError) as exc:
            if not context.tasker.stopping:
                logger.error(f"协助组队战斗失败：{exc}")
        return False
