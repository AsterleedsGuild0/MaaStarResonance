"""Generate recognition-only ROI probes from an observed box."""

import argparse

from project_paths import add_screen_args, compute_roi, emit, get_screen_size, ocr_node, parse_box


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target_text")
    parser.add_argument("box", type=parse_box)
    parser.add_argument("expands", nargs="?", default="0,5,10,15,20,25,30,50,100")
    add_screen_args(parser)
    args = parser.parse_args()
    try:
        size = get_screen_size(args)
        nodes = {}
        for expand in map(int, args.expands.split(",")):
            roi = compute_roi(args.box, expand, *size)
            nodes[f"Sweep_{args.target_text}_e{expand}"] = ocr_node(args.target_text, roi)
        emit(nodes)
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
