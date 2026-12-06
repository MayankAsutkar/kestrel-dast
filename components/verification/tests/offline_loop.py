"""Socket-free wakeups for in-process ASGI tests on restricted Windows hosts."""

import asyncio
import threading


class InProcessSelector:
    def __init__(self):
        self.wakeup = threading.Event()

    def select(self, timeout=None):
        self.wakeup.wait(timeout)
        self.wakeup.clear()
        return []

    def close(self):
        pass


class InProcessLoop(asyncio.SelectorEventLoop):
    def __init__(self):
        super().__init__(InProcessSelector())

    def _make_self_pipe(self):
        pass

    def _close_self_pipe(self):
        pass

    def _write_to_self(self):
        self._selector.wakeup.set()
