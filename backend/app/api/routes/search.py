from fastapi import APIRouter, Depends, Query

from app.core.deps import db_dep
from app.core.security import Principal, current_principal
from app.repositories.base import Database
from app.services import search as svc

router = APIRouter(tags=["search"])


@router.get("/search")
def search(q: str = Query(..., min_length=2, max_length=100), db: Database = Depends(db_dep),
           principal: Principal = Depends(current_principal)) -> dict:
    return svc.search(db, principal, q)
