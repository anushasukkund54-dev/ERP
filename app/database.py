from sqlalchemy import create_engine,text
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from app.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

class Base(DeclarativeBase): pass

def get_db():
    db = SessionLocal()
    try: yield db
    finally: db.close()

def migrate_demo_orphan_customer_reference():
    """Allow seeded ERP records to model an upstream orphan customer id."""
    if engine.dialect.name=="postgresql":
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE orders DROP CONSTRAINT IF EXISTS orders_customer_id_fkey"))
