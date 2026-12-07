# -*- coding: utf-8 -*-
"""悬浮球里的水：一维浅水高度场（mass-spring 水柱）+ 液面求解。

物理模型
--------
把球内的液体看成 N 根竖直水柱，每根有自己的液面高度 ``h`` 和竖直速度 ``v``：

* 重力恢复：每根柱被一根弹簧拉回「平衡液面」 ``eq``（omega² 决定晃动周期）；
* 水压耦合：相邻柱之间按 ``(h[i-1] + h[i+1] - 2h[i])`` 交换动量，
  这是离散化的浅水方程（波动会真的从一侧传到另一侧，并在杯壁反弹）；
* 粘性阻尼：贴着杯壁的两列阻尼更大（壁面摩擦），整体按 exp 衰减；
* 等效重力倾斜：球被拖动时系统有水平加速度，等价于重力方向改变，
  液面随之倾斜（``tilt``），松手后指数回落 → 水在球里来回荡；
* 竖直冲击：上下摇晃时整体液面被压缩/拉伸（``offset``），同样指数回落。

体积守恒：驱动量是「液面高度」「倾斜」「整体升降」，都不是直接写字，
所以水面形状永远由物理步进算出来，波形不会重复。

面积 ↔ 液面高度
--------------
球是圆的，水灌到多高不等于「占了多少体积」：底部窄、中间宽。
这里用球缺面积公式把「占圆面积的百分比」反解成液面高度，
所以「抽了 1/3 的人」时水面刚好在面积 1/3 的位置，满员时正好顶到杯口。
"""

from __future__ import annotations

import math

N_COLS = 30              # 水柱数量：29px 半径下够细腻，又不至于太重
OMEGA2 = 210.0           # 液面回弹刚度（周期约 0.43s）
SPREAD = 95.0            # 邻柱水压耦合（波速）
DAMP = 3.4               # 粘性阻尼
WALL_DAMP = 1.6          # 贴壁额外阻尼
H_MAX = 1.34             # 液面最高（>1 表示鼓出杯口，给满水留一点溢出量）


def _clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


class WaterSim:
    """球内水的液面场。对外只需要 level / set_level / kick / splash / step。"""

    def __init__(self, level: float = 0.0):
        self._h = [0.0] * N_COLS
        self._v = [0.0] * N_COLS
        self.tilt = 0.0          # 液面倾斜（右高为正）
        self.offset = 0.0        # 整体升降（正为抬升）
        self.phase = 0.0         # 绘制用的时间轴
        self.level = 0.0         # 面积占比 0~1
        self.base = 0.0          # 对应的液面高度 0~1（占直径）
        self.set_level(level, instant=True)

    # ------------------------------------------------------------------
    # 面积 ↔ 高度
    # ------------------------------------------------------------------
    @staticmethod
    def height_for_area(area: float) -> float:
        """球内「占面积 area」对应液面高度（0~1，占直径）。二分反解球缺面积。"""
        area = _clamp(area, 0.0, 1.0)
        if area <= 0.0:
            return 0.0
        if area >= 1.0:
            return 1.0
        lo, hi = 0.0, 1.0
        for _ in range(22):
            mid = (lo + hi) / 2.0
            if WaterSim._area_of(mid) < area:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2.0

    @staticmethod
    def _area_of(t: float) -> float:
        """液面高 t（占直径）以下的部分占整个圆的比例。"""
        s = 2.0 * _clamp(t, 0.0, 1.0)
        v = s - 1.0
        root = math.sqrt(max(0.0, 1.0 - v * v))
        return (v * root + math.asin(_clamp(v, -1.0, 1.0)) + math.pi / 2.0) / math.pi

    # ------------------------------------------------------------------
    # 驱动
    # ------------------------------------------------------------------
    def set_level(self, area: float, splash: float = 0.0, instant: bool = False):
        area = _clamp(area, 0.0, 1.0)
        self.level = area
        self.base = self.height_for_area(area)
        if instant:
            for i in range(N_COLS):
                self._h[i] = self.base
                self._v[i] = 0.0
            self.tilt = 0.0
            self.offset = 0.0
        elif splash > 0.0:
            # 抽到号：中间被「投了一块」——水花从落点向两侧散开
            self.splash(splash)

    def splash(self, strength: float = 0.12):
        """中间抬升、两侧下压的水花冲量。"""
        for i in range(N_COLS):
            u = i / (N_COLS - 1.0)
            self._v[i] += strength * (1.0 - 2.0 * abs(u - 0.5)) * 6.0

    def kick(self, vx: float, vy: float):
        """窗口速度（px/s）：横向甩动 → 液面倾斜；上下晃动 → 整层水被压/抬。"""
        self.tilt = _clamp(self.tilt - vx * 0.00034, -0.30, 0.30)
        self.offset = _clamp(self.offset + vy * 0.00050, -0.18, 0.18)

    # ------------------------------------------------------------------
    # 步进
    # ------------------------------------------------------------------
    def step(self, dt: float):
        dt = _clamp(dt, 0.004, 0.06)
        self.phase += dt
        if self.base <= 0.0005 and max((abs(x) for x in self._h), default=0.0) < 0.0005:
            return                       # 空杯：彻底静下来，不白烧 CPU

        n = N_COLS
        h, v = self._h, self._v
        tilt, off = self.tilt, self.offset
        for i in range(n):
            u = i / (n - 1.0)
            eq = self.base + tilt * (u - 0.5) + off
            a = (eq - h[i]) * OMEGA2
            if i > 0:
                a += (h[i - 1] - h[i]) * SPREAD
            if i < n - 1:
                a += (h[i + 1] - h[i]) * SPREAD
            v[i] += a * dt
            d = DAMP + (WALL_DAMP if i in (0, n - 1) else 0.0)
            v[i] /= (1.0 + d * dt)

        for i in range(n):
            h[i] += v[i] * dt
            if h[i] < 0.0:               # 触底
                h[i] = 0.0
                v[i] *= -0.22
            elif h[i] > H_MAX:           # 顶到杯口，动能被吃掉大半
                h[i] = H_MAX
                v[i] *= 0.18

        self.tilt *= math.exp(-2.6 * dt)
        self.offset *= math.exp(-3.0 * dt)

    # ------------------------------------------------------------------
    # 采样
    # ------------------------------------------------------------------
    def height_at(self, u: float) -> float:
        u = _clamp(u, 0.0, 1.0)
        idx = u * (N_COLS - 1)
        i = int(idx)
        if i >= N_COLS - 1:
            h = self._h[-1]
        else:
            f = idx - i
            h = self._h[i] * (1.0 - f) + self._h[i + 1] * f
        # 表面张力：水从来不会是一条绝对直线。两组低幅行波让液面一直「活」着，
        # 幅度只有 0.5px 上下，不是假动画，是液面的微小起伏。
        if self.base > 0.002:
            t = self.phase
            h += (0.0045 * math.sin(u * 7.0 + t * 1.6)
                  + 0.0028 * math.sin(u * 11.0 - t * 1.15))
        return h

    def slope(self) -> float:
        """整体倾斜程度（右高为正），折射位移用。"""
        return self._h[-1] - self._h[0]

    def used_height(self) -> float:
        return max(self._h) if self._h else 0.0

    def calm(self) -> bool:
        peak = max((abs(x) for x in self._v), default=0.0)
        return peak < 0.004 and abs(self.tilt) < 0.002 and abs(self.offset) < 0.002
