from sqlalchemy import select
from app import models
ALLOWED={"SET_TAX_CODE","SET_ORDER_STATUS","RETRY_BILLING","SET_TAX_CODE_AND_RETRY"}
def execute_plan(db,plan,pid,i,actor):
    action=plan.get("operation");oid=plan.get("record_id")
    if action not in ALLOWED or not isinstance(oid,int):raise ValueError("Invalid operation or record")
    # End any read transaction opened during investigation before taking the write locks.
    if db.in_transaction():db.commit()
    with db.begin():
        p=db.scalar(select(models.RemediationPlan).where(models.RemediationPlan.id==pid).with_for_update())
        if not p or p.status!="APPROVED":raise ValueError("Plan not approved or already used")
        if p.incident_id!=i or p.plan!=plan:raise ValueError("Approved plan does not match the exact operation")
        o=db.scalar(select(models.Order).where(models.Order.id==oid).with_for_update())
        if not o:raise ValueError("Order not found")
        v=plan.get("value")
        if action in {"SET_TAX_CODE","SET_TAX_CODE_AND_RETRY"}:
            if v not in {"GST_5","GST_12","GST_18","GST_28"}:raise ValueError("Tax code not allowed")
            customer=db.get(models.Customer,o.customer_id) if o.customer_id is not None else None
            if not customer or customer.billing_tax_code!=v:raise ValueError("Tax code no longer matches the verified customer configuration")
            o.tax_code=v
            if action=="SET_TAX_CODE_AND_RETRY":
                if o.status not in {"READY","PROCESSING"} or o.amount<=0:raise ValueError("Order is not eligible for billing synchronization")
                billing=db.scalar(select(models.BillingRecord).where(models.BillingRecord.order_id==oid).with_for_update())
                if billing is None:db.add(models.BillingRecord(order_id=oid,amount=o.amount,status="SYNCED"))
                else:billing.amount=o.amount;billing.status="SYNCED"
                o.billing_sync_status="SUCCEEDED"
        elif action=="SET_ORDER_STATUS":
            if v not in {"READY","PROCESSING"}:raise ValueError("Status not allowed")
            o.status=v
        else:
            if o.tax_code not in {"GST_5","GST_12","GST_18","GST_28"} or o.status not in {"READY","PROCESSING"} or o.amount<=0:raise ValueError("Order not eligible")
            customer=db.get(models.Customer,o.customer_id) if o.customer_id is not None else None
            if customer is None:raise ValueError("Customer reference is not verified")
            if not db.scalar(select(models.BillingRecord).where(models.BillingRecord.order_id==oid)):db.add(models.BillingRecord(order_id=oid,amount=o.amount,status="SYNCED"))
            o.billing_sync_status="SUCCEEDED"
        p.status="EXECUTED";db.add(models.AuditLog(incident_id=i,action="REMEDIATION_EXECUTED",actor=actor,details={"plan_id":pid,"operation":action,"record_id":oid}))
    return {"success":True,"operation":action,"record_id":oid,"plan_id":pid}
