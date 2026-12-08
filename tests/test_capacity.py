import asyncio

import pytest

from gateway.errors import GatewayError
from gateway.inference import Capacity


async def test_full_capacity_rejects_immediately():
    capacity = Capacity(0, 1)
    await capacity.acquire()
    with pytest.raises(GatewayError, match="capacity is full"):
        await capacity.acquire()
    capacity.release()
    assert capacity.occupancy == 0


async def test_wait_timeout_releases_waiter_count():
    capacity = Capacity(1, 0.01)
    await capacity.acquire()
    with pytest.raises(GatewayError, match="wait expired"):
        await capacity.acquire()
    assert capacity.occupancy == 1
    capacity.release()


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
