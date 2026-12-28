"""Where a dashboard backend lives in Hermes, as strictly as Hermes 1.1.2 has it.

`services` answers only inside a request, for the profile that sent it. A backend that asks for
them earlier is not mounted at all, and a page that gives them away freely would hide that.
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any

_inside: ContextVar[bool] = ContextVar("inside a request", default=False)


class Dashboard:
    def __init__(self, own: Any):
        self._own = own

    @property
    def services(self) -> Any:
        if not _inside.get():
            raise RuntimeError("Read dashboard services inside a request")
        return self._own


def mount(app: Any, panel: Any, own: Any, prefix: str = "") -> None:
    from fastapi import Depends

    async def scope():
        _inside.set(True)

    app.include_router(
        panel.build_router(Dashboard(own)), prefix=prefix, dependencies=[Depends(scope)]
    )
