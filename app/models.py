from datetime import datetime, timezone
from sqlalchemy import String, Integer, Float, Text, DateTime, ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base

def now(): return datetime.now(timezone.utc)

class Incident(Base):
    __tablename__="incidents"
    id: Mapped[int]=mapped_column(Integer,primary_key=True)
    title: Mapped[str]=mapped_column(String(200)); description: Mapped[str]=mapped_column(Text)
    order_id: Mapped[int|None]=mapped_column(Integer,nullable=True)
    status: Mapped[str]=mapped_column(String(40),default="OPEN")
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class Customer(Base):
    __tablename__="customers"
    id: Mapped[int]=mapped_column(Integer,primary_key=True)
    name: Mapped[str]=mapped_column(String(120)); tax_region: Mapped[str]=mapped_column(String(20),default="IN")
    billing_tax_code: Mapped[str|None]=mapped_column(String(40),nullable=True)

class Order(Base):
    __tablename__="orders"
    id: Mapped[int]=mapped_column(Integer,primary_key=True)
    # Keep the upstream reference unconstrained so orphaned ERP references can be investigated.
    customer_id: Mapped[int|None]=mapped_column(Integer,nullable=True)
    amount: Mapped[float]=mapped_column(Float); tax_code: Mapped[str|None]=mapped_column(String(40),nullable=True)
    status: Mapped[str]=mapped_column(String(40)); billing_sync_status: Mapped[str]=mapped_column(String(40))

class BillingRecord(Base):
    __tablename__="billing_records"
    id: Mapped[int]=mapped_column(Integer,primary_key=True)
    order_id: Mapped[int]=mapped_column(ForeignKey("orders.id"),unique=True)
    amount: Mapped[float]=mapped_column(Float); status: Mapped[str]=mapped_column(String(40))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class ApplicationLog(Base):
    __tablename__="application_logs"
    id: Mapped[int]=mapped_column(Integer,primary_key=True); order_id: Mapped[int]=mapped_column(Integer)
    service: Mapped[str]=mapped_column(String(80)); error_code: Mapped[str]=mapped_column(String(80)); message: Mapped[str]=mapped_column(Text)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class InvestigationHistory(Base):
    __tablename__="investigation_history"
    id: Mapped[int]=mapped_column(Integer,primary_key=True); incident_id: Mapped[int]=mapped_column(ForeignKey("incidents.id"))
    event: Mapped[str]=mapped_column(String(80)); details: Mapped[dict]=mapped_column(JSON,default=dict)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class RemediationPlan(Base):
    __tablename__="remediation_plans"
    id: Mapped[int]=mapped_column(Integer,primary_key=True); incident_id: Mapped[int]=mapped_column(ForeignKey("incidents.id"))
    version: Mapped[int]=mapped_column(Integer,default=1); plan: Mapped[dict]=mapped_column(JSON)
    status: Mapped[str]=mapped_column(String(40),default="PENDING"); expires_at: Mapped[datetime]=mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class AuditLog(Base):
    __tablename__="audit_logs"
    id: Mapped[int]=mapped_column(Integer,primary_key=True); incident_id: Mapped[int]=mapped_column(ForeignKey("incidents.id"))
    action: Mapped[str]=mapped_column(String(80)); actor: Mapped[str]=mapped_column(String(120)); details: Mapped[dict]=mapped_column(JSON,default=dict)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
