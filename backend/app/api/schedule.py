from fastapi import APIRouter, Depends

from ..schemas.schedule import PreviewInput, ScheduleInput, ScheduleShoppingInput
from ..services import schedule
from .food import Key
from .routes import get_db, get_identity

router = APIRouter(prefix="/api/v1/schedule")


@router.get("")
def read(current=Depends(get_identity), db=Depends(get_db)):
    return schedule.view(db, current[0].id)


@router.post("")
def save(body: ScheduleInput, key: Key, current=Depends(get_identity), db=Depends(get_db)):
    return schedule.save(db, current[0].id, key, body)


@router.post("/preview")
def preview(body: PreviewInput, current=Depends(get_identity), db=Depends(get_db)):
    return schedule.preview(db, current[0].id, body)


@router.post("/shopping", status_code=201)
def shop(body: ScheduleShoppingInput, key: Key, current=Depends(get_identity), db=Depends(get_db)):
    return schedule.shop(db, current[0].id, key, body)
