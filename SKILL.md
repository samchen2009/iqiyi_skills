# iqiyi_skills（爱奇艺）

在爱奇艺 App 内按「内容名 + 第几集」自动完成：打开 App → 关开屏广告 → 搜索 → 点播放 → 选集 → 横屏全屏。

## 依赖

- **mobile_agent**（其下为 uiautomator_android 或 uiautomator_harmony）
- 设备需已连接（Android：`python -m uiautomator2 init`；鸿蒙：HDC）

## 运行方式

在仓库根目录或本目录下：

```bash
python iqiyi_skills/iqiyi_skills_cli.py play "剧名或节目名" 第几集
# 示例
python iqiyi_skills/iqiyi_skills_cli.py play "庆余年" 3
python iqiyi_skills/iqiyi_skills_cli.py play "奔跑吧" 1
```

指定设备：

```bash
python iqiyi_skills/iqiyi_skills_cli.py --device 192.168.1.100:5555 play "庆余年" 3
```

输出 JSON（含 ok/result/error）：

```bash
python iqiyi_skills/iqiyi_skills_cli.py --json play "庆余年" 3
```

## play 流程说明

0. **先关闭爱奇艺**：若已在运行则结束进程  
1. **重新打开爱奇艺**：`com.qiyi.video`  
2. **关开屏广告**：若存在右上角「关闭」按钮则点击
3. **进入搜索**：点击首页上方搜索框，进入搜索中间页
4. **输入内容名字**：在搜索框输入剧名/节目名
5. **点击「搜索」按钮**：提交搜索
6. **点播放**：在搜索结果中找到对应内容的「播放」并点击
7. **选集**：在「选集」下横向滑动数字列表，找到目标集数并点击
8. **全屏**：仅当当前页符合 **半屏播放页**（mock/half_play.xml 特征：存在 topLayout + bottomLayout）时，才点击视频 → 等 1s → 点浮层右下角全屏按钮；否则跳过并打日志

## 发评论（独立功能）

前提：当前已在**半屏播放页**（half_play）。流程：点击「讨论」tab → 等待讨论页 → 点击屏幕左下角按钮进入发布窗口 → 输入评论内容 → 点击发送。

```bash
# 当前已在爱奇艺半屏播放页时
python iqiyi_skills/iqiyi_skills_cli.py post-comment "这条评论内容"
```

```python
from iqiyi_skills import post_comment

# 需当前界面为爱奇艺半屏播放页
out = post_comment("评论内容", device=None)  # 或 post_comment("...", u=u)
# 成功: {"ok": True}
# 非半屏页: {"ok": False, "error": "not_half_play", "detail": "..."}
# 内容为空: {"ok": False, "error": "empty_content", "detail": "评论内容不能为空"}
```

布局参考：`mock/comments.xml`（讨论页底部栏左下角 `icon_comment`，发送为「发送」或「一键发送」）。

## 全屏（独立功能）

全屏已拆成独立函数 **enter_fullscreen**，且**仅在检测到半屏播放页**（与 mock/half_play.xml 一致：存在 `topLayout` + `bottomLayout`）时才执行点击全屏，否则返回错误不点击。

```bash
# 当前已在爱奇艺半屏播放页时，可单独执行
python iqiyi_skills/iqiyi_skills_cli.py enter-fullscreen
```

```python
from iqiyi_skills import enter_fullscreen

# 需当前界面为爱奇艺半屏播放页（play 后出现 half_play 特征）
out = enter_fullscreen(device=None)  # 或传入已初始化的 u: enter_fullscreen(u=u)
# 成功: {"ok": True}
# 非半屏页: {"ok": False, "error": "not_half_play", "detail": "当前页面非半屏播放页（无 topLayout/bottomLayout 特征），无法进入全屏"}
```

## 代码调用

```python
from mobile_agent import MobileAgent
from iqiyi_skills import play

# 需先 init 设备（或由 play 内 init）
result = play("庆余年", 3, device=None)  # device 不传则自动检测
# result = {"ok": True, "result": {"content_name": "庆余年", "episode": 3}}
# 失败时 result = {"ok": False, "error": "...", "detail": "..."}
# play 完成后若出现 half_play 页会自动尝试全屏，否则跳过
```

## 全局选项

- `--device` / `-d`：设备序列号或 IP:port，省略则自动检测
- `--json`：输出完整 JSON（含 ok/result/error/detail）
