"""Phase 3: job alerts limited to the seeker's area (range or districts), AI-reviewed, sent once."""
import json
import re
import uuid
import pytest
from starlette.testclient import TestClient

from app.main import app
from app.database import SessionLocal
from app.ai.llm_client import LLMService, llm_service
from app.models.models import (
    User, UserRole, JobSeekerProfile, RecruiterProfile, Company, Job, Notification, NotificationPreference,
)
from app.auth.security import create_access_token, hash_password
from app.services import job_alert_service as alerts
from app.services.matching_service import compute_hybrid_match

client = TestClient(app)

MIRPUR = (23.8071, 90.3686)
UTTARA = (23.8759, 90.3795)       # ~7.7 km from Mirpur
AGRABAD = (22.3247, 91.8123)      # Chattogram
SKILLS = ["Python", "FastAPI", "SQL", "PostgreSQL"]
RUN = uuid.uuid4().hex[:8]


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def db():
    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture
def world(db):
    """Creates a recruiter/company and a factory for seekers and jobs; removes them afterwards."""
    created_users, created_jobs = [], []

    company = Company(name=f"Alert Test Co {RUN}")
    db.add(company)
    db.commit()
    rec_user = User(email=f"alert_rec_{uuid.uuid4().hex[:8]}@example.com", role=UserRole.RECRUITER,
                    password_hash=hash_password("Secret123!"), is_active=True, is_verified=True)
    db.add(rec_user)
    db.commit()
    recruiter = RecruiterProfile(user_id=rec_user.id, company_id=company.id, full_name="Alert Recruiter")
    db.add(recruiter)
    db.commit()
    created_users.append(rec_user)

    def make_seeker(headline, mode="RADIUS", districts=None, radius=5.0, coords=MIRPUR,
                    location="Mirpur, Dhaka", threshold=50.0, skills=SKILLS, active=True):
        user = User(email=f"alert_seeker_{uuid.uuid4().hex[:8]}@example.com", role=UserRole.JOB_SEEKER,
                    password_hash=hash_password("Secret123!"), is_active=active, is_verified=True)
        db.add(user)
        db.commit()
        seeker = JobSeekerProfile(
            user_id=user.id, full_name="Secret Person Name", phone="01711111111",
            headline=f"{headline} {RUN}", skills=json.dumps(skills),
            education=json.dumps([{"degree": "BSc in Computer Science", "university": "DIU"}]),
            preferred_job_types=json.dumps(["Full-time", "Internship"]),
            preferred_location_name=location, preferred_latitude=coords[0], preferred_longitude=coords[1],
            alert_mode=mode, alert_districts=json.dumps(districts or []), alert_radius_km=radius,
            min_match_score=threshold, profile_completed=True,
        )
        db.add(seeker)
        db.commit()
        created_users.append(user)
        return seeker

    def make_job(location="Mirpur 10, Dhaka", district="Dhaka", coords=MIRPUR, status="ACTIVE",
                 is_remote=False, title="Python Backend Developer"):
        job = Job(
            recruiter_id=recruiter.id, company_id=company.id, title=title,
            description="Build REST APIs with Python, FastAPI and PostgreSQL.",
            requirements="Python, FastAPI, SQL", job_type="Full-time",
            location_name=location, district=district, latitude=coords[0], longitude=coords[1],
            is_remote=is_remote, required_skills=json.dumps(["Python", "FastAPI"]),
            preferred_skills=json.dumps(["PostgreSQL"]), status=status,
        )
        db.add(job)
        db.commit()
        created_jobs.append(job)
        return job

    yield {"seeker": make_seeker, "job": make_job, "recruiter_user": rec_user, "company": company}

    db.rollback()
    for job in created_jobs:
        # Alerts may have gone to any seeker in the database: remove all of them for test jobs
        db.query(Notification).filter(Notification.link == f"/jobs/{job.id}").delete(synchronize_session=False)
        db.query(Job).filter(Job.id == job.id).delete(synchronize_session=False)
    for user in created_users:
        db.query(Notification).filter(Notification.user_id == user.id).delete(synchronize_session=False)
        db.query(NotificationPreference).filter(NotificationPreference.user_id == user.id).delete(synchronize_session=False)
        db.query(JobSeekerProfile).filter(JobSeekerProfile.user_id == user.id).delete(synchronize_session=False)
        db.query(RecruiterProfile).filter(RecruiterProfile.user_id == user.id).delete(synchronize_session=False)
        db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
    db.query(Company).filter(Company.id == company.id).delete(synchronize_session=False)
    db.commit()


