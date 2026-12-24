from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ai.agents.travel_agent import TravelAgent
from app.database.session import get_db

router = APIRouter(prefix="/ai", tags=["AI"])


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


@router.post("/chat")
def chat(data: ChatIn, db: Session = Depends(get_db)):
    return TravelAgent(db).chat(data.message)
