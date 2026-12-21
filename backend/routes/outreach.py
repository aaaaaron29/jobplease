"""Outreach contact tracking endpoints."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from backend.db import get_db
from backend.models import Job, OutreachContact
from backend import schemas

router = APIRouter(prefix="/api/outreach", tags=["outreach"])


@router.get("", response_model=list[schemas.OutreachJobOut])
def list_outreach(db: Session = Depends(get_db)):
    contacts = db.query(OutreachContact).all()
    job_ids = list(dict.fromkeys(c.job_id for c in contacts))
    jobs = {j.id: j for j in db.query(Job).filter(Job.id.in_(job_ids)).all()}
    result = []
    for job_id in job_ids:
        job = jobs.get(job_id)
        if not job:
            continue
        job_contacts = [c for c in contacts if c.job_id == job_id]
        result.append(schemas.OutreachJobOut(
            job_id=job.id,
            title=job.title,
            company=job.company,
            location=job.location,
            work_mode=job.work_mode,
            status=job.status,
            date_applied=job.date_applied,
            url=job.url,
            description=job.description,
            contacts=job_contacts,
        ))
    return result


@router.post("/contacts", response_model=schemas.OutreachContactOut)
def create_contact(data: schemas.OutreachContactCreate, db: Session = Depends(get_db)):
    job = db.query(Job).filter(Job.id == data.job_id).first()
    if not job:
        raise HTTPException(404, "Job not found")
    contact = OutreachContact(**data.model_dump())
    db.add(contact)
    db.commit()
    db.refresh(contact)
    return contact


@router.patch("/contacts/{contact_id}", response_model=schemas.OutreachContactOut)
def update_contact(contact_id: int, data: schemas.OutreachContactUpdate, db: Session = Depends(get_db)):
    contact = db.query(OutreachContact).filter(OutreachContact.id == contact_id).first()
    if not contact:
        raise HTTPException(404, "Contact not found")
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(contact, k, v)
    db.commit()
    db.refresh(contact)
    return contact


@router.delete("/contacts/{contact_id}")
def delete_contact(contact_id: int, db: Session = Depends(get_db)):
    contact = db.query(OutreachContact).filter(OutreachContact.id == contact_id).first()
    if not contact:
        raise HTTPException(404, "Contact not found")
    db.delete(contact)
    db.commit()
    return {"ok": True}
