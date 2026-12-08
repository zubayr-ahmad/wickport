import asyncio

import pytest

from gateway.inference import Capacity


async def test_cancelled_waiter_does_not_leak_capacity():
    capacity = Capacity(1, 10)
    await capacity.acquire()
    waiter = asyncio.create_task(capacity.acquire())
    await asyncio.sleep(0)
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    capacity.release()
    assert capacity.occupancy == 0
