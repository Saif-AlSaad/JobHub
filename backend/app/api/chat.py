import datetime
from typing import List, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload
from app.database import get_db, SessionLocal
from app.models.models import Conversation, Message, User, UserRole, JobSeekerProfile, RecruiterProfile, Job, NotificationType
from app.auth.deps import get_current_user
from app.schemas.schemas import MessageCreate
from app.services.notification_service import create_notification
from app.websocket.connection_manager import manager

router = APIRouter(prefix="/chat", tags=["Real-time Chat"])

@router.get("/conversations")
def get_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Returns active conversations for current user with job title, company,
    and applicant context.
    """
    base_q = db.query(Conversation).options(
        joinedload(Conversation.seeker),
        joinedload(Conversation.recruiter).joinedload(RecruiterProfile.company),
        joinedload(Conversation.job).joinedload(Job.company),
    )

    if current_user.role == UserRole.JOB_SEEKER:
        seeker = current_user.seeker_profile
        if not seeker:
            return []
        convs = base_q.filter(Conversation.seeker_id == seeker.id).order_by(Conversation.updated_at.desc()).all()
    elif current_user.role == UserRole.RECRUITER:
        recruiter = current_user.recruiter_profile
        if not recruiter:
            return []
        convs = base_q.filter(Conversation.recruiter_id == recruiter.id).order_by(Conversation.updated_at.desc()).all()
    else:
        convs = base_q.order_by(Conversation.updated_at.desc()).all()

    if not convs:
        return []

    conv_ids = [c.id for c in convs]

    # Bulk-fetch unread counts and latest messages in 2 queries instead of 2*N queries
    unread_rows = (
        db.query(Message.conversation_id, func.count(Message.id))
        .filter(
            Message.conversation_id.in_(conv_ids),
            Message.sender_id != current_user.id,
            Message.is_read == False,
        )
        .group_by(Message.conversation_id)
        .all()
    )
    unread_map = {cid: int(cnt) for cid, cnt in unread_rows}

    latest_ids_sq = (
        db.query(func.max(Message.id))
        .filter(Message.conversation_id.in_(conv_ids))
        .group_by(Message.conversation_id)
    )
    latest_msgs = db.query(Message).filter(Message.id.in_(latest_ids_sq)).all()
    last_msg_map = {m.conversation_id: m for m in latest_msgs}

    results = []
    for c in convs:
        last_msg = last_msg_map.get(c.id)
        unread = unread_map.get(c.id, 0)

        other_party = (c.seeker.full_name if c.seeker else "Candidate") if current_user.role == UserRole.RECRUITER else (c.recruiter.full_name if c.recruiter else "Recruiter")

        results.append({
            "id": c.id,
            "job_id": c.job_id,
            "job_title": c.job.title if c.job else "General Inquiry",
            "company_name": c.job.company.name if (c.job and c.job.company) else (c.recruiter.company.name if (c.recruiter and c.recruiter.company) else "Employer"),
            "seeker_name": c.seeker.full_name if c.seeker else "Candidate",
            "recruiter_name": c.recruiter.full_name if c.recruiter else "Recruiter",
            "other_party_name": other_party,
            "updated_at": c.updated_at.isoformat(),
            "unread_count": unread,
            "last_message": {
                "id": last_msg.id,
                "content": last_msg.content,
                "sender_id": last_msg.sender_id,
                "created_at": last_msg.created_at.isoformat()
            } if last_msg else None
        })
    return results

@router.get("/unread-count")
def get_unread_count(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Returns the total count of unread incoming chat messages for the current user in 1 query.
    """
    q = db.query(func.count(Message.id)).join(Conversation, Message.conversation_id == Conversation.id).filter(
        Message.sender_id != current_user.id,
        Message.is_read == False
    )

    if current_user.role == UserRole.JOB_SEEKER:
        seeker = current_user.seeker_profile
        if not seeker:
            return {"unread_count": 0}
        q = q.filter(Conversation.seeker_id == seeker.id)
    elif current_user.role == UserRole.RECRUITER:
        recruiter = current_user.recruiter_profile
        if not recruiter:
            return {"unread_count": 0}
        q = q.filter(Conversation.recruiter_id == recruiter.id)

    count = int(q.scalar() or 0)
    return {"unread_count": count}

