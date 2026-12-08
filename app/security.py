# -*- coding: utf-8 -*-
"""
管理员密码（用户自行设置，存于程序目录 admin.json）。
=========================================================================
设计：
- 不保存明文：PBKDF2-HMAC-SHA256 + 16 字节随机盐 + 200000 次迭代，只存盐与摘要。
- 文件位置：<程序目录>/admin.json（与 classes/ 同级），随程序目录整体拷贝迁移。
- 首次使用：没有 admin.json 时，由界面引导用户设置（见 ui_dialogs.AdminPasswordDialog）。
- 忘记密码：删除程序目录下的 admin.json 后重启，会重新引导设置。
- 校验用常数时间比较，避免时间侧信道（本地场景意义有限，但无成本）。
- 会话解锁：验证通过后本次运行内保持解锁 10 分钟（每次通过密码门的操作
  顺延），关掉软件立即失效。只有「真正改配置」的入口走这道门
  （配置页 / 屏蔽页 / 名单导入 / 班级管理 / 性别配置 / 清空历史）；
  日常操作——抽号、筛选抽号、批量抽号、重置本轮、导出记录——一律免密，
  避免老师在讲台上动不动就要输密码。
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

FILE_NAME = "admin.json"
_VERSION = 1
_ALGO = "pbkdf2_sha256"
_ITERATIONS = 200_000
MIN_LEN = 4
MAX_LEN = 64

# 一次验证后免密的时长（分钟）；只存在内存里，退出程序即失效。
UNLOCK_MINUTES = 10
_unlock_deadline = 0.0


def path_of(base) -> Path:
    """密码文件路径（base = 程序根目录，即 classes/ 的上一级）。"""
    return Path(base) / FILE_NAME


def valid_password(password: str) -> bool:
    """长度合法且不是空白串。"""
    return bool(password) and MIN_LEN <= len(password) <= MAX_LEN and bool(password.strip())


def _derive(password: str, salt: bytes, iterations: int) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations).hex()


def is_configured(base) -> bool:
    """是否已经设置过密码（文件存在且内容可用）。"""
    try:
        d = json.loads(path_of(base).read_text(encoding="utf-8"))
        return bool(d.get("salt")) and bool(d.get("hash"))
    except Exception:
        return False


def set_password(base, password: str) -> bool:
    """写入新密码（覆盖旧密码），原子落盘。"""
    if not valid_password(password):
        return False
    salt = secrets.token_bytes(16)
    payload = {
        "v": _VERSION,
        "algo": _ALGO,
        "iter": _ITERATIONS,
        "salt": salt.hex(),
        "hash": _derive(password, salt, _ITERATIONS),
    }
    p = path_of(base)
    tmp = p.with_name(p.name + ".tmp")
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(payload, indent=2))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
        return True
    except Exception:
        try:
            tmp.unlink()
        except Exception:
            pass
        return False


def verify(base, password: str) -> bool:
    """校验密码（空值一律拒绝；未设置密码时也拒绝，需先 set_password）。"""
    if not password:
        return False
    try:
        d = json.loads(path_of(base).read_text(encoding="utf-8"))
        salt = bytes.fromhex(str(d["salt"]))
        iterations = int(d.get("iter", _ITERATIONS))
        expected = str(d["hash"])
    except Exception:
        return False
    return hmac.compare_digest(_derive(password, salt, iterations), expected)


def change_password(base, old: str, new: str) -> bool:
    """校验旧密码后写入新密码。"""
    return verify(base, old) and set_password(base, new)


def reset(base) -> bool:
    """删除密码文件（用于「忘记密码」）。"""
    try:
        path_of(base).unlink()
        return True
    except FileNotFoundError:
        return True
    except Exception:
        return False


# ===========================================================================
# 会话解锁（进程内，不落盘）
# ===========================================================================

def unlock(minutes: float | None = None) -> None:
    """验证通过后开一个免密窗口。"""
    global _unlock_deadline
    span = UNLOCK_MINUTES if minutes is None else max(0.0, float(minutes))
    _unlock_deadline = time.monotonic() + span * 60.0


def touch(minutes: float | None = None) -> None:
    """已解锁时顺延；未解锁时什么也不做（不能凭空调用「续期」）。"""
    if is_unlocked():
        unlock(minutes)


def is_unlocked() -> bool:
    return time.monotonic() < _unlock_deadline


def unlock_left() -> float:
    """剩余免密秒数（未解锁为 0）。"""
    return max(0.0, _unlock_deadline - time.monotonic())


def lock() -> None:
    """立即重新上锁（配置页右上角「立即锁定」/ 换班时用）。"""
    global _unlock_deadline
    _unlock_deadline = 0.0
