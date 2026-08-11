from __future__ import annotations

import msvcrt
from pathlib import Path
from typing import BinaryIO

from .engine import StampAppError


class SingleInstanceLock:
    def __init__(self, path: Path):
        self.path = path
        self.stream: BinaryIO | None = None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stream = self.path.open("a+b")
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            stream.close()
            raise StampAppError("飞书盖章服务已经在运行，请勿重复启动。") from exc
        self.stream = stream

    def release(self) -> None:
        if self.stream is None:
            return
        try:
            self.stream.seek(0)
            msvcrt.locking(self.stream.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            self.stream.close()
            self.stream = None
