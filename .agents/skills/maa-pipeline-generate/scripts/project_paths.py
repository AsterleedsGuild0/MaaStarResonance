"""Shared coordinate contract for the offline Pipeline generators."""

import argparse
import json
import os
import re
import sys
from pathlib import Path

RESOURCE = Path(__file__).resolve().parents[4] / "assets/resource/base"


def parse_box(value: str) -> tuple[int, int, int, int]:
    x, y, width, height = map(int, value.split(","))
    return x, y, width, height


def add_screen_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--screen-width", type=int)
    parser.add_argument("--screen-height", type=int)


def get_screen_size(args: argparse.Namespace, frame: tuple[int, int] | None = None) -> tuple[int, int]:
    width, height = args.screen_width, args.screen_height
    if width is None and height is None:
        if "SCREEN_SIZE" in os.environ:
            width, height = os.environ["SCREEN_SIZE"].lower().split("x")
        else:
            width, height = os.getenv("SCREEN_WIDTH"), os.getenv("SCREEN_HEIGHT")
    if width is None and height is None and frame is not None:
        return frame
    if width is None or height is None or min(int(width), int(height)) <= 0:
        raise ValueError("请提供同一坐标空间的完整正整数宽高，或设置 SCREEN_SIZE=宽x高")
    size = int(width), int(height)
    if frame is not None and size != frame:
        raise ValueError(f"指定尺寸 {size} 与识别帧 {frame} 不一致")
    return size


def compute_roi(box: tuple[int, int, int, int], expand: int, screen_w: int, screen_h: int) -> list[int]:
    x, y, w, h = box
    if min(x, y, expand) < 0 or min(w, h) <= 0 or x + w > screen_w or y + h > screen_h:
        raise ValueError("原始框必须在画面内且面积为正，扩边不能为负")
    left, top = max(0, x - expand), max(0, y - expand)
    right, bottom = min(screen_w, x + w + expand), min(screen_h, y + h + expand)
    return [left, top, right - left, bottom - top]


def ocr_node(text: str, roi: list[int], action: str = "DoNothing") -> dict:
    if not text.strip():
        raise ValueError("目标文字不能为空")
    return {"recognition": "OCR", "expected": [re.escape(text)], "roi": roi, "action": action}


def emit(nodes: dict) -> None:
    sys.stdout.buffer.write((json.dumps(nodes, ensure_ascii=False, indent=4) + "\n").encode("utf-8"))