def alerts_for(db, seeker, job=None):
    db.expire_all()
    query = db.query(Notification).filter(
        Notification.user_id == seeker.user_id,
        Notification.type.in_(alerts.ALERT_NOTIFICATION_TYPES),
    )
    if job is not None:
        query = query.filter(Notification.link == f"/jobs/{job.id}")
    return query.all()


@pytest.fixture
def no_ai(monkeypatch):
    monkeypatch.setattr(LLMService, "is_available", property(lambda self: False))


@pytest.fixture
def fake_ai(monkeypatch):
    """AI approves candidates/jobs whose JSON contains 'AI-YES' and records every prompt."""
    prompts = []

    def fake_generate_json(prompt, system_instruction=""):
        prompts.append(prompt)
        block = prompt.split("CANDIDATES:\n", 1)[1] if "CANDIDATES:\n" in prompt else prompt.split("JOBS:\n", 1)[1]
        items = json.loads(block.split("\n\n", 1)[0])
        whole_prompt_yes = "CANDIDATES:\n" not in prompt and "AI-YES" in prompt.split("JOBS:\n", 1)[0]
        return {"results": [
            {"id": item["id"],
             "match": whole_prompt_yes or "AI-YES" in json.dumps(item),
             "reason": f"AI says fit for {item['id']}"}
            for item in items
        ]}

    monkeypatch.setattr(LLMService, "is_available", property(lambda self: True))
    monkeypatch.setattr(llm_service, "generate_json", fake_generate_json)
    return prompts


# ---------------------------------------------------------------------------
# Area rules
# ---------------------------------------------------------------------------

def test_radius_mode_area(world):
    seeker = world["seeker"]("radius", mode="RADIUS", radius=5.0, coords=MIRPUR)
    assert alerts.check_alert_area(seeker, world["job"](coords=MIRPUR))["in_area"] is True
    far = alerts.check_alert_area(seeker, world["job"](location="Uttara, Dhaka", coords=UTTARA))
    assert far["in_area"] is False and far["distance_km"] > 5


def test_district_mode_area(world):
    seeker = world["seeker"]("district", mode="DISTRICT", districts=["Dhaka", "Gazipur"], coords=AGRABAD)
    # Distance does not matter in district mode
    assert alerts.check_alert_area(seeker, world["job"](location="Uttara, Dhaka", coords=UTTARA))["in_area"] is True
    ctg = alerts.check_alert_area(seeker, world["job"](location="Agrabad", district="Chattogram", coords=AGRABAD))
    assert ctg["in_area"] is False
    assert ctg["label"] == "in Chattogram"


def test_district_mode_without_districts_uses_preferred_location(world):
    seeker = world["seeker"]("district-empty", mode="DISTRICT", districts=[], location="Savar, Dhaka")
    assert alerts.check_alert_area(seeker, world["job"]())["in_area"] is True
    assert alerts.check_alert_area(seeker, world["job"](location="Agrabad", district="Chattogram", coords=AGRABAD))["in_area"] is False


def test_remote_job_follows_area_rule(world):
    seeker = world["seeker"]("remote", mode="RADIUS", radius=5.0)
    remote_far = world["job"](location="Agrabad, Chattogram", district="Chattogram", coords=AGRABAD, is_remote=True)
    assert alerts.check_alert_area(seeker, remote_far)["in_area"] is False


# ---------------------------------------------------------------------------
# Decision rules
# ---------------------------------------------------------------------------

def test_decide_alert():
    assert alerts.decide_alert(80, 70, None) == (True, "", False)
    assert alerts.decide_alert(65, 70, None) == (False, "", False)
    assert alerts.decide_alert(65, 70, (True, "Good fit")) == (True, "Good fit", True)
    assert alerts.decide_alert(95, 70, (False, "Wrong role")) == (False, "Wrong role", True)


def test_parse_ai_results_ignores_malformed_entries():
    parsed = alerts._parse_ai_results({"results": [
        {"id": "c1", "match": True, "reason": "ok"},
        {"id": "c1", "match": False, "reason": "duplicate ignored"},
        {"id": "c2", "match": "yes"},          # not a boolean
        {"id": "c9", "match": True},           # unknown id
        "garbage",
    ]}, ["c1", "c2"])
    assert parsed == {"c1": (True, "ok")}
    assert alerts._parse_ai_results(None, ["c1"]) == {}


# ---------------------------------------------------------------------------
# Job posted -> seekers alerted
# ---------------------------------------------------------------------------

