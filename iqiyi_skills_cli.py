#!/usr/bin/env python3
"""
爱奇艺 skills 命令行：play（按内容名 + 集数搜索并播放，最后横屏）。
依赖：mobile_agent、uiautomator_android（或 uiautomator_harmony）。
"""
import argparse
import json
import sys
from pathlib import Path
from typing import Any

_repo = Path(__file__).resolve().parent.parent
if str(_repo) not in sys.path:
    sys.path.insert(0, str(_repo))

from iqiyi_skills import (
    enter_fullscreen as iqiyi_enter_fullscreen,
    play as iqiyi_play,
    post_comment as iqiyi_post_comment,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="爱奇艺 skills：在爱奇艺 App 内搜索并播放指定内容的指定集数",
    )
    parser.add_argument("--json", action="store_true", help="输出完整 JSON")
    parser.add_argument("--device", "-d", default=None, help="设备：Android 序列号或 IP:port，省略则自动检测")
    sub = parser.add_subparsers(dest="command", required=True)

    p_play = sub.add_parser("play", help="搜索内容并播放指定集数，半屏页时进入全屏")
    p_play.add_argument("content_name", help="剧名/节目名")
    p_play.add_argument("episode", type=int, help="第几集")
    sub.add_parser("enter-fullscreen", help="仅在当前为半屏播放页（half_play 特征）时点击全屏按钮")

    p_comment = sub.add_parser("post-comment", help="半屏播放页下点击「讨论」→ 左下角进入发布窗口 → 输入内容并发送")
    p_comment.add_argument("content", help="评论内容")

    args = parser.parse_args()
    use_json = args.json

    def out(obj: Any) -> None:
        if use_json:
            print(json.dumps(obj, ensure_ascii=False, indent=2))
        else:
            if isinstance(obj, dict) and "ok" in obj:
                if not obj.get("ok"):
                    print("error:", obj.get("error"), obj.get("detail", ""), file=sys.stderr)
                    return
                obj = obj.get("result")
            if obj is not None:
                print(json.dumps(obj, ensure_ascii=False, indent=2))
            else:
                print("ok")

    try:
        if args.command == "play":
            out(iqiyi_play(args.content_name, args.episode, device=args.device))
        elif args.command == "enter-fullscreen":
            out(iqiyi_enter_fullscreen(device=args.device))
        elif args.command == "post-comment":
            out(iqiyi_post_comment(args.content, device=args.device))
    except Exception as e:
        err = {"ok": False, "error": type(e).__name__, "detail": str(e)}
        if use_json:
            print(json.dumps(err, ensure_ascii=False, indent=2))
        else:
            print("error:", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