@router.post("/start")
def start_conversation(
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Starts or finds an existing conversation for a job between recruiter and seeker.
    """
    job_id = payload.get("job_id")
    target_user_id = payload.get("target_user_id")

    if not job_id:
        raise HTTPException(status_code=400, detail="Job ID required to start conversation.")

    job = db.query(Job).options(joinedload(Job.recruiter)).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")

    if current_user.role == UserRole.JOB_SEEKER:
        seeker = current_user.seeker_profile
        recruiter = job.recruiter
    else:
        recruiter = current_user.recruiter_profile
        if target_user_id:
            seeker = db.query(JobSeekerProfile).filter(JobSeekerProfile.user_id == target_user_id).first()
        else:
            raise HTTPException(status_code=400, detail="Target seeker required.")

    if not seeker or not recruiter:
        raise HTTPException(status_code=400, detail="Invalid conversation participants.")

    # Check existing
    conv = db.query(Conversation).filter(
        Conversation.job_id == job.id,
        Conversation.seeker_id == seeker.id,
        Conversation.recruiter_id == recruiter.id
    ).first()

    if not conv:
        conv = Conversation(
            job_id=job.id,
            seeker_id=seeker.id,
            recruiter_id=recruiter.id
        )
        db.add(conv)
        db.commit()
        db.refresh(conv)

    return {"conversation_id": conv.id}

def _create_message_notification_bg(
    recipient_user_id: int,
    sender_name: str,
    job_title: str,
    conv_id: int
) -> None:
    """Runs message notification persistence in background so send_message returns immediately."""
    db = SessionLocal()
    try:
        create_notification(
            db=db,
            user_id=recipient_user_id,
            notification_type=NotificationType.MESSAGE,
            title="New Message",
            message=f"{sender_name} sent you a message regarding {job_title}.",
            link=f"/messages?conversation_id={conv_id}"
        )
    except Exception:
        pass
    finally:
        db.close()

@router.get("/conversations/{conv_id}/messages")
def get_messages(
    conv_id: int,
    after_id: Optional[int] = Query(None, description="Return only messages with id > after_id for incremental polling"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    conv = (
        db.query(Conversation)
        .options(joinedload(Conversation.seeker), joinedload(Conversation.recruiter))
        .filter(Conversation.id == conv_id)
        .first()
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    # Authorize: only participants or admin can access conversation messages
    if current_user.role != UserRole.ADMIN:
        seeker_uid = conv.seeker.user_id if conv.seeker else None
        recruiter_uid = conv.recruiter.user_id if conv.recruiter else None
        if current_user.id != seeker_uid and current_user.id != recruiter_uid:
            raise HTTPException(status_code=403, detail="Unauthorized access to this conversation")

    msg_q = db.query(Message).filter(Message.conversation_id == conv_id)
    if after_id is not None:
        msg_q = msg_q.filter(Message.id > after_id)

    messages = msg_q.order_by(Message.created_at.asc(), Message.id.asc()).all()

    # Only execute UPDATE + COMMIT when there are actually unread incoming messages
    if any((not m.is_read and m.sender_id != current_user.id) for m in messages):
        db.query(Message).filter(
            Message.conversation_id == conv_id,
            Message.sender_id != current_user.id,
            Message.is_read == False
        ).update({"is_read": True})
        db.commit()
        for m in messages:
            if m.sender_id != current_user.id:
                m.is_read = True
    
    return [
        {
            "id": m.id,
            "conversation_id": m.conversation_id,
            "sender_id": m.sender_id,
            "is_me": m.sender_id == current_user.id,
            "content": m.content,
            "is_read": m.is_read,
            "created_at": m.created_at.isoformat()
        } for m in messages
    ]

@router.post("/conversations/{conv_id}/messages")
async def send_message(
    conv_id: int,
    msg_in: MessageCreate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    conv = (
        db.query(Conversation)
        .options(
            joinedload(Conversation.seeker),
            joinedload(Conversation.recruiter),
            joinedload(Conversation.job),
        )
        .filter(Conversation.id == conv_id)
        .first()
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    # Authorize: only participants or admin can send message in this conversation
    seeker_uid = conv.seeker.user_id if conv.seeker else None
    recruiter_uid = conv.recruiter.user_id if conv.recruiter else None
    if current_user.role != UserRole.ADMIN:
        if current_user.id != seeker_uid and current_user.id != recruiter_uid:
            raise HTTPException(status_code=403, detail="Unauthorized to message in this conversation")

    now = datetime.datetime.now(datetime.timezone.utc)
    message = Message(
        conversation_id=conv_id,
        sender_id=current_user.id,
        content=msg_in.content,
        is_read=False,
        created_at=now
    )
    db.add(message)
    conv.updated_at = now
    db.commit()

    created_iso = message.created_at.isoformat() if message.created_at else now.isoformat()

    # Determine recipient
    recipient_user_id = recruiter_uid if current_user.id == seeker_uid else seeker_uid
    
    # Broadcast via WebSocket if recipient is online and schedule notification DB write in background
    if recipient_user_id:
        await manager.send_personal_message({
            "type": "NEW_MESSAGE",
            "conversation_id": conv_id,
            "message": {
                "id": message.id,
                "conversation_id": conv_id,
                "sender_id": message.sender_id,
                "is_me": False,
                "content": message.content,
                "is_read": False,
                "created_at": created_iso
            }
        }, user_id=recipient_user_id)

        sender_name = current_user.seeker_profile.full_name if current_user.seeker_profile else (current_user.recruiter_profile.full_name if current_user.recruiter_profile else "A user")
        job_title = conv.job.title if conv.job else "a job"
        background_tasks.add_task(_create_message_notification_bg, recipient_user_id, sender_name, job_title, conv_id)

    return {
        "id": message.id,
        "conversation_id": message.conversation_id,
        "sender_id": message.sender_id,
        "is_me": True,
        "content": message.content,
        "is_read": False,
        "created_at": created_iso
    }
