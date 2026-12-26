import time
from enum import Enum

from maa.agent.agent_server import AgentServer
from maa.context import Context
from maa.custom_action import CustomAction

from agent.attach.battle_attach import get_unstable_space_type, get_use_auto_attack
from agent.attach.common_attach import get_area_change_timeout
from agent.custom.general.battle_frame import BattleError, battle_frames, capture_battle_frame
from agent.custom.general.combat import CombatController
from agent.logger import logger
from agent.utils.param_utils import CustomActionParam, CustomActionParamError


class _Phase(Enum):
    WAITING = "等待队长发起挑战"
    LOADING = "等待进入副本"
    FIGHTING = "等待战斗结束"
    SETTLING = "等待离开按钮"
    LEAVING = "等待返回主界面或下一轮确认"


def _confirm_if_still_visible(context: Context) -> bool:
    """队长可能临时取消，首次发现确认框后只点击新截图中仍存在的按钮。"""
    time.sleep(0.5)
    if context.tasker.stopping:
        raise BattleError("任务已停止")
    return capture_battle_frame(context).confirm(allow_ocr=True)


def _assist_member(context: Context, limit: int, auto_attack: bool) -> bool:
    switch_timeout = get_area_change_timeout(context)
    completed = 0
    phase = _Phase.WAITING
    deadline = 0.0
    combat: CombatController | None = None
    confirm_visible = False
    main_since = None
    logger.info(f"不稳定空间：等待队长发起挑战，目标次数：{limit or '无限'}")

    for frame in battle_frames(context):
        now = time.monotonic()
        if phase == _Phase.LEAVING:
            # 离开按钮点击成功不代表已经退出。达到上限时不能再点下一局确认。
            last_round = limit > 0 and completed + 1 >= limit
            next_round = frame.confirm(allow_ocr=True, click=False)
            if not next_round and not frame.match("图片识别是否在主页面"):
                if now >= deadline:
                    raise BattleError(f"{phase.value}超时")
                continue
            completed += 1
            logger.info(f"不稳定空间已完成 {completed} 次")
            if last_round:
                return True
            confirm_visible = next_round and _confirm_if_still_visible(context)
            phase = _Phase.LOADING if confirm_visible else _Phase.WAITING
            deadline = time.monotonic() + switch_timeout
            main_since = None
            continue

        if phase == _Phase.WAITING and frame.confirm(allow_ocr=True, click=False):
            if _confirm_if_still_visible(context):
                phase = _Phase.LOADING
                confirm_visible = True
                deadline = time.monotonic() + switch_timeout
                main_since = None
            continue

        in_instance = frame.in_instance()
        if phase == _Phase.WAITING and not in_instance:
            continue

        # 慢加载可能跳过战斗画面，直接出现下一步或离开按钮。
        if frame.click_leave():
            phase = _Phase.LEAVING
            deadline = now + switch_timeout
            continue
        if phase == _Phase.SETTLING:
            if now >= deadline:
                raise BattleError(f"{phase.value}超时")
            continue
        if frame.click_next():
            phase = _Phase.SETTLING
            deadline = now + 20
            continue

        if phase == _Phase.LOADING and not in_instance:
            # 旧确认框消失后才允许再次点击；残留弹窗不能无限刷新超时。
            visible = frame.confirm(allow_ocr=True, click=False)
            if visible and not confirm_visible:
                if not _confirm_if_still_visible(context):
                    continue
                deadline = time.monotonic() + switch_timeout
            confirm_visible = visible
            if visible:
                main_since = None
                if now >= deadline:
                    raise BattleError(f"{phase.value}超时")
                continue

        if in_instance and phase != _Phase.FIGHTING:
            phase = _Phase.FIGHTING
            combat = CombatController(now, auto_attack=auto_attack)
            logger.info("已进入不稳定空间，等待战斗结束")

        if phase == _Phase.FIGHTING and combat is not None:
            if in_instance:
                deadline = now + switch_timeout
                main_since = None
            if combat.reviving(frame, now):
                main_since = None
                continue
            if in_instance:
                combat.tick(frame, now)
                continue

        # 取消进本或中途离队不计次数；不能把短暂隐藏副本 UI 当成退出。
        if frame.match("图片识别是否在主页面"):
            if main_since is None:
                main_since = now
            if now - main_since >= 2 or now >= deadline:
                logger.info("已返回主界面，本轮未结算，继续等待队长发起挑战")
                phase = _Phase.WAITING
                continue
        else:
            main_since = None
        if now >= deadline:
            raise BattleError(f"{phase.value}超时")
    return False


@AgentServer.custom_action("UnstableSpacePoint")
class UnstableSpacePointAction(CustomAction):
    def run(self, context: Context, argv: CustomAction.RunArg) -> bool:
        if get_unstable_space_type(context) != "组队匹配游戏（队员）":
            logger.error("S5 不稳定空间暂仅支持组队匹配游戏（队员），请检查队伍类型")
            return False
        try:
            params = CustomActionParam(argv.custom_action_param)
            limit = params.data.get("max_game_count")
            if isinstance(limit, str) and limit.isdecimal():
                limit = int(limit)
            if type(limit) is not int or limit < 0:
                raise CustomActionParamError("挑战次数必须是非负整数，0 表示无限次")
            return _assist_member(context, limit, get_use_auto_attack(context))
        except (CustomActionParamError, BattleError) as exc:
            if not context.tasker.stopping:
                logger.error(f"不稳定空间挑战失败：{exc}")
            return False
