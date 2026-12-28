import time
from enum import Enum

from maa.agent.agent_server import AgentServer
from maa.context import Context
from maa.custom_action import CustomAction

from agent.attach.common_attach import get_area_change_timeout
from agent.custom.general.battle_frame import BattleError, BattleFrame, CutsceneSkipper, battle_frames, run_battle_task
from agent.custom.general.combat import CombatController
from agent.custom.general.power_saving_mode import exit_power_saving_mode
from agent.logger import logger
from agent.utils.param_utils import CustomActionParam, CustomActionParamError


_IDLE_TIMEOUT = 3 * 24 * 3600
_CONFIRM_TIMEOUT = 300
_SETTLE_TIMEOUT = 20


class _Phase(Enum):
    IDLE = "等待邀请或副本确认"
    JOINED = "已接受邀请，等待队长发起副本"
    LOADING = "等待进入副本"
    FIGHTING = "副本战斗中"
    SETTLING = "等待离开副本"
    LEAVING = "等待返回主界面"


class _TeamBattle:
    def __init__(self, context: Context, first_wait: int, rotate_interval: int):
        self.switch_timeout = get_area_change_timeout(context)
        self.rotate_interval = rotate_interval
        self.cutscene = CutsceneSkipper()
        self.enter(_Phase.IDLE, first_wait)

    def enter(self, phase: _Phase, timeout: int) -> None:
        self.phase = phase
        now = time.monotonic()
        self.deadline = now + timeout
        self.main_since: float | None = None
        self.team_seen = False
        self.confirm_visible = phase == _Phase.LOADING
        self.combat = (
            CombatController(now, auto_attack=True, dash=True, rotate_interval=self.rotate_interval)
            if phase == _Phase.FIGHTING
            else None
        )
        logger.info(f"协助组队：{phase.value}")

    def back_on_main(self, frame: BattleFrame, now: float) -> bool:
        if not frame.match("图片识别是否在主页面"):
            self.main_since = None
            return False
        if self.main_since is None:
            self.main_since = now
        return now - self.main_since >= 2 or now >= self.deadline

    def lobby(self, frame: BattleFrame, now: float) -> None:
        allow_ocr = self.phase != _Phase.IDLE
        if frame.match("同意申请与邀请入队", click=True):
            self.enter(_Phase.JOINED, _CONFIRM_TIMEOUT)
        elif frame.confirm(allow_ocr=allow_ocr, click=False):
            if frame.confirm_if_still_visible(allow_ocr=allow_ocr):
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
                run_battle_task(frame.context, "退出队伍")
                self.enter(_Phase.IDLE, _IDLE_TIMEOUT)
            elif frame.match("当前在五人队伍中"):
                self.team_seen = True
                self.main_since = None
            elif self.team_seen and self.back_on_main(frame, now):
                self.enter(_Phase.IDLE, _IDLE_TIMEOUT)

    def settlement(self, frame: BattleFrame) -> bool:
        if frame.click_leave():
            self.enter(_Phase.LEAVING, self.switch_timeout)
        elif self.phase == _Phase.SETTLING:
            if frame.match("图片识别是否在主页面"):
                self.enter(_Phase.IDLE, _IDLE_TIMEOUT)
            else:
                frame.revive()
        elif frame.click_next():
            self.enter(_Phase.SETTLING, _SETTLE_TIMEOUT)
        else:
            return False
        return True

    def loading(self, frame: BattleFrame, now: float) -> None:
        if frame.in_instance():
            self.enter(_Phase.FIGHTING, self.switch_timeout)
            return
        # 上次确认框消失后才接受新确认，避免动画期间重复点击、刷新超时。
        if self.confirm_visible:
            self.confirm_visible = frame.confirm(allow_ocr=True, click=False)
            if self.confirm_visible:
                return
        elif frame.confirm(allow_ocr=True, click=False):
            if frame.confirm_if_still_visible(allow_ocr=True):
                self.enter(_Phase.LOADING, self.switch_timeout)
            return
        if frame.match("同意申请与邀请入队", click=True):
            self.enter(_Phase.JOINED, _CONFIRM_TIMEOUT)
        elif self.back_on_main(frame, now):
            logger.info("进本取消或已离队，返回待命")
            self.enter(_Phase.IDLE, _IDLE_TIMEOUT)

    def tick(self, frame: BattleFrame) -> None:
        now = time.monotonic()
        if self.phase in (_Phase.IDLE, _Phase.JOINED, _Phase.LEAVING):
            self.lobby(frame, now)
        elif self.phase in (_Phase.LOADING, _Phase.FIGHTING) and self.cutscene.skip(frame, now):
            self.main_since = None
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
            raise BattleError(f"{self.phase.value}超时")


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
            for frame in battle_frames(context):
                battle.tick(frame)
        except (CustomActionParamError, BattleError) as exc:
            if not context.tasker.stopping:
                logger.error(f"协助组队战斗失败：{exc}")
        return False