def test_job_alerts_respect_area_without_ai(db, world, no_ai):
    near = world["seeker"]("near", mode="RADIUS", radius=5.0, coords=MIRPUR)
    far = world["seeker"]("far", mode="RADIUS", radius=5.0, coords=UTTARA, location="Uttara, Dhaka")
    in_dhaka = world["seeker"]("dhaka", mode="DISTRICT", districts=["Dhaka"], coords=AGRABAD)
    in_ctg = world["seeker"]("ctg", mode="DISTRICT", districts=["Chattogram"], coords=MIRPUR)
    job = world["job"]()

    alerts.notify_seekers_for_job(job.id)

    assert len(alerts_for(db, near, job)) == 1
    assert len(alerts_for(db, in_dhaka, job)) == 1
    assert alerts_for(db, far, job) == []
    assert alerts_for(db, in_ctg, job) == []

    notif = alerts_for(db, in_dhaka, job)[0]
    data = json.loads(notif.data_json)
    assert "in Dhaka" in notif.title
    assert data["alert_mode"] == "DISTRICT" and data["district"] == "Dhaka" and data["ai_reviewed"] is False
    assert "km away" in alerts_for(db, near, job)[0].title


def test_job_alerts_are_not_duplicated(db, world, no_ai):
    seeker = world["seeker"]("dup", mode="DISTRICT", districts=["Dhaka"])
    job = world["job"]()
    alerts.notify_seekers_for_job(job.id)
    alerts.notify_seekers_for_job(job.id)
    alerts.notify_matching_jobs_for_seeker(seeker.id)
    assert len(alerts_for(db, seeker, job)) == 1


def test_low_score_not_alerted_without_ai(db, world, no_ai):
    seeker = world["seeker"]("picky", mode="DISTRICT", districts=["Dhaka"], threshold=99.0)
    job = world["job"]()
    alerts.notify_seekers_for_job(job.id)
    assert alerts_for(db, seeker, job) == []


def test_in_app_alerts_off_means_no_alert(db, world, no_ai):
    seeker = world["seeker"]("muted", mode="DISTRICT", districts=["Dhaka"])
    db.add(NotificationPreference(user_id=seeker.user_id, in_app_alerts=False))
    db.commit()
    job = world["job"]()
    alerts.notify_seekers_for_job(job.id)
    assert alerts_for(db, seeker, job) == []


def test_inactive_user_and_closed_job_not_alerted(db, world, no_ai):
    inactive = world["seeker"]("inactive", mode="DISTRICT", districts=["Dhaka"], active=False)
    active = world["seeker"]("active", mode="DISTRICT", districts=["Dhaka"])
    alerts.notify_seekers_for_job(world["job"]().id)
    assert alerts_for(db, inactive) == []

    closed = world["job"](status="CLOSED")
    assert alerts.notify_seekers_for_job(closed.id) == 0
    assert alerts_for(db, active, closed) == []


def test_match_records_stored_for_everyone(db, world, no_ai):
    from app.models.models import MatchRecord
    far = world["seeker"]("record", mode="DISTRICT", districts=["Sylhet"])
    job = world["job"]()
    alerts.notify_seekers_for_job(job.id)
    record = db.query(MatchRecord).filter(MatchRecord.job_id == job.id, MatchRecord.seeker_id == far.id).first()
    assert record is not None and record.match_score > 0
    assert alerts_for(db, far, job) == []


# ---------------------------------------------------------------------------
# AI review
# ---------------------------------------------------------------------------

def test_ai_decides_for_in_area_candidates(db, world, fake_ai):
    approved = world["seeker"]("AI-YES approved", mode="DISTRICT", districts=["Dhaka"])
    rejected = world["seeker"]("rejected", mode="DISTRICT", districts=["Dhaka"])
    outside = world["seeker"]("AI-YES outside", mode="DISTRICT", districts=["Sylhet"])
    job = world["job"]()

    alerts.notify_seekers_for_job(job.id)

    sent = alerts_for(db, approved, job)
    assert len(sent) == 1
    data = json.loads(sent[0].data_json)
    assert data["ai_reviewed"] is True and data["ai_reason"].startswith("AI says fit")
    assert "AI says fit" in sent[0].message
    assert alerts_for(db, rejected, job) == []   # AI said no, even though the local score passes
    assert alerts_for(db, outside, job) == []    # never reaches the AI: outside the area


def test_ai_can_approve_just_below_threshold(db, world, fake_ai):
    probe = world["seeker"]("AI-YES probe", mode="DISTRICT", districts=["Dhaka"])
    job = world["job"]()
    score = compute_hybrid_match(alerts.seeker_to_dict(probe), alerts.job_to_dict(job))["match_score"]

    probe.min_match_score = score + 5          # within the 10-point AI margin
    db.commit()
    alerts.notify_seekers_for_job(job.id)
    assert len(alerts_for(db, probe, job)) == 1


