from datetime import datetime
from pydantic import BaseModel, Field

class IncidentCreate(BaseModel):
    title: str=Field(min_length=3,max_length=200)
    description: str=Field(min_length=5)
    order_id: int|None=None

class IncidentOut(BaseModel):
    id:int; title:str; description:str; order_id:int|None; status:str; created_at:datetime
    model_config={"from_attributes":True}

class ApprovalRequest(BaseModel):
    plan_id:int; version:int; approved:bool; approver:str=Field(min_length=2,max_length=120)
