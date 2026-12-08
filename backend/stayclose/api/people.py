from __future__ import annotations

import uuid
from datetime import date, datetime

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..cadence import LAYERS
from ..config import get_settings
from ..db import get_db
from ..models import AppUser
from ..services import catchups as catchup_service
from ..services import contacts as contact_service
from ..services import invites as invite_service
from ..services.contacts import ContactInput
from .deps import current_user, get_now
from .presenters import invite_created_payload, people_payload, person_detail, person_summary

router = APIRouter(prefix="/api/people", tags=["people"])


class PersonIn(BaseModel):
    display_name: str = Field(max_length=80)
    layer: int
    cadence_days: int | None = None
    reach_kind: str | None = None
    reach_handle: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)
    last_caught_up: str | None = None


class PersonUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=80)
    layer: int | None = None
    cadence_days: int | None = None
    reach_kind: str | None = None
    reach_handle: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)


class ReachOutIn(BaseModel):
    medium: str | None = None


class CatchUpIn(BaseModel):
    occurred_on: date | None = None
    medium: str | None = None


class SlowerIn(BaseModel):
    accept: bool


@router.get("")
def list_people(user: AppUser = Depends(current_user), db: Session = Depends(get_db),
                now: datetime = Depends(get_now)) -> dict:
    return {
        "people": people_payload(db, user, now),
        "limit": get_settings().free_tier_contact_limit,
        "layers": [{"size": layer.size, "label": layer.label, "description": layer.description,
                    "default_cadence_days": layer.default_cadence_days}
                   for layer in LAYERS.values()],
    }


@router.post("", status_code=201)
def create_person(body: PersonIn, user: AppUser = Depends(current_user),
                  db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    contact = contact_service.create_contact(db, user, ContactInput(**body.model_dump()), now)
    db.commit()
    return person_summary(db, user, contact, now)


@router.get("/{contact_id}")
def get_person(contact_id: uuid.UUID, user: AppUser = Depends(current_user),
               db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    return person_detail(db, user, contact_service.get_owned(db, user, contact_id), now)


@router.patch("/{contact_id}")
def update_person(contact_id: uuid.UUID, body: PersonUpdate, user: AppUser = Depends(current_user),
                  db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    contact = contact_service.get_owned(db, user, contact_id, lock=True)
    contact_service.update_contact(db, user, contact, ContactInput(**body.model_dump()),
                                   set(body.model_fields_set), now)
    db.commit()
    return person_detail(db, user, contact, now)


@router.delete("/{contact_id}", status_code=204)
def delete_person(contact_id: uuid.UUID, user: AppUser = Depends(current_user),
                  db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> Response:
    contact = contact_service.get_owned(db, user, contact_id, lock=True)
    contact_service.delete_contact(db, user, contact, now)
    db.commit()
    return Response(status_code=204)


@router.post("/{contact_id}/reach-out")
def reach_out(contact_id: uuid.UUID, body: ReachOutIn, user: AppUser = Depends(current_user),
              db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    contact = contact_service.get_owned(db, user, contact_id, lock=True)
    row = catchup_service.log_reach_out(db, user, contact, body.medium, now)
    db.commit()
    return {"catch_up_id": str(row.id)}


@router.post("/{contact_id}/catch-ups")
def log_catch_up(contact_id: uuid.UUID, body: CatchUpIn, user: AppUser = Depends(current_user),
                 db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    contact = contact_service.get_owned(db, user, contact_id, lock=True)
    pending = contact_service.pending_catch_up(db, user, contact)
    catchup_service.record_catch_up(db, user, contact, occurred_on=body.occurred_on,
                                    medium=body.medium or (pending.medium if pending else None),
                                    now=now, pending=pending)
    db.commit()
    return person_detail(db, user, contact, now)


@router.post("/{contact_id}/not-this-week")
def not_this_week(contact_id: uuid.UUID, user: AppUser = Depends(current_user),
                  db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    contact = contact_service.get_owned(db, user, contact_id, lock=True)
    contact_service.snooze(db, user, contact, now)
    db.commit()
    return person_detail(db, user, contact, now)


@router.post("/{contact_id}/slower")
def answer_slower(contact_id: uuid.UUID, body: SlowerIn, user: AppUser = Depends(current_user),
                  db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    contact = contact_service.get_owned(db, user, contact_id, lock=True)
    contact_service.answer_slower(db, user, contact, body.accept, now)
    db.commit()
    return person_detail(db, user, contact, now)


@router.post("/{contact_id}/invite", status_code=201)
def create_invite(contact_id: uuid.UUID, user: AppUser = Depends(current_user),
                  db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    contact = contact_service.get_owned(db, user, contact_id, lock=True)
    invite, token = invite_service.create_invite(db, user, contact, now)
    db.commit()
    url = invite_service.invite_url(token)
    return invite_created_payload(invite, url, invite_service.share_text(user, contact, url))


@router.delete("/{contact_id}/invite")
def revoke_invite(contact_id: uuid.UUID, user: AppUser = Depends(current_user),
                  db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    contact = contact_service.get_owned(db, user, contact_id, lock=True)
    invite_service.revoke_invite(db, user, contact, now)
    db.commit()
    return person_detail(db, user, contact, now)
