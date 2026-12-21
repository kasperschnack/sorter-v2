from __future__ import annotations

import signal
import threading
from types import SimpleNamespace

import supervisor as module


def test_shutdown_signal_stops_server_off_main_thread_and_prevents_restart(monkeypatch):
    handlers = {}
    shutdown_called = threading.Event()
    server_closed = []
    owner = threading.get_ident()
    instances = []

    class Supervisor(module.BackendSupervisor):
        def start(self):
            instances.append(self)

        def shutdown(self):
            assert shutdown_called.wait(1)
            super().shutdown()

    class Server:
        def __init__(self, *_args):
            pass

        def serve_forever(self):
            handlers[signal.SIGTERM]()
            assert shutdown_called.wait(1)

        def shutdown(self):
            # The stop flag must be set before the server starts shutting down,
            # otherwise the child watcher can restart a terminated backend.
            assert instances[0]._shutdown.is_set()
            assert threading.get_ident() != owner
            shutdown_called.set()

        def server_close(self):
            server_closed.append(True)

    args = SimpleNamespace(
        backend_command=["unused"], health_url="http://127.0.0.1:1/health",
        health_interval=999, health_timeout=0.01, restart_backoff=0,
        stop_timeout=0.01, host="127.0.0.1", control_port=0,
    )
    monkeypatch.setattr(module, "_parse_args", lambda: args)
    monkeypatch.setattr(module, "BackendSupervisor", Supervisor)
    monkeypatch.setattr(module, "ThreadingHTTPServer", Server)
    monkeypatch.setattr(module.signal, "signal", lambda sig, handler: handlers.update({sig: handler}))

    module.main()

    assert instances[0].status()["supervisor_state"] == "stopped"
    assert server_closed == [True]
