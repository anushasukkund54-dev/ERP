from fastapi import FastAPI
from sqlalchemy import select
from app.database import Base,engine,SessionLocal
from app.models import ApplicationLog
app=FastAPI(title="Mock Billing Logs API")

@app.on_event("startup")
def initialize():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if not db.scalar(select(ApplicationLog.id)):
            for oid,svc,code,msg in [(4092,"billing","TAX_CODE_REQUIRED","Billing synchronization failed because tax code is missing."),(4093,"orders","CUSTOMER_NOT_FOUND","Customer reference does not exist."),(4094,"billing","UPSTREAM_TIMEOUT","Billing endpoint timed out."),(4095,"billing","ORDER_CANCELLED","Cancelled order was rejected by billing."),(4096,"orders","PAYLOAD_FIELD_MISSING","Required field tax_code was absent from payload.")]:db.add(ApplicationLog(order_id=oid,service=svc,error_code=code,message=msg))
            db.commit()

@app.get("/logs/order/{order_id}")
def get_logs(order_id:int):
    with SessionLocal() as db:
        r=db.scalar(select(ApplicationLog).where(ApplicationLog.order_id==order_id).order_by(ApplicationLog.created_at.desc()))
        return {"order_id":order_id,"service":r.service if r else "unknown","error_code":r.error_code if r else None,"message":r.message if r else "No matching logs."}
