"""Offline and stalled streams must release workers and honor disconnects."""

import asyncio
from types import SimpleNamespace

import anyio
import numpy as np
import pytest

from server.routers import cameras


@pytest.mark.parametrize("stack", ["perception", "live", "thumbnail"])
@pytest.mark.parametrize("stalled", [False, True])
def test_waiting_streams_release_workers_and_disconnect(monkeypatch, stack, stalled):
    frame = SimpleNamespace(
        raw=np.zeros((4, 4, 3), dtype=np.uint8),
        annotated=None,
        timestamp=1.0,
    ) if stalled else None
    feed = SimpleNamespace(get_frame=lambda **kwargs: frame)
    monkeypatch.setattr(cameras, "_read_machine_params_config", lambda **kwargs: (
        "unused", {"cameras": {"carousel": 0}},
    ))
    monkeypatch.setattr(cameras.shared_state, "camera_service", SimpleNamespace(
        get_feed=lambda role: feed,
    ))
    monkeypatch.setattr(cameras.shared_state, "gc_ref", SimpleNamespace(
        profiler=None,
        runtime_stats=SimpleNamespace(observePerfMs=lambda *args: None),
    ))
    monkeypatch.setattr("perception.service.is_perception_role", lambda role: stack == "perception")
    monkeypatch.setattr(cameras, "_device_capturing_index", lambda index: SimpleNamespace(
        latest_frame=frame,
    ))

    def response():
        return cameras.camera_stream(0) if stack == "thumbnail" else cameras.camera_feed_by_role("carousel")

    async def exercise():
        limiter = anyio.to_thread.current_default_thread_limiter()
        original_tokens = limiter.total_tokens
        limiter.total_tokens = 2
        try:
            # More streams than workers: absent or unchanged frames must not
            # prevent an ordinary synchronous API handler from running.
            streams = [response() for _ in range(5)]
            async def poll(stream):
                for _ in range(3):
                    await anext(stream.body_iterator)

            with anyio.fail_after(3):
                await asyncio.gather(*(poll(stream) for stream in streams))
                assert await anyio.to_thread.run_sync(lambda: "healthy") == "healthy"

                # A disconnected ASGI client must finish even with no next frame.
                async def receive():
                    return {"type": "http.disconnect"}

                async def send(message):
                    pass

                await response()({"type": "http", "asgi": {"spec_version": "2.0"}}, receive, send)
            for stream in streams:
                await stream.body_iterator.aclose()
        finally:
            limiter.total_tokens = original_tokens

    asyncio.run(exercise())
