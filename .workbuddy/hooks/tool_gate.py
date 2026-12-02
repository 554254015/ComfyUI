"""PreToolUse 闸门：按 blocked_tools.json 拦截指定工具。退出码 2 = 阻止。"""
import json
import sys
from pathlib import Path

RULES = Path(__file__).with_name("blocked_tools.json")


def main():
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        sys.exit(0)

    tool = payload.get("tool_name", "")
    tool_input = payload.get("tool_input") or {}

    # 延迟工具的真实目标藏在参数里，必须拆开看，否则 matcher 形同虚设
    target = tool
    if tool == "DeferExecuteTool":
        target = tool_input.get("toolName") or tool_input.get("tool_name") or ""

    try:
        blocked = json.loads(RULES.read_text(encoding="utf-8")).get("blocked", [])
    except (OSError, json.JSONDecodeError):
        sys.exit(0)

    if target in blocked:
        msg = (
            f"已拦截 {target}：本机出图/出视频一律走魔搭或 Agnes 管线"
            "（workflows/modelscope_draw.py、workflows/agnes_draw.py），"
            "不要使用宿主内置的生图工具。需要放行请让用户显式说要。\n"
        )
        # 宿主按系统代码页（GBK）解码 stderr，写 UTF-8 会变乱码
        out = getattr(sys.stderr, "buffer", None)
        if out is not None:
            out.write(msg.encode("gbk", errors="replace"))
            out.flush()
        else:
            sys.stderr.write(msg)
        sys.exit(2)

    sys.exit(0)


if __name__ == "__main__":
    main()
