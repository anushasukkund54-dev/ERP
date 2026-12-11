from app.database import Base,engine,SessionLocal,migrate_demo_orphan_customer_reference
from app import models
Base.metadata.create_all(engine)
migrate_demo_orphan_customer_reference()
with SessionLocal() as db:
    customers=[(102,"Asha Traders","GST_18"),(103,"Northwind Retail","GST_5")]
    for cid,name,code in customers:
        row=db.get(models.Customer,cid)
        if row is None:db.add(models.Customer(id=cid,name=name,billing_tax_code=code))
        else:row.name=name;row.billing_tax_code=code
    db.flush()
    orders=[(4092,102,2500,None,"READY"),(4093,999,1400,"GST_18","READY"),(4094,103,800,"GST_5","READY"),(4095,102,600,"GST_18","CANCELLED"),(4096,103,900,None,"PROCESSING")]
    for oid,cid,amount,tax,status in orders:
        row=db.get(models.Order,oid)
        if row is None:row=models.Order(id=oid);db.add(row)
        row.customer_id=cid;row.amount=amount;row.tax_code=tax;row.status=status;row.billing_sync_status="FAILED"
    db.commit()
