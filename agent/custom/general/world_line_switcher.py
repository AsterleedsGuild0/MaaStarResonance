import time

from maa.agent.agent_server import AgentServer
from maa.context import Context, RecognitionDetail
from maa.custom_action import CustomAction

from agent.attach.common_attach import get_area_change_timeout, get_world_line_id_list
from agent.constant.key_event import ANDROID_KEY_EVENT_DATA
from agent.custom.general.power_saving_mode import default_exit_power_save
from agent.logger import logger
from agent.utils.param_utils import CustomActionParamError


# 切换分线
@AgentServer.custom_action("SwitchLine")
class SwitchLineAction(CustomAction):
    def run(
        self,
        context: Context,
        _,
    ) -> bool:
        line_list = get_world_line_id_list(context)
        return switch_line(context, line_list)


def wait_line_delay(context: Context, seconds: float) -> bool:
    """等待切线操作生效，收到停止请求则提前返回 False。"""
    tasker = context.tasker
    deadline = time.monotonic() + seconds
    while not tasker.stopping:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return True
        time.sleep(min(0.1, remaining))
    return False


def _recognize_main_page(context: Context) -> RecognitionDetail | None:
    img = context.tasker.controller.post_screencap().wait().get()
    if context.tasker.stopping:
        return None
    return context.run_recognition("图片识别是否在主页面", img)


def switch_line(context: Context, line_list: list[str]) -> bool:
    """
    尝试根据列表切换分线，直到成功或列表为空

    Args:
        context: 控制器上下文
        line_list: 备选分线列表

    Returns: 是否完成

    """
    if not line_list:
        logger.error("分线列表不能为空！")
        return False

    try:
        area_change_timeout = get_area_change_timeout(context)
    except CustomActionParamError as exc:
        logger.error(f"切换分线失败：{exc}")
        return False

    default_exit_power_save(context)

    for line_str in line_list:
        if context.tasker.stopping:
            return False
        # 按 P 键打开分线列表
        context.tasker.controller.post_click_key(ANDROID_KEY_EVENT_DATA["KEYCODE_P"]).wait()
        if not wait_line_delay(context, 3):
            return False
        # 点击右下角输入框
        context.tasker.controller.post_click(989, 672).wait()
        if not wait_line_delay(context, 3):
            return False
        # 输入分线名称
        context.run_action(
            "输入聊天框内容",
            pipeline_override={"输入聊天框内容": {"action": {"type": "InputText", "param": {"input_text": line_str}}}},
        )
        if not wait_line_delay(context, 3):
            return False
        # 点击确定按钮
        context.tasker.controller.post_click(1217, 668).wait()
        if not wait_line_delay(context, 3):
            return False
        # 点击前往分线
        context.tasker.controller.post_click(1189, 674).wait()
        if not wait_line_delay(context, 3):
            return False
        # 不再显示主页面，开始等待场景切换；否则尝试下一条分线。
        detail = _recognize_main_page(context)
        if detail and not detail.hit:
            break
    else:
        if context.tasker.stopping:
            return False
        logger.error("分线列表中所有分线均切换失败！")
        # 切换失败了需要再按一下 P 返回
        context.tasker.controller.post_click_key(ANDROID_KEY_EVENT_DATA["KEYCODE_P"]).wait()
        wait_line_delay(context, 1)
        return False

    # 等待场景切换完成
    start_time = time.monotonic()
    elapsed_time = 0
    while elapsed_time <= area_change_timeout:
        if context.tasker.stopping:
            return False
        elapsed_time = time.monotonic() - start_time
        detail = _recognize_main_page(context)
        if context.tasker.stopping:
            return False
        if detail and detail.hit:
            logger.info("检测到已经成功切换场景，分线切换已完成！")
            return True
        if not wait_line_delay(context, 2):
            return False

    # 超时场景未切换完成
    logger.error("切换场景超时，未检测到主页面，请检查应用状态！")
    return False