def test_ai_failure_falls_back_to_local_score(db, world, monkeypatch):
    monkeypatch.setattr(LLMService, "is_available", property(lambda self: True))
    monkeypatch.setattr(llm_service, "generate_json", lambda *a, **k: None)
    seeker = world["seeker"]("fallback", mode="DISTRICT", districts=["Dhaka"], threshold=50.0)
    job = world["job"]()
    alerts.notify_seekers_for_job(job.id)
    sent = alerts_for(db, seeker, job)
    assert len(sent) == 1 and json.loads(sent[0].data_json)["ai_reviewed"] is False


def test_ai_prompt_has_no_personal_details(db, world, fake_ai):
    world["seeker"]("AI-YES privacy", mode="DISTRICT", districts=["Dhaka"])
    alerts.notify_seekers_for_job(world["job"]().id)
    joined = "\n".join(fake_ai)
    assert "Secret Person Name" not in joined
    assert "01711111111" not in joined
    assert not re.search(r"alert_seeker_\w+@example\.com", joined)
    assert f"AI-YES privacy {RUN}" in joined


# ---------------------------------------------------------------------------
# Seeker-side triggers through the API
# ---------------------------------------------------------------------------

def _auth(user_id, role):
    return {"Authorization": f"Bearer {create_access_token(user_id, role=role)}"}


def test_changing_alert_area_alerts_about_existing_jobs(db, world, no_ai):
    seeker = world["seeker"]("mover", mode="DISTRICT", districts=["Sylhet"])
    job = world["job"]()
    alerts.notify_seekers_for_job(job.id)
    assert alerts_for(db, seeker, job) == []

    res = client.put("/api/v1/seekers/profile", json={"alert_districts": ["Dhaka"]},
                     headers=_auth(seeker.user_id, UserRole.JOB_SEEKER))
    assert res.status_code == 200
    assert len(alerts_for(db, seeker, job)) == 1


def test_unrelated_profile_change_does_not_run_alerts(db, world, no_ai, monkeypatch):
    seeker = world["seeker"]("phone-change", mode="DISTRICT", districts=["Dhaka"])
    calls = []
    monkeypatch.setattr("app.api.seekers.notify_matching_jobs_for_seeker", lambda seeker_id: calls.append(seeker_id))
    res = client.put("/api/v1/seekers/profile", json={"phone": "01800000000"},
                     headers=_auth(seeker.user_id, UserRole.JOB_SEEKER))
    assert res.status_code == 200
    assert calls == []


def test_posting_job_through_api_sends_alerts(db, world, no_ai):
    seeker = world["seeker"]("api-post", mode="DISTRICT", districts=["Gazipur"])
    res = client.post("/api/v1/jobs/", json={
        "title": "Python Backend Developer", "description": "Build REST APIs with Python, FastAPI and PostgreSQL.",
        "location_name": "Tongi", "district": "Gazipur",
        "required_skills": ["Python", "FastAPI"], "preferred_skills": ["PostgreSQL"], "job_type": "Full-time",
    }, headers=_auth(world["recruiter_user"].id, UserRole.RECRUITER))
    assert res.status_code == 200, res.text
    job_id = res.json()["job_id"]
    try:
        db.expire_all()
        sent = db.query(Notification).filter(Notification.user_id == seeker.user_id,
                                             Notification.link == f"/jobs/{job_id}").all()
        assert len(sent) == 1
    finally:
        db.query(Notification).filter(Notification.link == f"/jobs/{job_id}").delete(synchronize_session=False)
        db.query(Job).filter(Job.id == job_id).delete(synchronize_session=False)
        db.commit()


def test_confirm_profile_keeps_response_and_alerts_in_background(db, world, no_ai):
    seeker = world["seeker"]("confirm", mode="DISTRICT", districts=["Dhaka"])
    seeker.resume_filename = "cv.pdf"
    db.commit()
    job = world["job"]()
    res = client.post("/api/v1/resume/confirm-profile", json={
        "full_name": "Confirm Seeker", "skills": SKILLS,
        "education": [{"degree": "BSc in Computer Science", "university": "DIU"}],
    }, headers=_auth(seeker.user_id, UserRole.JOB_SEEKER))
    assert res.status_code == 200, res.text
    body = res.json()
    assert set(body) == {"status", "message", "profile_completed", "new_matches_count"}
    assert isinstance(body["new_matches_count"], int) and body["new_matches_count"] >= 1
    assert len(alerts_for(db, seeker, job)) == 1
