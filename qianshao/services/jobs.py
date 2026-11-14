"""网页里触发的长任务（采集、重新打标）放到后台线程，同一时间只跑一个。"""

import logging
import threading
from collections.abc import Callable

from ..db import utcnow

log = logging.getLogger(__name__)
_lock = threading.Lock()
_state: dict = {"running": None, "started_at": None, "last": None}


def start(name: str, fn: Callable[[], object]) -> bool:
    if not _lock.acquire(blocking=False):
        return False
    _state.update(running=name, started_at=utcnow().isoformat())

    def work():
        try:
            result = fn()
            _state["last"] = {"name": name, "ok": True, "result": result, "finished_at": utcnow().isoformat()}
        except Exception as exc:
            log.exception("后台任务 %s 失败", name)
            _state["last"] = {"name": name, "ok": False, "error": str(exc)[:500], "finished_at": utcnow().isoformat()}
        finally:
            _state.update(running=None, started_at=None)
            _lock.release()

    threading.Thread(target=work, daemon=True, name=f"job-{name}").start()
    return True


def status() -> dict:
    return dict(_state)
