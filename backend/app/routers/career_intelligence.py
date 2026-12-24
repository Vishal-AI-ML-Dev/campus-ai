"""CA-08 AI Career Intelligence & RAG API (/v1/career).

Gate: AI_CAREER_INTELLIGENCE_ENABLED + AI_CAREER_INTELLIGENCE_TENANT_IDS. Off (or
the institute not listed) = every route here is a 404. The tenant is ALWAYS the
authenticated user's institute (no route accepts a tenant id); every query
filters by it and Postgres RLS enforces it again (apply_tenant_guc).

Students: consent, mentor, proof score, skill gap, readiness, roadmaps, résumé
builder, ATS analyzer - always their own records (other ids -> 404).
Institute admin / TPO: knowledge documents, knowledge-base status and AI usage.
Nothing here exposes a student's AI data to staff, and nothing changes CA-07
placement eligibility.
"""

from __future__ import annotations

import copy
import threading
import time
from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import Response as RawResponse
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

import career_client
from app.core.config import settings
from app.core.db import get_db
from app.core.security import apply_tenant_guc
from app.models import (
    AIUsageEvent,
    CareerATSAnalysis,
    CareerKnowledgeChunk,
    CareerKnowledgeDocument,
    CareerMessageAnnotation,
    CareerProofAssessment,
    CareerResumeDraft,
    CareerRoadmap,
    Drive,
    MentorConversation,
    MentorMessage,
    User,
)
from app.routers.audit import record_audit
from app.schemas.career_intelligence import (
    AtsAnalyze,
    ConsentUpdate,
    GoalInput,
    KnowledgeSearch,
    MentorAsk,
    ResumeAssist,
    ResumeCreate,
    ResumeUpdate,
    RoadmapCreate,
    RoadmapStatusUpdate,
    RoadmapTaskCreate,
    RoadmapTaskUpdate,
    RoadmapVersion,
)
from app.services import ai_circuit, ai_governance
from app.services import career_ats as ats
from app.services import career_documents as docs
from app.services import career_intelligence as svc
from app.services import career_rag as rag
from app.services import career_resume as resume
from app.services import career_skills as vocab
from app.services import student_experience
from pagination import Pagination, paginate, pagination_params

router = APIRouter(
    prefix="/career",
    tags=["career-intelligence"],
    dependencies=[Depends(apply_tenant_guc), Depends(svc.require_career)],
)

gate = svc.require_career

# --------------------------------------------------------------------------
# Per-user request limits for AI generation (process-local safety net; the
# durable per-user / per-institute caps are ai_governance's, when enabled).
# --------------------------------------------------------------------------
_RATE = {"mentor": (12, 60), "assist": (10, 60), "ats": (10, 60), "upload": (20, 60)}
_rate_lock = threading.Lock()
_rate_hits: dict[tuple[str, int], deque] = defaultdict(deque)


def _rate_limit(kind: str, user: User) -> None:
    limit, window = _RATE[kind]
    now = time.monotonic()
    with _rate_lock:
        q = _rate_hits[(kind, user.id)]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(status_code=429, detail="Too many requests - please wait a minute.",
                                headers={"Retry-After": str(window)})
        q.append(now)


def _reset_rate_limits() -> None:  # test hook
    with _rate_lock:
        _rate_hits.clear()


def _student(user: User = Depends(gate)) -> User:
    return svc.require_student(user)


def _manager(user: User = Depends(gate)) -> User:
    return svc.require_kb_manager(user)


# --------------------------------------------------------------------------
# Access + consent
# --------------------------------------------------------------------------
@router.get("/access")
def access(user: User = Depends(gate), db: Session = Depends(get_db)) -> dict:
    role = user.role.value if hasattr(user.role, "value") else str(user.role)
    is_student = role == "student"
    return {
        "enabled": True,
        "role": role,
        "student_tools": is_student,
        "knowledge_management": role in ("admin", "tpo"),
        "consent": svc.consent_state(db, user) if is_student else None,
    }


