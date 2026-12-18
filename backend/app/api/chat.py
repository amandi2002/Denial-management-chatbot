from __future__ import annotations

import datetime as dt
import json
import queue
import threading
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import db_dep, runtime_dep
from app.config import get_settings
from app.db.models import Conversation, Message, utcnow
from app.db.session import get_sessionmaker
from app.models.schemas import ChatRequest, ConversationPatch
from app.security.phi_guard import PHIRejected, enforce_no_phi
from app.services.chat import ChatAnswer, answer_turn, conversation_title
from app.services.runtime import Runtime

router = APIRouter(prefix="/api", tags=["chat"])


def _iso(t: dt.datetime) -> str:
    """SQLite drops tzinfo; stored values are UTC, so say so explicitly for the browser."""
    return (t if t.tzinfo else t.replace(tzinfo=dt.UTC)).isoformat()


def _message(m: Message) -> dict[str, Any]:
    return {"id": m.id, "role": m.role, "content": m.content, "details": m.details, "model": m.model,
            "latency_ms": m.latency_ms, "created_at": _iso(m.created_at)}


def _conversation_summary(c: Conversation, count: int) -> dict[str, Any]:
    return {"id": c.id, "title": c.title, "updated_at": _iso(c.updated_at), "created_at": _iso(c.created_at), "messages": count}


@router.get("/conversations")
def list_conversations(db: Session = Depends(db_dep)):
    counts = dict(db.execute(select(Message.conversation_id, func.count()).group_by(Message.conversation_id)).all())
    convs = db.scalars(select(Conversation).order_by(Conversation.updated_at.desc(), Conversation.id.desc()).limit(200))
    return [_conversation_summary(c, counts.get(c.id, 0)) for c in convs]


@router.get("/conversations/{conv_id}")
def get_conversation(conv_id: int, db: Session = Depends(db_dep)):
    c = db.get(Conversation, conv_id)
    if c is None:
        raise HTTPException(404, "Conversation not found")
    return {**_conversation_summary(c, len(c.messages)), "context": c.context, "messages": [_message(m) for m in c.messages]}


@router.patch("/conversations/{conv_id}")
def rename_conversation(conv_id: int, body: ConversationPatch, db: Session = Depends(db_dep)):
    c = db.get(Conversation, conv_id)
    if c is None:
        raise HTTPException(404, "Conversation not found")
    c.title = body.title.strip()
    db.commit()
    return _conversation_summary(c, len(c.messages))


@router.delete("/conversations/{conv_id}", status_code=204)
def delete_conversation(conv_id: int, db: Session = Depends(db_dep)):
    c = db.get(Conversation, conv_id)
    if c is None:
        raise HTTPException(404, "Conversation not found")
    db.delete(c)
    db.commit()


def _start_turn(db: Session, req: ChatRequest) -> Conversation:
    enforce_no_phi([req.message], get_settings().allow_real_phi)
    if req.conversation_id is not None:
        conv = db.get(Conversation, req.conversation_id)
        if conv is None:
            raise HTTPException(404, "Conversation not found")
    else:
        conv = Conversation(title="New chat", context={})
        db.add(conv)
        db.flush()
    db.add(Message(conversation_id=conv.id, role="user", content=req.message))
    db.flush()
    db.refresh(conv)
    return conv


def _finish_turn(db: Session, conv: Conversation, question: str, ans: ChatAnswer) -> dict[str, Any]:
    msg = Message(conversation_id=conv.id, role="assistant", content=ans.content, details=ans.details, model=ans.model, latency_ms=ans.latency_ms)
    db.add(msg)
    conv.context = ans.context.to_dict()
    if conv.title == "New chat":
        conv.title = conversation_title(ans.context, question)
    conv.updated_at = utcnow()
    db.commit()
    return {"conversation_id": conv.id, "title": conv.title, "message": _message(msg)}


@router.post("/chat")
def chat(req: ChatRequest, db: Session = Depends(db_dep), rt: Runtime = Depends(runtime_dep)):
    try:
        conv = _start_turn(db, req)
    except PHIRejected as exc:
        raise HTTPException(422, str(exc)) from None
    ans = answer_turn(db, conv, req.message, runtime=rt)
    return _finish_turn(db, conv, req.message, ans)


@router.post("/chat/stream")
def chat_stream(req: ChatRequest, rt: Runtime = Depends(runtime_dep)):
    """Server-sent events: conversation, status, context, delta (answer text as it is written), then
    done with the final checked answer, which replaces the streamed text."""
    q: queue.Queue = queue.Queue()

    def worker() -> None:
        db = get_sessionmaker()()
        try:
            try:
                conv = _start_turn(db, req)
            except PHIRejected as exc:
                q.put(("error", {"detail": str(exc)}))
                return
            except HTTPException as exc:
                q.put(("error", {"detail": exc.detail}))
                return
            q.put(("conversation", {"conversation_id": conv.id}))
            ans = answer_turn(db, conv, req.message, runtime=rt, emit=lambda kind, payload: q.put((kind, payload)))
            q.put(("done", _finish_turn(db, conv, req.message, ans)))
        except Exception as exc:  # fail safely; never leak internals
            db.rollback()
            q.put(("error", {"detail": f"The answer could not be produced ({type(exc).__name__})."}))
        finally:
            db.close()
            q.put(None)

    threading.Thread(target=worker, daemon=True).start()

    def gen():
        while True:
            item = q.get()
            if item is None:
                break
            kind, payload = item
            yield f"event: {kind}\ndata: {json.dumps(payload, default=str)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
