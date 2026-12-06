import asyncio
import sys

import pytest
from offline_loop import InProcessLoop


@pytest.fixture(scope="session", autouse=True)
def windows_asgi_loop():
    if sys.platform != "win32":
        yield
        return
    previous = asyncio.get_event_loop_policy()

    class LocalPolicy(asyncio.DefaultEventLoopPolicy):
        _loop_factory = InProcessLoop

    asyncio.set_event_loop_policy(LocalPolicy())
    try:
        yield
    finally:
        asyncio.set_event_loop_policy(previous)
