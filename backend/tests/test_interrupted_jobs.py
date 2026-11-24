"""A job left 'processing' by a closed or restarted app can be cancelled and is tidied at start-up."""
import asyncio

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.api.routes import generate
from backend.database import Base, Job


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def add(db, job_id, status):
    db.add(Job(id=job_id, project_id="p", set_num="31215-1", status=status, progress=0))
    db.commit()


def test_cancel_works_on_a_job_with_no_worker(db, monkeypatch):
    monkeypatch.setattr(generate, "is_job_running", lambda job_id: False)
    add(db, "orphan", "processing")
    assert asyncio.run(generate.cancel_job("orphan", db=db, current_user="u")) == {"message": "Job cancelled"}
    assert db.get(Job, "orphan").status == "cancelled"
    add(db, "done", "completed")
    with pytest.raises(HTTPException) as error:
        asyncio.run(generate.cancel_job("done", db=db, current_user="u"))
    assert "already completed" in error.value.detail


def test_start_up_closes_jobs_left_running(db):
    add(db, "a", "processing")
    add(db, "b", "pending")
    add(db, "c", "completed")
    assert generate.close_interrupted_jobs(db) == 2
    assert [db.get(Job, j).status for j in "abc"] == ["failed", "failed", "completed"]
    assert "Interrupted" in db.get(Job, "a").error_message
