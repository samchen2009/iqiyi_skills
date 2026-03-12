"""
爱奇艺 skills：在爱奇艺 App 内按「内容名 + 集数」自动搜索并播放。
- play(content_name, episode)：打开爱奇艺 → 关开屏广告 → 搜索 → 点播放 → 选集 → 横屏全屏。
"""

import re
import time
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Set, Tuple

from mobile_agent import MobileAgent
from mobile_agent.mobile_agent import ensure_search_page

# 爱奇艺 Android 包名
IQIYI_PACKAGE = "com.qiyi.video"


def _log(msg: str) -> None:
    print(f"[iqiyi] {msg}", flush=True)


def _parse_bounds(bounds: Optional[str]) -> Optional[Tuple[int, int, int, int]]:
    """解析 bounds '[x1,y1][x2,y2]' -> (x1, y1, x2, y2)。"""
    if not bounds:
        return None
    m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", (bounds or "").strip())
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)))


def _node_to_element(node: ET.Element) -> Optional[Dict[str, Any]]:
    """从 hierarchy 节点提取 bounds/center/text/description。"""
    b = _parse_bounds(node.get("bounds"))
    if not b or len(b) < 4:
        return None
    cx = (b[0] + b[2]) // 2
    cy = (b[1] + b[3]) // 2
    return {
        "bounds": b,
        "center": (cx, cy),
        "resource_id": (node.get("resource-id") or "").strip() or None,
        "text": (node.get("text") or "").strip() or None,
        "content_desc": (node.get("content-desc") or "").strip() or None,
        "class": (node.get("class") or "").strip() or None,
    }


def _u():
    """获取当前 UIAutomator（需先 MobileAgent.init）。"""
    from mobile_agent.uiautomator import UIAutomator
    return UIAutomator.get_instance()


# ----- 关开屏广告 -----

def _dismiss_splash_ad(u: Any) -> None:
    """若存在右上角「关闭」按钮则点击，关闭开屏广告。"""
    time.sleep(1.5)
    u.dump()
    res = u.last_result if hasattr(u, "last_result") else {}
    if not res.get("ok"):
        return
    xml_str = (res.get("result") or {}).get("xml") or res.get("xml") or ""
    if not xml_str:
        return
    try:
        root = ET.fromstring(xml_str)
    except ET.ParseError:
        return
    # 找 text 或 content-desc 为「关闭」的节点，且偏右上角（广告关闭按钮）
    w, h = 1080, 2400
    for n in root.iter():
        el = _node_to_element(n)
        if not el:
            continue
        t = (el.get("text") or "") + (el.get("content_desc") or "")
        if "关闭" not in t:
            continue
        x1, y1, x2, y2 = el["bounds"]
        if x2 < w * 0.5 or y2 > h * 0.4:
            continue
        cx, cy = el["center"]
        u.click(x=cx, y=cy)
        _log("已点击开屏广告「关闭」")
        time.sleep(0.8)
        return


# ----- 搜索结果页：找「播放」并匹配内容名 -----

