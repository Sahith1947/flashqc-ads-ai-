from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from app.core.config import settings

# PostgreSQL only - SQLite is no longer supported
import os
from sqlalchemy.pool import NullPool

# Serverless (Vercel): every invocation may be a fresh process, and Supabase's
# pooler already pools connections, so don't hold a local pool open.
if os.getenv("VERCEL"):
    engine = create_engine(settings.DATABASE_URL, poolclass=NullPool, pool_pre_ping=True)
else:
    engine = create_engine(settings.DATABASE_URL)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
