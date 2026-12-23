import asyncio
import random

from fastapi import HTTPException, Request

from app.config import Settings
from app.metrics import MONITORING_ROUTES


def fault_injector(settings: Settings):
    async def inject_fault(request: Request) -> None:
        if request.scope["route"].path in MONITORING_ROUTES:
            return
        if random.random() < settings.fault_slow_rate:
            await asyncio.sleep(settings.fault_slow_seconds)
        if random.random() < settings.fault_error_rate:
            raise HTTPException(status_code=500, detail="Injected fault")

    return inject_fault
