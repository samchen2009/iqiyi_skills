"""爱奇艺 skills：在爱奇艺 App 内按「内容名 + 集数」搜索并播放；半屏讨论页发评论。"""

from .iqiyi_skills import IQIYI_PACKAGE, enter_fullscreen, play, post_comment

__all__ = ["IQIYI_PACKAGE", "enter_fullscreen", "play", "post_comment"]
