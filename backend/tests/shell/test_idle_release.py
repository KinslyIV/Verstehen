import asyncio

from verstehen.local.release import IdleRelease

GRACE = 0.05


def test_memory_is_released_once_after_the_grace_and_only_when_unused():
    async def scenario() -> None:
        released, unused = [], [False]

        async def release() -> None:
            released.append(True)

        idle = IdleRelease(lambda: unused[0], release, GRACE)
        idle.window_gone()
        await asyncio.sleep(GRACE * 3)
        assert released == []
        unused[0] = True
        await asyncio.sleep(GRACE * 4)
        assert released == [True]

    asyncio.run(scenario())


def test_a_window_reopened_within_the_grace_keeps_everything():
    async def scenario() -> None:
        released = []

        async def release() -> None:
            released.append(True)

        idle = IdleRelease(lambda: True, release, GRACE)
        idle.window_gone()
        idle.cancel()
        await asyncio.sleep(GRACE * 3)
        assert released == []

    asyncio.run(scenario())
