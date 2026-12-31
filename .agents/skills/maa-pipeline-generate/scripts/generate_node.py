"""Generate an OCR node from one local frame or a measured box, without modifying resources."""

import argparse
from pathlib import Path

from project_paths import RESOURCE, add_screen_args, compute_roi, emit, get_screen_size, ocr_node, parse_box


def recognize(path: Path, text: str, args: argparse.Namespace) -> tuple[tuple[int, int, int, int], tuple[int, int]]:
    import ctypes

    from maa.buffer import ImageBuffer
    from maa.controller import CustomController
    from maa.define import LoggingLevelEnum, MaaBool, MaaImageBufferHandle, MaaSize
    from maa.library import Library
    from maa.pipeline import JOCR
    from maa.resource import Resource
    from maa.tasker import Tasker

    if not path.is_file():
        raise ValueError("--image 必须是单个本地图片文件")
    Tasker.set_stdout_level(LoggingLevelEnum.Off)
    # The release wheel omits MaaDbgControlUnit. Decode with the bundled native codec.
    buffer = ImageBuffer()
    decode = Library.framework().MaaImageBufferSetEncoded
    decode.argtypes = [MaaImageBufferHandle, ctypes.c_void_p, MaaSize]
    decode.restype = MaaBool
    encoded = path.read_bytes()
    if not encoded or not decode(buffer._handle, encoded, len(encoded)):
        raise ValueError("本地图片解码失败")

    class FrameController(CustomController):
        def connect(self) -> bool:
            return True

        def request_uuid(self) -> str:
            return "offline-frame"

        def screencap(self):
            return buffer.get()

    controller = FrameController()
    resource = Resource()
    tasker = Tasker()
    if not controller.post_connection().wait().succeeded or not resource.post_bundle(RESOURCE).wait().succeeded:
        raise RuntimeError("无法加载图片或项目本地资源")
    if not tasker.bind(resource, controller):
        raise RuntimeError("离线控制器绑定失败")
    image = controller.post_screencap().wait().get()
    if image is None or not image.size:
        raise RuntimeError("未能读取识别帧")
    size = get_screen_size(args, (image.shape[1], image.shape[0]))
    result = tasker.post_recognition("OCR", JOCR(), image).wait().get()
    if not result or not result.nodes or not result.nodes[0].recognition:
        raise RuntimeError("OCR 调用失败，检查项目本地模型")
    matches = [item.box for item in result.nodes[0].recognition.all_results if text in item.text]
    if len(matches) != 1:
        raise ValueError(f"找到 {len(matches)} 个目标，请核实原图后使用 --box")
    x, y, w, h = matches[0]
    return (x, y, w, h), size


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target_text")
    parser.add_argument("node_name")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--box", type=parse_box)
    source.add_argument("--image", type=Path)
    parser.add_argument("--action", choices=("DoNothing", "Click", "LongPress"), default="DoNothing")
    parser.add_argument("--expand", type=int, default=20)
    add_screen_args(parser)
    args = parser.parse_args()
    if not args.node_name.strip() or not args.target_text.strip():
        parser.error("节点名和目标文字不能为空")
    try:
        if args.image:
            box, size = recognize(args.image, args.target_text, args)
        else:
            box, size = args.box, get_screen_size(args)
        roi = compute_roi(box, args.expand, *size)
        emit({args.node_name: ocr_node(args.target_text, roi, args.action)})
    except (ValueError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
