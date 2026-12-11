from datetime import datetime,timedelta,timezone
from pathlib import Path
from sqlalchemy import select
from app import models
from app.config import settings

def serialize(row): return None if row is None else {c.name:getattr(row,c.name) for c in row.__table__.columns}
def get_order_evidence(db,oid):
    o=db.get(models.Order,oid)
    if not o:return {"order":None,"customer":None,"billing":None}
    b=db.scalar(select(models.BillingRecord).where(models.BillingRecord.order_id==oid))
    return {"order":serialize(o),"customer":serialize(db.get(models.Customer,o.customer_id)) if o.customer_id else None,"billing":serialize(b)}
def find_rules(query):
    words={w.lower().strip(".,:#") for w in query.split() if len(w)>3};out=[]
    for path in (Path(__file__).parent/"knowledge_base").glob("*.md"):
        for para in path.read_text(encoding="utf-8").split("\n\n"):
            score=sum(w in para.lower() for w in words)
            if score:out.append({"document":path.name,"text":para.strip(),"score":score})
    return sorted(out,key=lambda x:x["score"],reverse=True)[:5]
def history(db,i,event,details):
    db.add(models.InvestigationHistory(incident_id=i,event=event,details=details));db.commit()
def create_plan(db,i,plan):
    p=models.RemediationPlan(incident_id=i,plan=plan,expires_at=datetime.now(timezone.utc)+timedelta(minutes=settings.approval_ttl_minutes))
    db.add(p);db.commit();db.refresh(p);return p
