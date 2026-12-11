import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.database import Base
from app import models
from app.remediation import execute_plan
from app.services import find_rules,get_order_evidence

@pytest.fixture
def db():
    engine=create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine,expire_on_commit=False) as session:
        session.add(models.Customer(id=102,name="Demo",billing_tax_code="GST_18"))
        session.add(models.Order(id=4092,customer_id=102,amount=2500,tax_code=None,status="READY",billing_sync_status="FAILED"))
        session.add(models.Incident(id=1,title="Billing failure",description="Order failed",order_id=4092,status="OPEN"))
        session.flush()
        yield session

def test_database_investigation_returns_order_and_customer(db):
    data=get_order_evidence(db,4092)
    assert data["order"]["tax_code"] is None
    assert data["customer"]["billing_tax_code"]=="GST_18"

def test_knowledge_retrieval_finds_tax_rule():
    results=find_rules("order tax code billing")
    assert results and any("tax code" in x["text"].lower() for x in results)

def test_unapproved_modification_is_refused(db):
    p=models.RemediationPlan(incident_id=1,plan={},version=1,status="PENDING",expires_at=models.now())
    db.add(p);db.commit()
    with pytest.raises(ValueError,match="not approved"):
        execute_plan(db,{"operation":"SET_TAX_CODE","record_id":4092,"value":"GST_18"},p.id,1,"tester")
    assert db.get(models.Order,4092).tax_code is None

def test_approved_operation_updates_and_audits(db):
    plan={"operation":"SET_TAX_CODE_AND_RETRY","record_id":4092,"field":"tax_code","value":"GST_18","safe_to_execute":True,"requires_approval":True,"summary":"Set the customer-verified tax code and retry billing synchronization."}
    p=models.RemediationPlan(incident_id=1,plan=plan,version=1,status="APPROVED",expires_at=models.now())
    db.add(p);db.commit()
    result=execute_plan(db,plan,p.id,1,"operator")
    assert result["success"] is True
    assert db.get(models.Order,4092).tax_code=="GST_18"
    assert db.get(models.Order,4092).billing_sync_status=="SUCCEEDED"
    assert db.query(models.BillingRecord).one().status=="SYNCED"
    assert db.query(models.AuditLog).one().actor=="operator"

def test_approved_plan_cannot_be_changed_at_execution(db):
    p=models.RemediationPlan(incident_id=1,plan={"operation":"SET_TAX_CODE","record_id":4092,"value":"GST_18"},version=1,status="APPROVED",expires_at=models.now())
    db.add(p);db.commit()
    with pytest.raises(ValueError,match="exact operation"):
        execute_plan(db,{"operation":"SET_TAX_CODE","record_id":4092,"value":"GST_5"},p.id,1,"operator")
    assert db.get(models.Order,4092).tax_code is None

def test_cancelled_order_cannot_be_retried(db):
    order=db.get(models.Order,4092);order.status="CANCELLED"
    plan={"operation":"RETRY_BILLING","record_id":4092,"value":None}
    p=models.RemediationPlan(incident_id=1,plan=plan,version=1,status="APPROVED",expires_at=models.now())
    db.add(p);db.commit()
    with pytest.raises(ValueError,match="not eligible"):
        execute_plan(db,plan,p.id,1,"operator")
