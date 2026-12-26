import time

from agent.custom.general.battle_frame import BattleError, BattleFrame, ReviveState, run_battle_task
from agent.custom.general.move_battle import attack_rotate_view
from agent.logger import logger


_REVIVE_TIMEOUT = 35  # 30 秒冷却，预留按钮加载时间
_MAX_ROTATION_FAILURES = 3


class CombatController:
    """每次进本创建，复活不重置开局动作。"""

    def __init__(self, now: float, *, auto_attack: bool, dash: bool = False, rotate_interval: int = 0):
        self.auto_attack = auto_attack
        self.dash = dash
        self.rotate_interval = rotate_interval
        self.combo_checks = 0
        self.next_combo = now + 2
        self.next_rotation = 0.0
        self.rotation_failures = 0
        self.next_revive = 0.0
        self.revive_since: float | None = None

    def reviving(self, frame: BattleFrame, now: float) -> bool:
        # 平时每两秒检查；冷却中逐帧检查，准备操作前也要确认未倒地。
        combo_due = self.auto_attack and now >= self.next_combo
        rotation_due = self.combo_checks == 2 and self.rotate_interval > 0 and now >= self.next_rotation
        if self.revive_since is None and now < self.next_revive and not combo_due and not rotation_due:
            return False
        result = frame.revive()
        if result == ReviveState.WAITING:
            if self.revive_since is None:
                self.revive_since = now
            elif now - self.revive_since >= _REVIVE_TIMEOUT:
                raise BattleError("等待复活超时")
            return True
        self.revive_since = None
        if result == ReviveState.CLICKED:
            logger.info("已点击复活，等待恢复战斗")
            return True
        self.next_revive = now + 2
        return False

    def tick(self, frame: BattleFrame, now: float) -> None:
        if not self.auto_attack:
            return
        context = frame.context
        if self.combo_checks < 2:
            if now < self.next_combo:
                return
            self.combo_checks += 1
            try:
                run_battle_task(context, "打开一键连招")
            except BattleError:
                if self.combo_checks == 2 or context.tasker.stopping:
                    raise
                logger.warning("首次开启一键连招失败，等待技能栏加载后重试")
            if self.combo_checks == 1:
                self.next_combo = time.monotonic() + 2
            else:
                if self.dash:
                    run_battle_task(context, "E-冲刺")
                self.next_rotation = time.monotonic() + self.rotate_interval
                self.next_combo = time.monotonic() + 8
            return

        if now >= self.next_combo:
            self.next_combo = now + 8
            # 不能根据“未识别到开启”反推关闭，否则可能误关连招。
            if frame.match("功能页展示状态") and frame.match("一键连招关闭状态"):
                run_battle_task(context, "点击一键连招按钮")
                return

        if not self.rotate_interval or now < self.next_rotation:
            return
        self.next_rotation = now + self.rotate_interval
        if attack_rotate_view(context, rotate_times=1, interval=0):
            self.rotation_failures = 0
        elif context.tasker.stopping:
            raise BattleError("任务已停止")
        else:
            self.rotation_failures += 1
            if self.rotation_failures >= _MAX_ROTATION_FAILURES:
                raise BattleError(f"连续 {self.rotation_failures} 次旋转战斗视角失败")
            logger.warning(f"旋转视角失败（连续 {self.rotation_failures} 次），下一周期重试")