@router.get("/consent")
def get_consent(student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    return svc.consent_state(db, student)


@router.put("/consent")
def put_consent(payload: ConsentUpdate, student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    return svc.set_consent(db, student, payload.ai_processing, payload.profile_context, payload.notice_version)


@router.delete("/data")
def delete_my_data(
    scope: str = Query("ai_history", pattern="^(ai_history|everything)$"),
    student: User = Depends(_student),
    db: Session = Depends(get_db),
) -> dict:
    """Delete saved AI data. ``ai_history`` = conversations, ATS analyses and proof
    history; ``everything`` also deletes résumé drafts and roadmaps. Consent is kept
    (withdraw it separately)."""
    t, sid = student.tenant_id, student.id
    convo_ids = list(db.scalars(select(MentorConversation.id).where(
        MentorConversation.tenant_id == t, MentorConversation.student_id == sid)))
    counts = {"conversations": len(convo_ids)}
    if convo_ids:
        msg_ids = select(MentorMessage.id).where(MentorMessage.tenant_id == t, MentorMessage.conversation_id.in_(convo_ids))
        db.execute(delete(CareerMessageAnnotation).where(CareerMessageAnnotation.tenant_id == t,
                                                         CareerMessageAnnotation.message_id.in_(msg_ids)))
        db.execute(delete(MentorMessage).where(MentorMessage.tenant_id == t, MentorMessage.conversation_id.in_(convo_ids)))
        db.execute(delete(MentorConversation).where(MentorConversation.tenant_id == t, MentorConversation.id.in_(convo_ids)))
    counts["ats_analyses"] = db.execute(delete(CareerATSAnalysis).where(
        CareerATSAnalysis.tenant_id == t, CareerATSAnalysis.student_id == sid)).rowcount
    counts["proof_history"] = db.execute(delete(CareerProofAssessment).where(
        CareerProofAssessment.tenant_id == t, CareerProofAssessment.student_id == sid)).rowcount
    if scope == "everything":
        counts["resume_drafts"] = db.execute(delete(CareerResumeDraft).where(
            CareerResumeDraft.tenant_id == t, CareerResumeDraft.student_id == sid)).rowcount
        counts["roadmaps"] = db.execute(delete(CareerRoadmap).where(
            CareerRoadmap.tenant_id == t, CareerRoadmap.student_id == sid)).rowcount
    record_audit(db, student, "career.data.delete", f"Deleted own CA-08 AI data (scope {scope})", "user", sid)
    db.commit()
    return {"deleted": counts, "scope": scope}


# --------------------------------------------------------------------------
# Goals, proof score, skill gap, readiness
# --------------------------------------------------------------------------
@router.get("/goals")
def goals(_: User = Depends(gate)) -> dict:
    return {"goals": vocab.goal_catalogue(), "custom_allowed": True, "source_label": vocab.REFERENCE_LABEL}


def _proof_out(db: Session, student: User) -> tuple[dict, dict]:
    ev = svc.collect_evidence(db, student)
    return ev, svc.proof_assessment(ev)


@router.get("/proof")
def proof(student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    ev, result = _proof_out(db, student)
    last = db.scalar(select(CareerProofAssessment).where(
        CareerProofAssessment.tenant_id == student.tenant_id, CareerProofAssessment.student_id == student.id)
        .order_by(CareerProofAssessment.id.desc()).limit(1))
    result["last_saved_at"] = last.created_at if last else None
    result["changed_since_last_saved"] = last is None or last.evidence_hash != svc.evidence_hash(ev)
    return result


@router.post("/proof/assess")
def proof_assess(student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    """Save the current assessment to history (only when the evidence changed)."""
    ev, result = _proof_out(db, student)
    digest = svc.evidence_hash(ev)
    last = db.scalar(select(CareerProofAssessment).where(
        CareerProofAssessment.tenant_id == student.tenant_id, CareerProofAssessment.student_id == student.id)
        .order_by(CareerProofAssessment.id.desc()).limit(1))
    saved = False
    if last is None or last.evidence_hash != digest:
        stored = {k: result[k] for k in ("method_version", "skills", "summary", "unverified_claims")}
        db.add(CareerProofAssessment(tenant_id=student.tenant_id, student_id=student.id,
                                     method_version=svc.PROOF_METHOD, evidence_hash=digest, result=stored))
        db.commit()
        saved = True
    return {"saved": saved, **result}


@router.get("/proof/history")
def proof_history(
    response: Response, student: User = Depends(_student), db: Session = Depends(get_db),
    page: Pagination = Depends(pagination_params),
) -> list[dict]:
    stmt = select(CareerProofAssessment).where(
        CareerProofAssessment.tenant_id == student.tenant_id, CareerProofAssessment.student_id == student.id
    ).order_by(CareerProofAssessment.id.desc())
    return [{"id": r.id, "created_at": r.created_at, "method_version": r.method_version, "summary": r.result.get("summary"),
             "skills": [{k: s[k] for k in ("skill", "score", "strength", "confidence")} for s in r.result.get("skills", [])]}
            for r in paginate(db, response, stmt, page)]


def _goal(payload: GoalInput) -> dict:
    return svc.resolve_goal(payload.goal_key, payload.custom_title, payload.custom_skills)


@router.post("/skill-gap")
def skill_gap(payload: GoalInput, student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    goal = _goal(payload)
    _, proof_result = _proof_out(db, student)
    return svc.skill_gap(goal, proof_result)


@router.post("/readiness")
def readiness(payload: GoalInput, student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    goal = _goal(payload)
    ev, proof_result = _proof_out(db, student)
    gap = svc.skill_gap(goal, proof_result)
    return svc.readiness(db, student, goal, ev, proof_result, gap)


# --------------------------------------------------------------------------
# Roadmaps
# --------------------------------------------------------------------------
def _roadmap_out(r: CareerRoadmap) -> dict:
    return {"id": r.id, "goal_key": r.goal_key, "goal_title": r.goal_title, "status": r.status,
            "method_version": r.method_version, "plan": r.plan, "progress": svc.plan_progress(r.plan),
            "version": r.version, "created_at": r.created_at, "updated_at": r.updated_at}


def _own_roadmap(db: Session, student: User, roadmap_id: int) -> CareerRoadmap:
    r = db.scalar(select(CareerRoadmap).where(CareerRoadmap.id == roadmap_id, CareerRoadmap.tenant_id == student.tenant_id,
                                              CareerRoadmap.student_id == student.id))
    if r is None:
        raise svc.not_found("Roadmap")
    return r


def _check_version(row, version: int) -> None:
    if row.version != version:
        raise svc.conflict("This item was changed elsewhere. Reload and try again.")


def _save_plan(db: Session, r: CareerRoadmap, plan: dict) -> dict:
    r.plan = plan
    flag_modified(r, "plan")
    r.version += 1
    r.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(r)
    return _roadmap_out(r)


@router.get("/roadmaps")
def list_roadmaps(student: User = Depends(_student), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(CareerRoadmap).where(CareerRoadmap.tenant_id == student.tenant_id,
                                                  CareerRoadmap.student_id == student.id)
                      .order_by(CareerRoadmap.status.asc(), CareerRoadmap.id.desc()).limit(50))
    return [_roadmap_out(r) for r in rows]


@router.post("/roadmaps", status_code=status.HTTP_201_CREATED)
def create_roadmap(payload: RoadmapCreate, student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    goal = _goal(payload)
    _, proof_result = _proof_out(db, student)
    plan = svc.build_plan(goal, svc.skill_gap(goal, proof_result))
    if goal["key"] is None:
        plan["target_skills"] = goal["core"]
    # One active roadmap at a time: changing the goal archives the previous one.
    for old in db.scalars(select(CareerRoadmap).where(CareerRoadmap.tenant_id == student.tenant_id,
                                                      CareerRoadmap.student_id == student.id, CareerRoadmap.status == "active")):
        old.status = "archived"
        old.version += 1
    r = CareerRoadmap(tenant_id=student.tenant_id, student_id=student.id, goal_key=goal["key"], goal_title=goal["title"],
                      status="active", method_version=svc.ROADMAP_METHOD, plan=plan, version=1)
    db.add(r)
    db.commit()
    db.refresh(r)
    return _roadmap_out(r)


@router.get("/roadmaps/{roadmap_id}")
def get_roadmap(roadmap_id: int, student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    return _roadmap_out(_own_roadmap(db, student, roadmap_id))


def _find_task(plan: dict, key: str) -> dict | None:
    return next((t for m in plan.get("milestones", []) for t in m.get("tasks", []) if t.get("key") == key), None)


@router.patch("/roadmaps/{roadmap_id}/tasks/{task_key:path}")
def update_task(roadmap_id: int, task_key: str, payload: RoadmapTaskUpdate,
                student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    r = _own_roadmap(db, student, roadmap_id)
    _check_version(r, payload.version)
    plan = copy.deepcopy(r.plan)
    task = _find_task(plan, task_key)
    if task is None:
        raise svc.not_found("Task")
    task["done"] = payload.done
    task["done_at"] = datetime.now(timezone.utc).isoformat() if payload.done else None
    return _save_plan(db, r, plan)


@router.post("/roadmaps/{roadmap_id}/tasks", status_code=status.HTTP_201_CREATED)
def add_task(roadmap_id: int, payload: RoadmapTaskCreate, student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    r = _own_roadmap(db, student, roadmap_id)
    _check_version(r, payload.version)
    plan = copy.deepcopy(r.plan)
    own = next((m for m in plan["milestones"] if m["key"] == "m-own"), None)
    if own is None:
        own = {"key": "m-own", "title": "Your tasks and completed work", "tasks": []}
        plan["milestones"].append(own)
    if sum(len(m["tasks"]) for m in plan["milestones"]) >= 150:
        raise svc.unprocessable("A roadmap can have at most 150 tasks.")
    own["tasks"].append(svc._task(f"own:{int(time.time() * 1000)}", payload.title.strip(), payload.detail.strip(),
                                  "custom", None, None, "student"))
    return _save_plan(db, r, plan)


@router.delete("/roadmaps/{roadmap_id}/tasks/{task_key:path}")
def remove_task(roadmap_id: int, task_key: str, version: int = Query(ge=1),
                student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    r = _own_roadmap(db, student, roadmap_id)
    _check_version(r, version)
    plan = copy.deepcopy(r.plan)
    task = _find_task(plan, task_key)
    if task is None:
        raise svc.not_found("Task")
    for m in plan["milestones"]:
        m["tasks"] = [t for t in m["tasks"] if t.get("key") != task_key]
    plan["milestones"] = [m for m in plan["milestones"] if m["tasks"]]
    return _save_plan(db, r, plan)


@router.post("/roadmaps/{roadmap_id}/revise")
def revise_roadmap(roadmap_id: int, payload: RoadmapVersion, student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    """Regenerate from current evidence, keeping completed and own tasks."""
    r = _own_roadmap(db, student, roadmap_id)
    _check_version(r, payload.version)
    if r.goal_key:
        goal = svc.resolve_goal(r.goal_key, None, None)
    else:
        goal = svc.resolve_goal(None, r.goal_title, _custom_skills(r))
    _, proof_result = _proof_out(db, student)
    new_plan = svc.revise_plan(r.plan, svc.build_plan(goal, svc.skill_gap(goal, proof_result)))
    if goal["key"] is None:
        new_plan["target_skills"] = goal["core"]
    return _save_plan(db, r, new_plan)


def _custom_skills(r: CareerRoadmap) -> list[str]:
    skills = r.plan.get("target_skills") if isinstance(r.plan, dict) else None
    if skills:
        return list(skills)
    return sorted({t["skill"] for m in r.plan.get("milestones", []) for t in m.get("tasks", []) if t.get("skill")})


@router.patch("/roadmaps/{roadmap_id}")
def set_roadmap_status(roadmap_id: int, payload: RoadmapStatusUpdate, student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    r = _own_roadmap(db, student, roadmap_id)
    _check_version(r, payload.version)
    if payload.status == "active":
        for old in db.scalars(select(CareerRoadmap).where(CareerRoadmap.tenant_id == student.tenant_id,
                                                          CareerRoadmap.student_id == student.id,
                                                          CareerRoadmap.status == "active", CareerRoadmap.id != r.id)):
            old.status = "archived"
            old.version += 1
    r.status = payload.status
    r.version += 1
    db.commit()
    db.refresh(r)
    return _roadmap_out(r)


@router.delete("/roadmaps/{roadmap_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_roadmap(roadmap_id: int, student: User = Depends(_student), db: Session = Depends(get_db)) -> None:
    db.delete(_own_roadmap(db, student, roadmap_id))
    db.commit()


# --------------------------------------------------------------------------
# AI Career Mentor (grounded)
# --------------------------------------------------------------------------
def _own_conversation(db: Session, student: User, conversation_id: int) -> MentorConversation:
    c = db.get(MentorConversation, conversation_id)
    if c is None or c.tenant_id != student.tenant_id or c.student_id != student.id:
        raise svc.not_found("Conversation")
    return c


def _unavailable(what: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"{what} is unavailable right now. Please try again later.")


@router.post("/mentor/ask")
def mentor_ask(payload: MentorAsk, student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    consent = svc.require_ai_consent(db, student)
    _rate_limit("mentor", student)
    feature = ai_governance.FEATURE_MENTOR
    ai_governance.precheck(feature, tenant_id=student.tenant_id, user_id=student.id)
    if ai_circuit.would_refuse("career_mentor"):
        raise ai_governance.AIRefused(feature, "circuit_open", retry_after=60)
    convo = _own_conversation(db, student, payload.conversation_id) if payload.conversation_id else None
    started = time.perf_counter()
    passages, retrieval_flags = rag.retrieve(db, student, payload.question)
    retrieval_ms = int((time.perf_counter() - started) * 1000)
    ev = svc.collect_evidence(db, student)
    profile = svc.ai_profile_context(ev) if consent["profile_context"] else None
    history = []
    if convo is not None:
        rows = list(db.scalars(select(MentorMessage).where(MentorMessage.tenant_id == student.tenant_id,
                                                           MentorMessage.conversation_id == convo.id)
                               .order_by(MentorMessage.id.desc()).limit(10)))
        history = [{"role": m.role, "content": m.content[:4000]} for m in reversed(rows) if m.role in ("user", "assistant")]
    request = {"question": payload.question, "history": history, "profile": profile,
               "passages": [{k: p[k] for k in ("ref", "title", "page", "section", "text")} for p in passages]}
    raw = career_client.mentor_answer(request, tenant_id=student.tenant_id, user_id=student.id)
    if raw is None or not str(raw.get("answer") or "").strip():
        raise _unavailable("The AI mentor")
    evidenced = {s["canonical"].lower() for s in ev["skills"] if s["status"] == "verified"}
    for p in ev["projects"] + ev["internships"]:
        if p["status"] == "verified":
            evidenced.update(x.lower() for x in vocab.find_skills(p.get("tech_stack", "") + " " + p.get("skills_used", "")))
    result = rag.postprocess(raw, passages, evidenced, profile is not None)
    flags = sorted(set(result["quality_flags"]) | set(retrieval_flags))
    if "knowledge_base_unavailable" in retrieval_flags:
        result["notes"].insert(0, "Your institute's documents could not be searched right now.")
    if result["grounding"] == "general" and not result["answer"].lower().startswith("general guidance"):
        result["notes"].insert(0, rag.GENERAL_NOTE)
    elif result["grounding"] == "insufficient":
        result["notes"].insert(0, rag.INSUFFICIENT_NOTE)
    if convo is None:
        title = " ".join(payload.question.split())
        convo = MentorConversation(tenant_id=student.tenant_id, student_id=student.id,
                                   title=title[:117] + "..." if len(title) > 120 else title)
        db.add(convo)
        db.flush()
    now = datetime.now(timezone.utc)
    db.add(MentorMessage(tenant_id=student.tenant_id, conversation_id=convo.id, role="user", content=payload.question))
    answer_msg = MentorMessage(tenant_id=student.tenant_id, conversation_id=convo.id, role="assistant",
                               content=result["answer"], provider=str(raw.get("provider") or "")[:50] or None)
    db.add(answer_msg)
    db.flush()
    db.add(CareerMessageAnnotation(tenant_id=student.tenant_id, message_id=answer_msg.id, grounding=result["grounding"],
                                   citations=result["citations"], quality_flags={"flags": flags, "notes": result["notes"]},
                                   used_profile_context=result["used_profile_context"]))
    convo.updated_at = now
    db.commit()
    return {
        "conversation_id": convo.id, "message_id": answer_msg.id, "answer": result["answer"],
        "grounding": result["grounding"], "citations": result["citations"], "notes": result["notes"],
        "quality_flags": flags, "used_profile_context": result["used_profile_context"],
        "provider": raw.get("provider"), "retrieval_ms": retrieval_ms,
    }


@router.get("/mentor/conversations")
def list_conversations(
    response: Response, student: User = Depends(_student), db: Session = Depends(get_db),
    page: Pagination = Depends(pagination_params),
) -> list[dict]:
    stmt = select(MentorConversation).where(MentorConversation.tenant_id == student.tenant_id,
                                            MentorConversation.student_id == student.id).order_by(MentorConversation.updated_at.desc())
    return [{"id": c.id, "title": c.title, "created_at": c.created_at, "updated_at": c.updated_at}
            for c in paginate(db, response, stmt, page)]


@router.get("/mentor/conversations/{conversation_id}")
def get_conversation(conversation_id: int, student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    c = _own_conversation(db, student, conversation_id)
    msgs = list(db.scalars(select(MentorMessage).where(MentorMessage.tenant_id == student.tenant_id,
                                                       MentorMessage.conversation_id == c.id).order_by(MentorMessage.id).limit(500)))
    notes = {a.message_id: a for a in db.scalars(select(CareerMessageAnnotation).where(
        CareerMessageAnnotation.tenant_id == student.tenant_id,
        CareerMessageAnnotation.message_id.in_([m.id for m in msgs] or [0])))}
    # Citations of documents deleted since the answer keep their reference but lose the stored snippet;
    # citations of documents re-indexed / re-uploaded since then are marked as possibly outdated.
    cited = {c.get("document_id") for a in notes.values() for c in (a.citations or []) if isinstance(c, dict)}
    alive = dict(db.execute(select(CareerKnowledgeDocument.id, CareerKnowledgeDocument.processing_version).where(
        CareerKnowledgeDocument.tenant_id == student.tenant_id, CareerKnowledgeDocument.id.in_(cited or {0}))).all())

    def _cite(c: dict) -> dict:
        if c.get("document_id") not in alive:
            return {**c, "snippet": "", "document_removed": True}
        version = c.get("processing_version")
        if isinstance(version, int) and alive[c["document_id"]] != version:
            return {**c, "document_updated": True}
        return c

    def _cites(a: CareerMessageAnnotation | None) -> list[dict]:
        if a is None:
            return []
        return [_cite(c) for c in (a.citations or []) if isinstance(c, dict)]

    out = []
    for m in msgs:
        a = notes.get(m.id)
        out.append({"id": m.id, "role": m.role, "content": m.content, "provider": m.provider, "created_at": m.created_at,
                    "grounding": a.grounding if a else None, "citations": _cites(a),
                    "notes": (a.quality_flags or {}).get("notes", []) if a else [],
                    "used_profile_context": a.used_profile_context if a else None})
    return {"id": c.id, "title": c.title, "created_at": c.created_at, "updated_at": c.updated_at, "messages": out}


@router.delete("/mentor/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation_id: int, student: User = Depends(_student), db: Session = Depends(get_db)) -> None:
    c = _own_conversation(db, student, conversation_id)
    msg_ids = select(MentorMessage.id).where(MentorMessage.tenant_id == student.tenant_id, MentorMessage.conversation_id == c.id)
    db.execute(delete(CareerMessageAnnotation).where(CareerMessageAnnotation.tenant_id == student.tenant_id,
                                                     CareerMessageAnnotation.message_id.in_(msg_ids)))
    db.delete(c)
    db.commit()


# --------------------------------------------------------------------------
# Résumé builder
# --------------------------------------------------------------------------
def _resume_out(r: CareerResumeDraft, full: bool = True) -> dict:
    out = {"id": r.id, "title": r.title, "target_role": r.target_role, "template": r.template, "version": r.version,
           "created_at": r.created_at, "updated_at": r.updated_at,
           "unconfirmed_ai_items": resume.unconfirmed_count(r.sections or [])}
    if full:
        out["sections"] = r.sections
    return out


def _own_resume(db: Session, student: User, resume_id: int) -> CareerResumeDraft:
    r = db.scalar(select(CareerResumeDraft).where(CareerResumeDraft.id == resume_id, CareerResumeDraft.tenant_id == student.tenant_id,
                                                  CareerResumeDraft.student_id == student.id))
    if r is None:
        raise svc.not_found("Résumé")
    return r


@router.get("/resumes")
def list_resumes(student: User = Depends(_student), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(CareerResumeDraft).where(CareerResumeDraft.tenant_id == student.tenant_id,
                                                      CareerResumeDraft.student_id == student.id)
                      .order_by(CareerResumeDraft.updated_at.desc(), CareerResumeDraft.id.desc()).limit(50))
    return [_resume_out(r, full=False) for r in rows]


@router.post("/resumes", status_code=status.HTTP_201_CREATED)
def create_resume(payload: ResumeCreate, student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    count = db.scalar(select(func.count()).select_from(CareerResumeDraft).where(
        CareerResumeDraft.tenant_id == student.tenant_id, CareerResumeDraft.student_id == student.id))
    if count >= 20:
        raise svc.unprocessable("You can keep at most 20 résumé versions. Delete an old one first.")
    ev = svc.collect_evidence(db, student)
    try:
        academic = student_experience.academic_profile(db, student)
    except Exception:  # noqa: BLE001 - academic records are optional for a résumé
        academic = None
    sections = resume.build_sections(db, student, ev, payload.include_unverified, academic)
    r = CareerResumeDraft(tenant_id=student.tenant_id, student_id=student.id, title=payload.title.strip(),
                          target_role=payload.target_role, template=payload.template, sections=sections, version=1)
    db.add(r)
    db.commit()
    db.refresh(r)
    return _resume_out(r)


@router.get("/resumes/{resume_id}")
def get_resume(resume_id: int, student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    return _resume_out(_own_resume(db, student, resume_id))


@router.put("/resumes/{resume_id}")
def update_resume(resume_id: int, payload: ResumeUpdate, student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    r = _own_resume(db, student, resume_id)
    _check_version(r, payload.version)
    try:
        records = resume.record_fields(svc.collect_evidence(db, student))
        sections = resume.validate_sections(db, student, payload.sections, records)
    except resume.ResumeError as exc:
        raise svc.unprocessable(str(exc)) from None
    r.title = payload.title.strip()
    r.target_role = payload.target_role
    r.template = payload.template
    r.sections = sections
    r.version += 1
    r.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(r)
    return _resume_out(r)


@router.post("/resumes/{resume_id}/duplicate", status_code=status.HTTP_201_CREATED)
def duplicate_resume(resume_id: int, student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    src = _own_resume(db, student, resume_id)
    count = db.scalar(select(func.count()).select_from(CareerResumeDraft).where(
        CareerResumeDraft.tenant_id == student.tenant_id, CareerResumeDraft.student_id == student.id))
    if count >= 20:
        raise svc.unprocessable("You can keep at most 20 résumé versions. Delete an old one first.")
    r = CareerResumeDraft(tenant_id=student.tenant_id, student_id=student.id, title=f"{src.title} (copy)"[:150],
                          target_role=src.target_role, template=src.template, sections=src.sections, version=1)
    db.add(r)
    db.commit()
    db.refresh(r)
    return _resume_out(r)


@router.delete("/resumes/{resume_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_resume(resume_id: int, student: User = Depends(_student), db: Session = Depends(get_db)) -> None:
    db.delete(_own_resume(db, student, resume_id))
    db.commit()


@router.post("/resumes/{resume_id}/assist")
def resume_assist(resume_id: int, payload: ResumeAssist, student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    """AI wording suggestion for ONE entry. Never saved automatically; new factual
    claims are listed and must be confirmed by the student before they count."""
    svc.require_ai_consent(db, student)
    _rate_limit("assist", student)
    r = _own_resume(db, student, resume_id)
    item = resume.find_item(r.sections or [], payload.section_key, payload.item_id)
    if item is None:
        raise svc.not_found("Résumé entry")
    fields = dict(item.get("fields") or {})
    if payload.section_key == "summary":
        sections = r.sections or []
        skills = [i["fields"].get("name") for s in sections if s["key"] == "skills" for i in s["items"] if resume._printable(i)]
        projects = [i["fields"].get("title") for s in sections if s["key"] == "projects" for i in s["items"] if resume._printable(i)]
        facts = {"current_summary": fields.get("text", ""), "skills": [x for x in skills if x][:30],
                 "projects": [x for x in projects if x][:10], "target_role": r.target_role}
        text, kind = fields.get("text", ""), "summary"
    else:
        facts = {k: v for k, v in fields.items() if v}
        text = fields.get("description", "")
        kind = "description"
    if not any(str(v).strip() for v in facts.values() if v):
        raise svc.unprocessable("Add some details to this entry first - AI only rewords facts you provide.")
    raw = career_client.resume_rewrite({"kind": kind, "style": payload.style, "target_role": r.target_role,
                                        "facts": facts, "text": text},
                                       tenant_id=student.tenant_id, user_id=student.id)
    if raw is None or not str(raw.get("suggestion") or "").strip():
        raise _unavailable("AI writing help")
    suggestion = str(raw["suggestion"]).strip()
    facts_text = " ".join(str(v) if not isinstance(v, list) else " ".join(map(str, v)) for v in facts.values() if v)
    claims = resume.new_claims(suggestion, facts_text)
    return {"suggestion": suggestion, "new_claims": claims, "requires_confirmation": bool(claims),
            "label": "AI suggestion - review before using", "provider": raw.get("provider"),
            "field": "text" if kind == "summary" else "description"}


@router.get("/resumes/{resume_id}/pdf")
def resume_pdf(resume_id: int, student: User = Depends(_student), db: Session = Depends(get_db)) -> RawResponse:
    r = _own_resume(db, student, resume_id)
    try:
        data = resume.render_pdf(r.sections or [], r.template, date.today())
    except resume.ResumeError:
        raise _unavailable("PDF export") from None
    safe = "".join(ch if ch.isalnum() else "-" for ch in r.title.lower()).strip("-")[:50] or "resume"
    return RawResponse(content=data, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{safe}.pdf"', "Cache-Control": "no-store, private",
        "X-Content-Type-Options": "nosniff"})


# --------------------------------------------------------------------------
# ATS analyzer
# --------------------------------------------------------------------------
def _open_drive(db: Session, student: User, drive_id: int) -> Drive:
    d = db.scalar(select(Drive).where(Drive.id == drive_id, Drive.tenant_id == student.tenant_id, Drive.is_open.is_(True)))
    if d is None:
        raise svc.not_found("Placement drive")
    return d


@router.get("/ats/drives")
def ats_drives(student: User = Depends(_student), db: Session = Depends(get_db)) -> list[dict]:
    """Open placement drives of the student's institute that have a job description."""
    rows = db.scalars(select(Drive).where(Drive.tenant_id == student.tenant_id, Drive.is_open.is_(True),
                                          Drive.description.is_not(None)).order_by(Drive.created_at.desc()).limit(50))
    return [{"id": d.id, "company_name": d.company_name, "role_title": d.role_title} for d in rows if (d.description or "").strip()]


def _ats_out(a: CareerATSAnalysis, full: bool = True) -> dict:
    out = {"id": a.id, "job_title": a.job_title, "score": a.score, "method_version": a.method_version,
           "resume_draft_id": a.resume_draft_id, "drive_id": a.drive_id, "created_at": a.created_at}
    if full:
        out.update(result=a.result, ai_advice=a.ai_advice, job_description=a.job_description)
    return out


@router.post("/ats/analyze", status_code=status.HTTP_201_CREATED)
def ats_analyze(payload: AtsAnalyze, student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    _rate_limit("ats", student)
    draft = None
    if payload.resume_draft_id is not None:
        draft = _own_resume(db, student, payload.resume_draft_id)
        resume_text = resume.render_text(draft.sections or [])
        sections = resume.section_texts(draft.sections or [])
    else:
        resume_text = (payload.resume_text or "").strip()
        sections = None
    if len(resume_text) < 50:
        raise svc.unprocessable("Choose a résumé draft or paste at least a few lines of résumé text.")
    drive = None
    if payload.drive_id is not None:
        drive = _open_drive(db, student, payload.drive_id)
        jd = (drive.description or "").strip()
        title = f"{drive.role_title} - {drive.company_name}"
        if drive.required_skills:
            jd = f"{jd}\nRequired skills: {drive.required_skills}"
    else:
        jd = (payload.job_description or "").strip()
        title = (payload.job_title or "").strip() or "Job description"
    if len(jd) < 50:
        raise svc.unprocessable("The job description is too short to analyse (at least 50 characters).")
    result = ats.analyze(resume_text, jd, sections)
    advice = None
    if payload.include_ai_advice:
        svc.require_ai_consent(db, student)
        raw = career_client.ats_advice({"resume_text": resume_text[:20000], "job_description": jd[:20000],
                                        "matched_skills": result["matched_skills"],
                                        "missing_skills": result["missing_required_skills"] + result["missing_preferred_skills"]},
                                       tenant_id=student.tenant_id, user_id=student.id)
        if raw is not None and raw.get("suggestions"):
            advice = {"label": "AI-generated advice (not part of the score)", "suggestions": raw["suggestions"],
                      "provider": raw.get("provider")}
        else:
            advice = {"label": "AI advice unavailable", "suggestions": [], "unavailable": True}
    a = CareerATSAnalysis(tenant_id=student.tenant_id, student_id=student.id,
                          resume_draft_id=draft.id if draft else None, drive_id=drive.id if drive else None,
                          job_title=title[:200], job_description=jd[:20000], method_version=ats.ATS_METHOD,
                          score=result["score"], result=result, ai_advice=advice)
    db.add(a)
    db.commit()
    db.refresh(a)
    return _ats_out(a)


@router.get("/ats/analyses")
def list_ats(response: Response, student: User = Depends(_student), db: Session = Depends(get_db),
             page: Pagination = Depends(pagination_params)) -> list[dict]:
    stmt = select(CareerATSAnalysis).where(CareerATSAnalysis.tenant_id == student.tenant_id,
                                           CareerATSAnalysis.student_id == student.id).order_by(CareerATSAnalysis.id.desc())
    return [_ats_out(a, full=False) for a in paginate(db, response, stmt, page)]


def _own_ats(db: Session, student: User, analysis_id: int) -> CareerATSAnalysis:
    a = db.scalar(select(CareerATSAnalysis).where(CareerATSAnalysis.id == analysis_id, CareerATSAnalysis.tenant_id == student.tenant_id,
                                                  CareerATSAnalysis.student_id == student.id))
    if a is None:
        raise svc.not_found("Analysis")
    return a


@router.get("/ats/analyses/{analysis_id}")
def get_ats(analysis_id: int, student: User = Depends(_student), db: Session = Depends(get_db)) -> dict:
    return _ats_out(_own_ats(db, student, analysis_id))


@router.delete("/ats/analyses/{analysis_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_ats(analysis_id: int, student: User = Depends(_student), db: Session = Depends(get_db)) -> None:
    db.delete(_own_ats(db, student, analysis_id))
    db.commit()


# --------------------------------------------------------------------------
# Knowledge management (institute admin / TPO)
# --------------------------------------------------------------------------
def _doc_out(d: CareerKnowledgeDocument) -> dict:
    return {"id": d.id, "title": d.title, "category": d.category, "description": d.description, "filename": d.filename,
            "file_type": d.file_type, "size_bytes": d.size_bytes, "status": d.status, "error_message": d.error_message,
            "page_count": d.page_count, "char_count": d.char_count, "chunk_count": d.chunk_count,
            "processing_version": d.processing_version, "embed_model": d.embed_model, "attempts": d.attempts,
            "original_stored": bool(d.storage_path), "uploaded_by_id": d.uploaded_by_id, "created_at": d.created_at,
            "updated_at": d.updated_at, "indexed_at": d.indexed_at, "can_retry": rag.can_retry(d)}


def _own_doc(db: Session, user: User, document_id: int) -> CareerKnowledgeDocument:
    d = rag.get_document(db, user.tenant_id, document_id)
    if d is None:
        raise svc.not_found("Document")
    return d


@router.get("/knowledge/documents")
def list_documents(
    response: Response,
    status_filter: str | None = Query(default=None, alias="status", pattern="^(uploaded|processing|indexed|failed)$"),
    category: str | None = Query(default=None, max_length=40),
    q: str | None = Query(default=None, max_length=100),
    user: User = Depends(_manager), db: Session = Depends(get_db), page: Pagination = Depends(pagination_params),
) -> list[dict]:
    stmt = select(CareerKnowledgeDocument).where(CareerKnowledgeDocument.tenant_id == user.tenant_id)
    if status_filter:
        stmt = stmt.where(CareerKnowledgeDocument.status == status_filter)
    if category:
        stmt = stmt.where(CareerKnowledgeDocument.category == category)
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(CareerKnowledgeDocument.title.ilike(like, escape="\\") | CareerKnowledgeDocument.filename.ilike(like, escape="\\"))
    stmt = stmt.order_by(CareerKnowledgeDocument.updated_at.desc(), CareerKnowledgeDocument.id.desc())
    return [_doc_out(d) for d in paginate(db, response, stmt, page)]


@router.post("/knowledge/documents", status_code=status.HTTP_201_CREATED)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    title: str = Form(min_length=1, max_length=200),
    category: str = Form(max_length=40),
    description: str | None = Form(default=None, max_length=500),
    user: User = Depends(_manager), db: Session = Depends(get_db),
) -> dict:
    _rate_limit("upload", user)
    data = await file.read(int(settings.CAREER_KNOWLEDGE_MAX_BYTES) + 1)
    try:
        doc, needs_index = rag.create_document(db, user, filename=file.filename or "", data=data, title=title.strip(),
                                               category=category, description=(description or "").strip() or None)
    except docs.DocumentRejected as exc:
        raise svc.unprocessable(str(exc)) from None
    except FileExistsError as exc:
        raise svc.conflict(f"This file is already in the knowledge base (document {exc.args[0]}).") from None
    if needs_index:
        rag.enqueue_index(background_tasks, doc)
    return _doc_out(doc)


@router.get("/knowledge/documents/{document_id}")
def get_document(document_id: int, user: User = Depends(_manager), db: Session = Depends(get_db)) -> dict:
    d = _own_doc(db, user, document_id)
    preview = list(db.scalars(select(CareerKnowledgeChunk).where(CareerKnowledgeChunk.tenant_id == user.tenant_id,
                                                                 CareerKnowledgeChunk.document_id == d.id)
                              .order_by(CareerKnowledgeChunk.chunk_index).limit(5)))
    return _doc_out(d) | {"preview": [{"chunk_index": c.chunk_index, "page": c.page, "section": c.section,
                                       "text": c.text[:400]} for c in preview]}


@router.post("/knowledge/documents/{document_id}/retry")
def retry_document(document_id: int, background_tasks: BackgroundTasks, user: User = Depends(_manager), db: Session = Depends(get_db)) -> dict:
    d = _own_doc(db, user, document_id)
    if not rag.can_retry(d):
        raise svc.conflict("Only failed (or stuck) documents with extracted text can be retried; "
                           "a document whose extraction failed must be uploaded again.")
    rag.schedule_index(db, d, background_tasks)
    record_audit(db, user, "career.knowledge.retry", f"Retried indexing of '{d.title}'", "career_knowledge_document", d.id)
    db.commit()
    return _doc_out(d)


@router.post("/knowledge/documents/{document_id}/reprocess")
def reprocess_document(document_id: int, background_tasks: BackgroundTasks, user: User = Depends(_manager), db: Session = Depends(get_db)) -> dict:
    d = _own_doc(db, user, document_id)
    if d.status != "indexed" or d.chunk_count <= 0:
        raise svc.conflict("Only indexed documents can be re-processed.")
    rag.schedule_index(db, d, background_tasks)
    record_audit(db, user, "career.knowledge.reprocess", f"Re-indexed '{d.title}'", "career_knowledge_document", d.id)
    db.commit()
    return _doc_out(d)


@router.delete("/knowledge/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: int, user: User = Depends(_manager), db: Session = Depends(get_db)) -> None:
    d = _own_doc(db, user, document_id)
    try:
        rag.delete_document(db, user, d)
    except career_client.KnowledgeBaseUnavailable:
        raise _unavailable("The knowledge base (vectors could not be removed, nothing was deleted)") from None


@router.post("/knowledge/reindex")
def reindex_all(background_tasks: BackgroundTasks, user: User = Depends(_manager), db: Session = Depends(get_db)) -> dict:
    """Re-embed every document with extracted text (after an embedding-model change)."""
    rows = list(db.scalars(select(CareerKnowledgeDocument).where(
        CareerKnowledgeDocument.tenant_id == user.tenant_id, CareerKnowledgeDocument.chunk_count > 0,
        CareerKnowledgeDocument.status.in_(("indexed", "failed"))).limit(500)))
    for d in rows:
        rag.schedule_index(db, d, background_tasks)
    record_audit(db, user, "career.knowledge.reindex", f"Queued re-indexing of {len(rows)} document(s)", "tenant", user.tenant_id)
    db.commit()
    return {"queued": len(rows)}


@router.get("/knowledge/status")
def knowledge_status(user: User = Depends(_manager), db: Session = Depends(get_db)) -> dict:
    worker = career_client.kb_status(user.tenant_id)
    return {
        "documents": rag.status_counts(db, user.tenant_id),
        "vector_store": worker if worker is not None else {"ready": False, "error": "unreachable"},
        "settings": {"chunk_size": settings.CAREER_CHUNK_SIZE, "chunk_overlap": settings.CAREER_CHUNK_OVERLAP,
                     "top_k": settings.CAREER_RAG_TOP_K, "min_score": settings.CAREER_RAG_MIN_SCORE,
                     "max_upload_mb": round(settings.CAREER_KNOWLEDGE_MAX_BYTES / (1024 * 1024), 1),
                     "allowed_types": list(docs.ALLOWED_TYPES), "categories": list(docs.CATEGORIES)},
    }


@router.post("/knowledge/search")
def knowledge_search(payload: KnowledgeSearch, user: User = Depends(_manager), db: Session = Depends(get_db)) -> dict:
    """Staff check of what students' questions would retrieve (own institute only)."""
    passages, flags = rag.retrieve(db, user, payload.query)
    return {"passages": [{k: p[k] for k in ("ref", "document_id", "title", "page", "section", "score")}
                         | {"snippet": p["text"][:400]} for p in passages], "flags": flags}


@router.get("/knowledge/usage")
def ai_usage(days: int = Query(30, ge=1, le=90), user: User = Depends(_manager), db: Session = Depends(get_db)) -> dict:
    """Content-free AI usage of the institute (ledger rows exist while AI governance is on)."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = db.execute(
        select(AIUsageEvent.feature, AIUsageEvent.step, AIUsageEvent.outcome, func.count(),
               func.avg(AIUsageEvent.latency_ms), func.sum(AIUsageEvent.input_tokens), func.sum(AIUsageEvent.output_tokens),
               func.sum(AIUsageEvent.cost_micros), func.max(AIUsageEvent.cost_currency))
        .where(AIUsageEvent.tenant_id == user.tenant_id, AIUsageEvent.created_at >= since,
               AIUsageEvent.feature.in_((ai_governance.FEATURE_MENTOR, ai_governance.FEATURE_RESUME, ai_governance.FEATURE_ATS)))
        .group_by(AIUsageEvent.feature, AIUsageEvent.step, AIUsageEvent.outcome)
    ).all()
    return {
        "days": days,
        "governance_enabled": ai_governance.enabled(),
        "note": None if ai_governance.enabled() else "AI governance is off, so no usage is recorded.",
        "rows": [{"feature": f, "step": s, "outcome": o, "calls": int(n), "avg_latency_ms": round(float(lat or 0)),
                  "input_tokens": int(i or 0), "output_tokens": int(out or 0),
                  "cost": (round(int(c) / 1_000_000, 4) if c is not None else None), "currency": cur}
                 for f, s, o, n, lat, i, out, c, cur in rows],
    }