def _find_play_button_in_search_result(
    root: ET.Element,
    content_name: str,
    package: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    在搜索结果页找到与 content_name 对应的「播放」按钮。
    策略：先找所有包含 content_name 的节点（标题），再找同一行附近的「播放」；若无则返回第一个「播放」。
    """
    plays: List[Dict[str, Any]] = []
    title_nodes: List[Dict[str, Any]] = []
    for n in root.iter():
        if package and (n.get("package") or "").strip() != package:
            continue
        el = _node_to_element(n)
        if not el:
            continue
        text = (el.get("text") or "") + (el.get("content_desc") or "")
        if "播放" in text and ("播" in text and "放" in text or text.strip() == "播放"):
            plays.append(el)
        if content_name and content_name in text:
            title_nodes.append(el)
    if not plays:
        return None
    if not title_nodes:
        return plays[0]
    # 找与标题同一行（y 接近）的播放按钮
    for tit in title_nodes:
        ty = tit["center"][1]
        for p in plays:
            py = p["center"][1]
            if abs(py - ty) < 200:
                return p
    return plays[0]


# ----- 播放页：选集 + 集数 -----

def _find_episode_in_dump(
    root: ET.Element,
    episode: int,
    package: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """在 dump 的 XML 中找 text 为 episode 的节点（选集数字按钮）。"""
    target = str(episode)
    for n in root.iter():
        if package and (n.get("package") or "").strip() != package:
            continue
        el = _node_to_element(n)
        if not el:
            continue
        if el.get("text") == target or el.get("content_desc") == target:
            return el
    return None


def _get_visible_episode_numbers(
    root: ET.Element,
    package: Optional[str] = None,
) -> List[int]:
    """从 dump 中收集当前可见的选集数字（用于判断该向左滑还是向右滑）。"""
    seen: Set[int] = set()
    for n in root.iter():
        if package and (n.get("package") or "").strip() != package:
            continue
        el = _node_to_element(n)
        if not el:
            continue
        for attr in ("text", "content_desc"):
            raw = (el.get(attr) or "").strip()
            if not raw or len(raw) > 5:
                continue
            if raw.isdigit():
                num = int(raw)
                if 1 <= num <= 9999:
                    seen.add(num)
    return sorted(seen)


def _find_xuanji_bounds(root: ET.Element, package: Optional[str] = None) -> Optional[Tuple[int, int, int, int]]:
    """找到「选集」所在区域的 bounds，用于后续在下方滑动。"""
    for n in root.iter():
        if package and (n.get("package") or "").strip() != package:
            continue
        el = _node_to_element(n)
        if not el:
            continue
        if "选集" in (el.get("text") or "") or "选集" in (el.get("content_desc") or ""):
            return el["bounds"]
    return None


def _scroll_episode_list_and_click(
    u: Any,
    episode: int,
    package: str,
    max_swipes: int = 20,
) -> bool:
    """
    在播放页找到「选集」下方横向列表，根据目标集与当前可见集数决定滑动方向：
    - 目标 > 当前可见最大集数 → 向左滑（露出右侧更多集数）
    - 目标 < 当前可见最小集数 → 向右滑（露出左侧更小集数）
    """
    w, h = 1080, 2400
    sy = int(h * 0.55)
    # 向左滑：从右到左，露出右侧（更大集数）
    swipe_left_fx, swipe_left_tx = int(w * 0.75), int(w * 0.25)
    # 向右滑：从左到右，露出左侧（更小集数）
    swipe_right_fx, swipe_right_tx = int(w * 0.25), int(w * 0.75)
    for _ in range(max_swipes):
        u.dump()
        res = u.last_result if hasattr(u, "last_result") else {}
        xml_str = (res.get("result") or {}).get("xml") or res.get("xml") or ""
        if not xml_str:
            time.sleep(0.5)
            u.swipe(swipe_left_fx, sy, swipe_left_tx, sy, duration=0.2)
            time.sleep(0.6)
            continue
        try:
            root = ET.fromstring(xml_str)
        except ET.ParseError:
            u.swipe(swipe_left_fx, sy, swipe_left_tx, sy, duration=0.2)
            time.sleep(0.6)
            continue
        el = _find_episode_in_dump(root, episode, package)
        if el:
            cx, cy = el["center"]
            u.click(x=cx, y=cy)
            _log("已点击集数: %s" % episode)
            return True
        visible = _get_visible_episode_numbers(root, package)
        if visible:
            if episode > max(visible):
                u.swipe(swipe_left_fx, sy, swipe_left_tx, sy, duration=0.2)
                _log("目标集 %s > 当前可见最大 %s，向左滑" % (episode, max(visible)))
            elif episode < min(visible):
                u.swipe(swipe_right_fx, sy, swipe_right_tx, sy, duration=0.2)
                _log("目标集 %s < 当前可见最小 %s，向右滑" % (episode, min(visible)))
            else:
                # 目标在可见范围内但没点到（可能被遮挡），先向左再试
                u.swipe(swipe_left_fx, sy, swipe_left_tx, sy, duration=0.2)
        else:
            u.swipe(swipe_left_fx, sy, swipe_left_tx, sy, duration=0.2)
        time.sleep(0.6)
    return False


# ----- 全屏：仅在半屏播放页（half_play 特征）时点击全屏按钮 -----

# half_play.xml 特征：存在 topLayout + bottomLayout（控制浮层上下栏）
HALF_PLAY_TOP_LAYOUT_RID = "com.qiyi.video:id/topLayout"
HALF_PLAY_BOTTOM_LAYOUT_RID = "com.qiyi.video:id/bottomLayout"


def _is_half_play_page(root: ET.Element, package: Optional[str] = None) -> bool:
    """判断当前 dump 是否为半屏播放页（与 mock/half_play.xml 一致的特征）。"""
    has_top = False
    has_bottom = False
    for n in root.iter():
        if package and (n.get("package") or "").strip() != package:
            continue
        rid = (n.get("resource-id") or "").strip()
        if rid == HALF_PLAY_TOP_LAYOUT_RID:
            has_top = True
        if rid == HALF_PLAY_BOTTOM_LAYOUT_RID:
            has_bottom = True
        if has_top and has_bottom:
            return True
    return has_top and has_bottom


def _find_node_by_resource_id(
    root: ET.Element,
    resource_id: str,
    package: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """在 dump 的 root 中按 resource-id 查找第一个节点，返回 _node_to_element 结果。"""
    for n in root.iter():
        if package and (n.get("package") or "").strip() != package:
            continue
        if (n.get("resource-id") or "").strip() == resource_id:
            return _node_to_element(n)
    return None


def _enter_fullscreen_via_ui(u: Any, package: str = IQIYI_PACKAGE) -> None:
    """
    横屏指令无效时，通过 UI 进入全屏：
    1. 点击视频窗口（唤起控制浮层）
    2. 等待 1s
    3. 点击浮层右下角全屏按钮（description/text 全屏，或 resource-id 含 fullscreen，或右下角坐标）
    """
    w, h = 1080, 2400
    # 1. 点击视频区域（参考 half_play.xml：content-desc="视频播放器" 或视频区中心）
    u.click(description="视频播放器")
    if not (u.last_result.get("ok") if hasattr(u, "last_result") else False):
        # 无 description 时点视频区中心（竖屏半屏时约 [0,95][1080,703] 中心）
        u.click(x=w // 2, y=(95 + 703) // 2)
    time.sleep(1.0)
    # 2. 点击全屏按钮：优先 description/text，再 resource-id，最后右下角坐标
    clicked = False
    u.click(description="全屏")
    if hasattr(u, "last_result") and u.last_result.get("ok"):
        clicked = True
    if not clicked:
        u.click(text="全屏")
        if hasattr(u, "last_result") and u.last_result.get("ok"):
            clicked = True
    if not clicked:
        u.click(resource_id="com.qiyi.video:id/btn_fullscreen")
        if hasattr(u, "last_result") and u.last_result.get("ok"):
            clicked = True
    if not clicked:
        # 浮层右下角（bottomLayout 约 [0,501][1080,703]，右下角约 (993, 602)）
        u.click(x=int(w * 0.92), y=int(501 + (703 - 501) / 2))
    time.sleep(0.8)


def enter_fullscreen(
    *,
    device: Optional[str] = None,
    u: Any = None,
) -> dict:
    """
    独立功能：仅在当前为半屏播放页（符合 mock/half_play.xml 特征）时进入全屏。
    特征：存在 topLayout + bottomLayout（控制浮层）。
    若未检测到 half_play 页则返回 {"ok": False, "error": "not_half_play", "detail": "..."}，不执行点击。
    调用方可在 play() 之后调用，或单独使用（需当前已在爱奇艺半屏播放页）。
    """
    if u is None:
        ma = MobileAgent.init(device=device)
        u = ma.getUIAutomator()
    u.dump()
    res = u.last_result if hasattr(u, "last_result") else {}
    xml_str = (res.get("result") or {}).get("xml") or res.get("xml") or ""
    if not xml_str:
        return {"ok": False, "error": "dump_failed", "detail": "dump 无 xml"}
    try:
        root = ET.fromstring(xml_str)
    except ET.ParseError as e:
        return {"ok": False, "error": "parse_error", "detail": str(e)}
    if not _is_half_play_page(root, IQIYI_PACKAGE):
        return {
            "ok": False,
            "error": "not_half_play",
            "detail": "当前页面非半屏播放页（无 topLayout/bottomLayout 特征），无法进入全屏",
        }
    _log("检测到半屏播放页，执行全屏")
    _enter_fullscreen_via_ui(u)
    return {"ok": True, "result": None}


# ----- 评论（讨论页发评论） -----

# 讨论页底部栏：左下角为 icon_comment，点击进入发布窗口；发送按钮为「发送」或「一键发送」
COMMENT_ICON_RID = "com.qiyi.video:id/icon_comment"


def post_comment(
    content: str,
    *,
    device: Optional[str] = None,
    u: Any = None,
) -> dict:
    """
    前提：当前已在半屏播放页（half_play）。
    步骤：点击「讨论」tab → 等待讨论页 → 点击屏幕左下角按钮进入发布窗口 → 输入 content → 点击发送。
    返回：{"ok": True} 或 {"ok": False, "error": "...", "detail": "..."}。
    """
    if not (content or content.strip()):
        return {"ok": False, "error": "empty_content", "detail": "评论内容不能为空"}
    if u is None:
        ma = MobileAgent.init(device=device)
        u = ma.getUIAutomator()
    u.dump()
    res = u.last_result if hasattr(u, "last_result") else {}
    xml_str = (res.get("result") or {}).get("xml") or res.get("xml") or ""
    if not xml_str:
        return {"ok": False, "error": "dump_failed", "detail": "dump 无 xml"}
    try:
        root = ET.fromstring(xml_str)
    except ET.ParseError as e:
        return {"ok": False, "error": "parse_error", "detail": str(e)}
    if not _is_half_play_page(root, IQIYI_PACKAGE):
        return {
            "ok": False,
            "error": "not_half_play",
            "detail": "当前页面非半屏播放页，请先进入 half_play 再发评论",
        }

    _log("点击「讨论」tab")
    u.click(text="讨论")
    time.sleep(1.5)

    # 点击屏幕左下角按钮（讨论页底部 icon_comment）进入发布窗口
    u.dump()
    res = u.last_result if hasattr(u, "last_result") else {}
    xml_str = (res.get("result") or {}).get("xml") or res.get("xml") or ""
    if xml_str:
        try:
            root = ET.fromstring(xml_str)
            el = _find_node_by_resource_id(root, COMMENT_ICON_RID, IQIYI_PACKAGE)
            if el and el.get("center"):
                cx, cy = el["center"]
                u.click(x=cx, y=cy)
                _log("已点击左下角评论入口")
            else:
                # 分辨率差异时使用相对坐标：左下角区域约 (78, 2331) @ 1080x2400
                u.click(x=78, y=2331)
        except ET.ParseError:
            u.click(x=78, y=2331)
    else:
        u.click(x=78, y=2331)
    time.sleep(1.0)

    # 输入评论内容（发布窗口内输入框获焦后 send_keys）
    _log("输入评论内容")
    u.send_keys(content.strip(), clear=True)
    time.sleep(0.5)

    # 点击发送（弹窗内多为「发送」，底部栏为「一键发送」）
    sent = False
    u.click(text="发送")
    if hasattr(u, "last_result") and u.last_result.get("ok"):
        sent = True
    if not sent:
        u.click(text="一键发送")
        if hasattr(u, "last_result") and u.last_result.get("ok"):
            sent = True
    if not sent:
        u.click(text_contains="发送")
    time.sleep(0.5)

    return {"ok": True, "result": None}


# ----- 主流程 -----

def play(
    content_name: str,
    episode: int,
    *,
    device: Optional[str] = None,
) -> dict:
    """
    在爱奇艺 App 内搜索并播放指定内容的指定集数，最后横屏全屏。

    步骤：
    0. 先关闭爱奇艺（若在运行）
    1. 重新打开爱奇艺 com.qiyi.video
    2. 若有开屏广告，点击右上角「关闭」
    3. 点击首页上方搜索框进入搜索中间页
    4. 输入内容名字
    5. 点击「搜索」按钮
    6. 在结果中找到该内容并点击「播放」
    7. 在「选集」下横向滑动找到目标集数并点击
    8. 点击视频窗口 → 等 1s → 点浮层右下角全屏按钮进入全屏

    参数：
        content_name: 剧名/节目名
        episode: 第几集（整数）
        device: 设备序列号或 IP:port，不传则自动检测
    """
    ma = MobileAgent.init(device=device)
    u = ma.getUIAutomator()

    # 0. 先关闭爱奇艺（若在运行），再重新打开
    _log("关闭爱奇艺")
    ma.close_app(IQIYI_PACKAGE)
    time.sleep(0.8)
    # 1. 打开爱奇艺
    _log("打开爱奇艺")
    ma.open_app(IQIYI_PACKAGE)
    time.sleep(2.0)

    # 2. 关开屏广告
    _dismiss_splash_ad(u)
    time.sleep(0.5)

    # 3. 进入搜索中间页（点击首页搜索框；ensure_search_page 会点「搜索」入口并返回中间页的 search_input/search_button）
    _log("进入搜索页")
    out = ensure_search_page(app=None, package=IQIYI_PACKAGE)
    result = out.get("result") or {} if out.get("ok") else {}
    search_input = result.get("search_input")
    search_button = result.get("search_button")
    if not out.get("ok"):
        u.click(text="搜索")
        if not (u.last_result.get("ok") if hasattr(u, "last_result") else False):
            u.click(text_contains="搜索")
        time.sleep(1.2)

    # 4. 输入内容名字
    _log("输入内容: %s" % content_name)
    if search_input and search_input.get("center"):
        cx, cy = search_input["center"]
        u.click(x=cx, y=cy)
        time.sleep(1.2)
        u.send_keys(content_name, clear=True)
    else:
        u.click(text="搜索")
        time.sleep(1.0)
        u.send_keys(content_name, clear=True)
    if not (u.last_result.get("ok") if hasattr(u, "last_result") else False):
        time.sleep(0.5)
        u.send_keys(content_name, clear=True)
    time.sleep(0.5)

    # 5. 点击「搜索」按钮（显式执行；爱奇艺搜索页按钮 resource-id=com.qiyi.video:id/btn_search）
    _log("点击「搜索」按钮")
    submitted = False
    u.click(resource_id="com.qiyi.video:id/btn_search")
    submitted = u.last_result.get("ok") if hasattr(u, "last_result") else False
    if not submitted and search_button and search_button.get("center"):
        cx, cy = search_button["center"]
        u.click(x=cx, y=cy)
        submitted = u.last_result.get("ok") if hasattr(u, "last_result") else False
    if not submitted:
        u.click(text="搜索")
        submitted = u.last_result.get("ok") if hasattr(u, "last_result") else False
    if not submitted:
        u.click(text_contains="搜索")
        submitted = u.last_result.get("ok") if hasattr(u, "last_result") else False
    if not submitted:
        u.click(description="搜索")
        submitted = u.last_result.get("ok") if hasattr(u, "last_result") else False
    if not submitted:
        time.sleep(1.0)
        u.click(resource_id="com.qiyi.video:id/btn_search")
        if not (u.last_result.get("ok") if hasattr(u, "last_result") else False):
            u.click(text="搜索")
    time.sleep(2.0)

    # 6. 搜索结果页点「播放」
    u.dump()
    res = u.last_result if hasattr(u, "last_result") else {}
    xml_str = (res.get("result") or {}).get("xml") or res.get("xml") or ""
    if not xml_str:
        return {"ok": False, "error": "dump_failed", "detail": "搜索结果页 dump 无 xml"}
    try:
        root = ET.fromstring(xml_str)
    except ET.ParseError as e:
        return {"ok": False, "error": "parse_error", "detail": str(e)}
    play_el = _find_play_button_in_search_result(root, content_name, IQIYI_PACKAGE)
    if not play_el:
        return {"ok": False, "error": "no_play_button", "detail": "未找到「播放」按钮"}
    cx, cy = play_el["center"]
    u.click(x=cx, y=cy)
    _log("已点击播放")
    time.sleep(2.5)

    # 7. 选集 → 滑动找集数并点击
    found = _scroll_episode_list_and_click(u, episode, IQIYI_PACKAGE)
    if not found:
        return {"ok": False, "error": "episode_not_found", "detail": "未找到第 %s 集" % episode}
    time.sleep(1.5)

    # 8. 仅当出现 half_play 特征时进入全屏（独立功能 enter_fullscreen）
    fullscreen_out = enter_fullscreen(u=u)
    if not fullscreen_out.get("ok"):
        _log("未进入全屏: %s" % (fullscreen_out.get("detail") or fullscreen_out.get("error")))

    return {"ok": True, "result": {"content_name": content_name, "episode": episode}}
