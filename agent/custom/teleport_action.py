import time

import numpy
from maa.agent.agent_server import AgentServer
from maa.context import Context, RecognitionDetail, Rect
from maa.custom_action import CustomAction
from rapidfuzz import fuzz

from agent.attach.common_attach import (
    get_area_change_timeout,
    get_dest_navi_map,
    get_dest_navigate_point,
    get_dest_tele_map,
    get_dest_tele_point,
)
from agent.constant.key_event import ANDROID_KEY_EVENT_DATA
from agent.constant.map_point import MAP_POINT_DATA, NAVIGATE_DATA
from agent.custom.general.power_saving_mode import exit_power_saving_mode
from agent.logger import logger
from agent.utils.param_utils import CustomActionParamError


@AgentServer.custom_action("TeleportPoint")
class TeleportPointAction(CustomAction):
    @exit_power_saving_mode()
    def run(
        self,
        context: Context,
        _,
    ) -> bool:
        dest_map = get_dest_tele_map(context)
        dest_tele_point = get_dest_tele_point(context)
        logger.info(f"目的地图: {dest_map}, 目的传送点: {dest_tele_point}")
        if not dest_map or not dest_tele_point:
            logger.error("目的地图或目的传送点参数不能为空！")
            return False
        return teleport_or_navigate(context, dest_map, dest_tele_point, "传送", MAP_POINT_DATA)


@AgentServer.custom_action("NavigatePoint")
class NavigatePointAction(CustomAction):
    @exit_power_saving_mode()
    def run(
        self,
        context: Context,
        _,
    ) -> bool:
        dest_map = get_dest_navi_map(context)
        dest_navigate_point = get_dest_navigate_point(context)
        logger.info(f"目的地图: {dest_map}, 目的导航点: {dest_navigate_point}")
        if not dest_map or not dest_navigate_point:
            logger.error("目的地图或目的导航点参数不能为空！")
            return False
        return teleport_or_navigate(context, dest_map, dest_navigate_point, "导航", NAVIGATE_DATA)


