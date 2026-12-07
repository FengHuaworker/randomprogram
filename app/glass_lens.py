# -*- coding: utf-8 -*-
"""玻璃球的真实折射：拿桌面背景做位移重采样，而不是画一块蓝。

为什么必须是背景
----------------
液态玻璃（Apple Liquid Glass）看起来像玻璃，靠的不是白色和描边，而是
**透过它看到的背景被镜头弯掉了**：中间被放大、近边缘被压缩成一圈厚边，
再加一点色散。没有背景就只能画「像玻璃的图」，怎么调都像塑料。

所以这里做两件事：
1. 拍一张球背后的桌面（调用方负责把球藏一帧再拍，见 ui_float）；
2. 用球面位移把这张图重采样成「透过玻璃看到的样子」，水下的部分再多折一次。

球面位移
--------
把球当一颗厚透镜。像素在半径 r（0 中心 / 1 边缘）处，回溯到背景的哪个位置：

    z(r) = 1 / (0.62 + 0.30 r² + 0.08 r⁸)

r=0 时 z≈1.61（中间放大成 1.6 倍），r=1 时 z≈1.0（边缘正好对齐），
中段偏大 → 背景向边缘汇聚，形成那圈「厚玻璃」。r 再往外的部分裁掉。

水是第二层透镜：液面以下的点，回溯时先按「视深变浅」压回液面附近
（y' = ys + Δy·0.80）再走球面位移，于是在液面处背景会明显错开——
这就是「水漫过界面会有真实的光线折射」。

色散：R / G / B 三个通道用略有差别的 z 采样，高对比边缘会出彩边。
"""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage


# 球面位移的缓存（尺寸 → 采样坐标），球每次重绘都要用
_COORD_CACHE: dict[int, tuple] = {}


def _coords(size: int, r_img: float):
    key = (size, round(r_img, 2))
    hit = _COORD_CACHE.get(key)
    if hit is not None:
        return hit

    half = size / 2.0
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    dx = xx - (half - 0.5)
    dy = yy - (half - 0.5)
    r = np.sqrt(dx * dx + dy * dy) / r_img
    inside = r <= 1.0

    rc = np.clip(r, 0.0, 1.0)
    z = 1.0 / (0.62 + 0.30 * rc ** 2 + 0.08 * rc ** 8)
    z = np.where(r > 1.0, 1.0, z)
    _COORD_CACHE[key] = (dx, dy, r, inside, z)
    return _COORD_CACHE[key]


def mean_luma(img: QImage, frac: float = 0.6) -> float:
    """背景平均亮度（0-255）：决定球面上的字用深墨还是浅墨。

    只取中间 frac 的比例——那才是字真正压着的那块背景，
    拿整张（含球外的亮桌面）平均会把深色桌面误判成浅色。
    """
    if img is None or img.isNull():
        return 255.0
    w, h = img.width(), img.height()
    cw, ch = max(1, int(w * frac)), max(1, int(h * frac))
    img = img.copy((w - cw) // 2, (h - ch) // 2, cw, ch)
    small = img.scaled(12, 12, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    small = small.convertToFormat(QImage.Format_RGBA8888)
    arr = np.frombuffer(small.constBits(), dtype=np.uint8).reshape(
        12, small.bytesPerLine() // 4, 4)[:, :12, :3].astype(np.float32)
    return float((arr * np.array([0.299, 0.587, 0.114], dtype=np.float32)).sum(axis=2).mean())


def blur(img: QImage, factor: int = 3) -> QImage:
    """降采样再升采样 = 便宜的磨砂。玻璃后面本来就不该是清晰的。"""
    w, h = img.width(), img.height()
    small = img.scaled(max(2, w // factor), max(2, h // factor),
                       Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return small.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def refract(back: QImage, size: int, r_img: float,
            water_y: float | None, slope: float = 0.0) -> QImage | None:
    """把背景重采样成「透过玻璃球看到的样子」。返回 size×size 的 ARGB 图。

    back:      背景图（至少 size 大小，居中对应球心）
    r_img:     球半径（像素）
    water_y:   液面在窗口坐标里的 y（None = 没水）
    slope:     液面斜率，用来给水下那层加一点横向偏移
    """
    if back is None or back.isNull():
        return None
    src = back.convertToFormat(QImage.Format_RGBA8888)
    if src.width() < size or src.height() < size:
        return None

    ox = (src.width() - size) // 2
    oy = (src.height() - size) // 2
    if ox or oy:
        src = src.copy(ox, oy, size, size)
    arr = np.frombuffer(src.constBits(), dtype=np.uint8).reshape(
        size, src.bytesPerLine() // 4, 4)[:, :size, :].astype(np.float32)

    dx, dy, r, inside, z = _coords(size, r_img)
    half = size / 2.0 - 0.5

    # 水下的第二层折射：视深变浅（往回压）+ 随波纹轻微横移
    if water_y is not None:
        wy = water_y
        under = dy + half > wy
        depth = np.where(under, (dy + half) - wy, 0.0)
        dy2 = dy - depth * 0.20 + np.where(under, -1.2, 0.0)
        dx2 = dx + np.where(under, slope * 6.0, 0.0)
    else:
        dy2, dx2 = dy, dx

    out = np.zeros((size, size, 4), dtype=np.uint8)
    # 三个通道用略不同的缩放采样 = 色散
    for ci, (chan, dz) in enumerate(((0, 1.000), (1, 1.012), (2, 1.026))):
        sx = dx2 * z * dz + half
        sy = dy2 * z * dz + half
        sx = np.clip(sx, 0, size - 1.001)
        sy = np.clip(sy, 0, size - 1.001)
        x0 = sx.astype(np.int32)
        y0 = sy.astype(np.int32)
        fx = (sx - x0)[..., None]
        fy = (sy - y0)[..., None]
        x1 = np.minimum(x0 + 1, size - 1)
        y1 = np.minimum(y0 + 1, size - 1)
        c00 = arr[y0, x0, chan][..., None]
        c10 = arr[y0, x1, chan][..., None]
        c01 = arr[y1, x0, chan][..., None]
        c11 = arr[y1, x1, chan][..., None]
        val = (c00 * (1 - fx) * (1 - fy) + c10 * fx * (1 - fy)
               + c01 * (1 - fx) * fy + c11 * fx * fy)
        out[..., ci] = val[..., 0].clip(0, 255).astype(np.uint8)

    # 边缘聚光：越靠外越亮一点（厚玻璃把光收在边上）
    rim_boost = np.clip((r - 0.72) / 0.28, 0, 1) ** 1.6
    out[..., :3] = np.clip(out[..., :3].astype(np.float32) + rim_boost[..., None] * 46,
                          0, 255).astype(np.uint8)

    out[..., 3] = np.where(inside, 255, 0).astype(np.uint8)
    img = QImage(out.data, size, size, size * 4, QImage.Format_RGBA8888).copy()
    return img