def _select_floor(context: Context, floor: str) -> bool:
    """用完整的双层选择器定位，已在目标楼层时不点击。"""
    tasker = context.tasker
    controller = tasker.controller
    target = f"高原{floor}已选中"
    img = controller.post_screencap().wait().get()
    selected = context.run_recognition(target, img)
    if selected is None or tasker.stopping:
        return False
    if selected.hit:
        return True

    other = "高原深域已选中" if floor == "旷地" else "高原旷地已选中"
    current = context.run_recognition(other, img)
    if not current or not current.hit or not current.box or tasker.stopping:
        return False
    box = current.box
    y = box.y + (box.h // 4 if floor == "旷地" else box.h * 3 // 4)
    if not controller.post_click(box.x + box.w // 2, y).wait().succeeded:
        return False
    time.sleep(2)
    img = controller.post_screencap().wait().get()
    selected = context.run_recognition(target, img)
    return bool(selected and selected.hit and not tasker.stopping)


def _select_marker(context: Context, dest_map: str, marker: str) -> bool:
    """从地图标记列表选中赛季地点，不能在已失效的地图坐标上试点。"""
    tasker = context.tasker
    controller = tasker.controller
    img = controller.post_screencap().wait().get()
    location = context.run_recognition(
        "通用文字识别",
        img,
        pipeline_override={"通用文字识别": {"expected": dest_map, "roi": [74, 637, 237, 54]}},
    )
    if not location or not location.hit:
        return False
    # 列表是半透明的，展开后底下的地图名和入口仍可能同时命中。
    panel = context.run_recognition("地图标记列表标题", img)
    if not panel or panel.hit:
        return False
    entry = context.run_recognition("地图标记入口", img)
    if not entry or not entry.hit or not entry.box or tasker.stopping:
        return False
    box = entry.box
    if not controller.post_click(box.x + box.w // 2, box.y + box.h // 2).wait().succeeded:
        return False

    # “全部”每屏约九行，保留上下页重叠，避免漏掉截断的行。
    previous = None
    max_pages = 6
    for page in range(max_pages):
        time.sleep(1)
        if tasker.stopping:
            return False
        img = controller.post_screencap().wait().get()
        panel = context.run_recognition("地图标记列表标题", img)
        if not panel or not panel.hit:
            return False
        names = img[80:675:3, 238:405:3]
        if previous is not None and numpy.array_equal(previous, names):
            break
        result = context.run_recognition(
            "通用文字识别",
            img,
            pipeline_override={"通用文字识别": {"expected": marker, "roi": [235, 78, 174, 600]}},
        )
        if result is None or tasker.stopping:
            return False
        if result.hit and result.box:
            # 只点名称列，避开右边的收藏星号。
            box = result.box
            if not controller.post_click(box.x + box.w // 2, box.y + box.h // 2).wait().succeeded:
                return False
            time.sleep(1)
            return not tasker.stopping
        if page + 1 < max_pages:
            previous = names
            if not controller.post_swipe(320, 610, 320, 180, 1000).wait().succeeded:
                return False

    if not tasker.stopping:
        controller.post_click_key(ANDROID_KEY_EVENT_DATA["KEYCODE_M"]).wait()
    return False


def teleport_or_navigate(
    context: Context, dest_map: str | None, dest_point: str, type_str: str, point_data: dict
) -> bool:
    """
    传送 或者 导航

    Args:
        context: 控制器上下文
        dest_map: 目的地图 (不传会尝试根据 目的地点 去自动反查，查不到会返回：暂不支持的地图)
        dest_point: 目的地点
        type_str: 类型：传送 | 导航
        point_data: 地点数据MAP

    Returns:
        是否成功
    """
    # 0. 基本参数判断
    if not point_data:
        logger.error("地点数据缺失！")
        return False
    if dest_map is None and dest_point is not None:
        # 目的地点不为空，但目的地图为空：自动判断地图
        for map_name, locations in point_data.items():
            if dest_point in locations:
                dest_map = map_name
                break
    if dest_map is None or dest_map not in point_data:
        logger.error(f"暂不支持的地图：{dest_map}，可能是命名不同或暂未支持")
        return False
    if dest_point not in point_data[dest_map]:
        logger.error(f"暂不支持的{type_str}点：{dest_map}-{dest_point}，可能是命名不同或暂未支持")
        return False
    # 场景切换超时时间
    try:
        area_change_timeout = get_area_change_timeout(context)
    except CustomActionParamError as exc:
        logger.error(f"{type_str}失败：{exc}")
        return False

    # 1. 切换地图
    if context.tasker.stopping or not switch_map(context, dest_map):
        return False
    time.sleep(2)

    # 2. 先选择楼层；赛季地点仅从列表选择，其他地点仍使用地图坐标。
    xy = point_data[dest_map][dest_point]
    if "floor" in xy and not _select_floor(context, xy["floor"]):
        logger.error(f"未能确认 {dest_map} 的{xy['floor']}楼层，停止选点")
        return False
    if context.tasker.stopping:
        return False
    if "marker" in xy:
        if not _select_marker(context, dest_map, xy["marker"]):
            logger.error(f"无法在地图标记中确认 {dest_map} 的 {dest_point}，请检查当前赛季是否开放该地点")
            return False
    else:
        context.tasker.controller.post_click(xy["x"], xy["y"]).wait()
        time.sleep(2)

    # 3. 判断是否可以直接过去
    img = context.tasker.controller.post_screencap().wait().get()
    if "marker" in xy:
        detail = context.run_recognition(
            "通用文字识别",
            img,
            pipeline_override={"通用文字识别": {"expected": xy["title"], "roi": [866, 8, 346, 60]}},
        )
        if not detail or not detail.hit:
            logger.error(f"地图标记详情与 {dest_point} 不符，停止{type_str}")
            return False
    is_direct_tp = context.run_recognition(f"图片识别地点是否可以直接{type_str}", img)
    if not is_direct_tp or context.tasker.stopping:
        return False
    if not is_direct_tp.hit:
        if "marker" in xy:
            logger.error(f"{type_str}失败：所选地点没有{type_str}按钮")
            return False
        # 3.1 不能直接过去：继续选择地点
        logger.info("无法直接过去，可能是图标重合，继续选择")
        img = context.tasker.controller.post_screencap().wait().get()
        ocr_result: RecognitionDetail | None = context.run_recognition(
            "通用文字识别",
            img,
            pipeline_override={
                "通用文字识别": {
                    "expected": "[\\S\\s]+",
                    "roi": [853, 207, 348, 311],
                }
            },
        )
        if not ocr_result or not ocr_result.hit:
            logger.error("无法识别到地点名字")
            return False

        # 匹配图标名优先用别称
        alias = xy.get("alias", dest_point)
        # 重新用fuzzy匹配赋分 | 更安全更稳定，尤其是在背景可能变化的地图地点这里
        for item in ocr_result.all_results:
            score = fuzz.ratio(item.text, alias)  # type: ignore
            item.score = score  # type: ignore
        # 重新根据匹配分数排序
        sorted_items = sorted(
            ocr_result.all_results,
            key=lambda obj: obj.score,
            reverse=True,  # type: ignore
        )
        item = sorted_items[0]
        rect = Rect(*item.box)  # type: ignore
        logger.info(f"目的地点： {rect}, {item.text}")  # type: ignore
        point_x = int(rect.x + rect.w / 2)
        point_y = int(rect.y + rect.h / 2)
        # 选择地点
        context.tasker.controller.post_click(point_x, point_y).wait()
        time.sleep(2)
        # 再次判断是否可以直接过去
        img = context.tasker.controller.post_screencap().wait().get()
        is_direct_tp: RecognitionDetail | None = context.run_recognition(f"图片识别地点是否可以直接{type_str}", img)
        if not is_direct_tp or not is_direct_tp.hit:
            logger.error(f"{type_str}失败：无法找到{type_str}按钮")
            return False

    # 4. 点击按钮过去
    if context.tasker.stopping or not context.tasker.controller.post_click(1000, 650).wait().succeeded:
        return False
    logger.info(f"点击进行{type_str}至 [{dest_map}：{dest_point}] 等待{type_str}完成...")
    time.sleep(5)

    # 5. 再次识别是否已经打开地图：是就说明当前状态无法导航
    img = context.tasker.controller.post_screencap().wait().get()
    is_open_map: RecognitionDetail | None = context.run_recognition("图片识别是否已经打开地图", img)
    if is_open_map and is_open_map.hit:
        logger.error("检测到当前状态无法导航，请检查当前是否无法上载具！")
        return False

    # 6. 等待进入游戏主页面
    start_time = time.time()
    elapsed_time = 0
    while elapsed_time <= area_change_timeout and not context.tasker.stopping:
        elapsed_time = time.time() - start_time
        img: numpy.ndarray = context.tasker.controller.post_screencap().wait().get()
        area_change_result: RecognitionDetail | None = context.run_recognition("图片识别是否在主页面", img)
        if area_change_result and area_change_result.hit:
            del area_change_result, img
            logger.info("检测到已经成功切换场景，传送已完成，如果是导航请自行等待到达目的地点！")
            return True
        del area_change_result, img
        time.sleep(2)

    # 7. 超时未进入游戏主页面
    logger.error(f"{type_str}切换场景超时，未检测到主页面，请检查应用状态！")
    return False


# 切换地图
def switch_map(context: Context, dest_map: str) -> bool:
    # 1. 打开地图
    context.tasker.controller.post_click_key(ANDROID_KEY_EVENT_DATA["KEYCODE_M"]).wait()
    time.sleep(3)

    # 2. 是否已经打开地图了
    img = context.tasker.controller.post_screencap().wait().get()
    is_open_map: RecognitionDetail | None = context.run_recognition("图片识别是否已经打开地图", img)
    if not is_open_map or not is_open_map.hit:
        # 说明这里可能是游星岛
        if dest_map == "游星岛":
            logger.info("无法检测地图左下角标识，且目的地点是游星岛，您可能已经在该地图，将尝试直接传送或导航")
            return True
        else:
            logger.error("无法检测地图左下角标识，请检查是否在剧情中或游星岛传送其他地图！")
            return False

    # 3. 点击左下角按钮展开地图
    if context.tasker.stopping or not context.tasker.controller.post_click(150, 666).wait().succeeded:
        return False
    time.sleep(1)

    # 列表每屏七行。大幅滑动会跳过中间的地图，分段滑动并等惯性滚动结束。
    controller = context.tasker.controller
    max_pages = 5
    for page in range(max_pages):
        img = controller.post_screencap().wait().get()
        result = context.run_recognition(
            "通用文字识别",
            img,
            pipeline_override={"通用文字识别": {"expected": dest_map, "roi": [13, 288, 246, 341]}},
        )
        if result is None or context.tasker.stopping:
            return False
        if result.hit and result.box:
            box = result.box
            logger.info(f"目的地图：{dest_map}，位置：{box}")
            return controller.post_click(box.x + box.w // 2, box.y + box.h // 2).wait().succeeded
        if page + 1 < max_pages:
            if not controller.post_swipe(100, 590, 100, 392, 1300).wait().succeeded:
                return False
            time.sleep(1.5)
    logger.error(f"地图列表中未找到 {dest_map}，停止切换")
    return False
