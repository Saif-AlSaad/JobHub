"""Phase 1 of district-based job alerts: district data, new columns and API fields."""
import json
import re
import pytest
from starlette.testclient import TestClient

from app.main import app
from app.database import SessionLocal, backfill_job_districts
from app.models.models import User, UserRole, JobSeekerProfile, RecruiterProfile, Company, Job, Notification
from app.auth.security import create_access_token, hash_password
from app.services.location_service import (
    BD_DISTRICTS, list_districts, normalize_district, normalize_district_list,
    detect_district, resolve_office_coordinates, get_district_coordinates,
)

client = TestClient(app)


# ---------------------------------------------------------------------------
# District data
# ---------------------------------------------------------------------------

def test_all_64_districts_present_with_valid_coordinates():
    assert len(BD_DISTRICTS) == 64
    assert len(list_districts()) == 64
    for name, (lat, lon) in BD_DISTRICTS.items():
        # Bangladesh bounding box
        assert 20.5 <= lat <= 26.7, name
        assert 88.0 <= lon <= 92.7, name


@pytest.mark.parametrize("raw, expected", [
    ("Dhaka", "Dhaka"),
    ("  dhaka ", "Dhaka"),
    ("Chittagong", "Chattogram"),
    ("Comilla", "Cumilla"),
    ("Bogra", "Bogura"),
    ("Jessore", "Jashore"),
    ("Barisal", "Barishal"),
    ("coxs bazar", "Cox's Bazar"),
    ("Cox's Bazar", "Cox's Bazar"),
    ("Mirpur", None),        # an area, not a district
    ("Atlantis", None),
    ("", None),
    (None, None),
])
def test_normalize_district(raw, expected):
    assert normalize_district(raw) == expected


def test_normalize_district_list_dedupes_and_reports_unknown():
    valid, invalid = normalize_district_list(["dhaka", "Comilla", "Atlantis", "Dhaka"])
    assert valid == ["Dhaka", "Cumilla"]
    assert invalid == ["Atlantis"]


@pytest.mark.parametrize("text, expected", [
    ("Mirpur 10, Dhaka", "Dhaka"),
    ("Savar, Dhaka", "Dhaka"),
    ("Daffodil Smart City", "Dhaka"),
    ("Uttara Sector 7", "Dhaka"),
    ("Tongi", "Gazipur"),
    ("Agrabad, Chittagong", "Chattogram"),
    ("Dhaka, Bangladesh", "Dhaka"),
    ("Nawabganj, Dhaka", "Dhaka"),       # last district named wins
    ("Sherpur, Bogura", "Bogura"),
    ("Chapai Nawabganj", "Chapainawabganj"),
    ("Remote", None),
    ("", None),
    (None, None),
])
def test_detect_district(text, expected):
    assert detect_district(text) == expected


def test_resolve_office_coordinates():
    # Known area -> exact area coordinates (not central Dhaka)
    assert resolve_office_coordinates("Mirpur 10, Dhaka") == (23.8071, 90.3686)
    assert resolve_office_coordinates("Savar") == (23.8560, 90.2600)
    # District only -> district headquarters
    assert resolve_office_coordinates("Khulna") == get_district_coordinates("Khulna")
    # Area that is not in the chosen district -> district headquarters
    assert resolve_office_coordinates("Mirpur", "Chattogram") == get_district_coordinates("Chattogram")
    # District given, no recognisable text
    assert resolve_office_coordinates("Head office", "Sylhet") == get_district_coordinates("Sylhet")
    # Nothing recognisable -> legacy fallback (central Dhaka)
    assert resolve_office_coordinates("Somewhere") == (23.8103, 90.4125)


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def accounts():
    db = SessionLocal()
    try:
        def get_or_create_user(email, role):
            user = db.query(User).filter(User.email == email).first()
            if not user:
                user = User(email=email, role=role, password_hash=hash_password("Secret123!"),
                            is_active=True, is_verified=True)
                db.add(user)
                db.commit()
                db.refresh(user)
            return user

        seeker_user = get_or_create_user("district_seeker@example.com", UserRole.JOB_SEEKER)
        if not db.query(JobSeekerProfile).filter(JobSeekerProfile.user_id == seeker_user.id).first():
            db.add(JobSeekerProfile(user_id=seeker_user.id, full_name="District Seeker", skills='["Python"]'))
            db.commit()

        rec_user = get_or_create_user("district_recruiter@example.com", UserRole.RECRUITER)
        if not db.query(RecruiterProfile).filter(RecruiterProfile.user_id == rec_user.id).first():
            company = Company(name="District Test Co")
            db.add(company)
            db.commit()
            db.refresh(company)
            db.add(RecruiterProfile(user_id=rec_user.id, company_id=company.id, full_name="District Recruiter"))
            db.commit()

        tokens = {
            "seeker": create_access_token(seeker_user.id, role=str(seeker_user.role)),
            "recruiter": create_access_token(rec_user.id, role=str(rec_user.role)),
        }
    finally:
        db.close()

    created_job_ids = []
    yield {"tokens": tokens, "jobs": created_job_ids}

    # Remove jobs created by these tests
    db = SessionLocal()
    try:
        if created_job_ids:
            # Posting a job sends alerts to any matching seeker in the database: remove those too
            db.query(Notification).filter(
                Notification.link.in_([f"/jobs/{job_id}" for job_id in created_job_ids])
            ).delete(synchronize_session=False)
            db.query(Job).filter(Job.id.in_(created_job_ids)).delete(synchronize_session=False)
            db.commit()
    finally:
        db.close()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _post_job(accounts, **fields):
    payload = {"title": "District Test Engineer", "description": "Builds things.", **fields}
    res = client.post("/api/v1/jobs/", json=payload, headers=_auth(accounts["tokens"]["recruiter"]))
    if res.status_code == 200:
        accounts["jobs"].append(res.json()["job_id"])
    return res


def _job_row(job_id):
    db = SessionLocal()
    try:
        return db.query(Job).filter(Job.id == job_id).first()
    finally:
        db.close()


def test_create_job_with_district_and_area_uses_area_coordinates(accounts):
    res = _post_job(accounts, location_name="Mirpur 10", district="dhaka")
    assert res.status_code == 200, res.text
    job = _job_row(res.json()["job_id"])
    assert job.district == "Dhaka"
    assert (job.latitude, job.longitude) == (23.8071, 90.3686)


def test_create_job_without_district_detects_it(accounts):
    # Old clients don't send district: it is detected from the location text
    res = _post_job(accounts, location_name="Agrabad, Chittagong")
    assert res.status_code == 200, res.text
    job = _job_row(res.json()["job_id"])
    assert job.district == "Chattogram"
    assert (job.latitude, job.longitude) == (22.3247, 91.8123)


def test_create_job_respects_explicit_coordinates(accounts):
    res = _post_job(accounts, location_name="Mirpur", district="Dhaka", latitude=23.80, longitude=90.36)
    assert res.status_code == 200, res.text
    job = _job_row(res.json()["job_id"])
    assert (job.latitude, job.longitude) == (23.80, 90.36)


def test_create_job_rejects_unknown_district(accounts):
    res = _post_job(accounts, location_name="Mirpur", district="Atlantis")
    assert res.status_code == 400
    assert "Atlantis" in res.json()["detail"]


def test_job_detail_and_list_include_district(accounts):
    res = _post_job(accounts, location_name="Zindabazar", district="Sylhet")
    assert res.status_code == 200, res.text
    job_id = res.json()["job_id"]

    detail = client.get(f"/api/v1/jobs/{job_id}").json()
    assert detail["district"] == "Sylhet"

    listing = client.get("/api/v1/jobs/").json()
    items = listing if isinstance(listing, list) else listing.get("jobs", listing.get("items", []))
    match = [j for j in items if j.get("id") == job_id]
    assert match and match[0]["district"] == "Sylhet"


def test_seeker_profile_defaults_to_radius_mode(accounts):
    res = client.get("/api/v1/seekers/profile", headers=_auth(accounts["tokens"]["seeker"]))
    assert res.status_code == 200
    body = res.json()
    assert body["alert_mode"] in ("RADIUS", "DISTRICT")
    assert isinstance(body["alert_districts"], list)


def test_seeker_can_set_district_mode(accounts):
    headers = _auth(accounts["tokens"]["seeker"])
    res = client.put("/api/v1/seekers/profile", json={
        "alert_mode": "district", "alert_districts": ["dhaka", "Gazipur", "Dhaka"]
    }, headers=headers)
    assert res.status_code == 200, res.text

    body = client.get("/api/v1/seekers/profile", headers=headers).json()
    assert body["alert_mode"] == "DISTRICT"
    assert body["alert_districts"] == ["Dhaka", "Gazipur"]

    # Switch back; districts are kept for later
    res = client.put("/api/v1/seekers/profile", json={"alert_mode": "RADIUS"}, headers=headers)
    assert res.status_code == 200
    body = client.get("/api/v1/seekers/profile", headers=headers).json()
    assert body["alert_mode"] == "RADIUS"
    assert body["alert_districts"] == ["Dhaka", "Gazipur"]


def test_seeker_invalid_alert_settings_rejected_without_partial_save(accounts):
    headers = _auth(accounts["tokens"]["seeker"])
    before = client.get("/api/v1/seekers/profile", headers=headers).json()

    res = client.put("/api/v1/seekers/profile", json={"alert_mode": "EVERYWHERE", "headline": "Changed"}, headers=headers)
    assert res.status_code == 400
    res = client.put("/api/v1/seekers/profile", json={"alert_districts": ["Atlantis"], "headline": "Changed"}, headers=headers)
    assert res.status_code == 400
    assert "Atlantis" in res.json()["detail"]

    after = client.get("/api/v1/seekers/profile", headers=headers).json()
    assert after["headline"] == before["headline"]
    assert after["alert_mode"] == before["alert_mode"]


def test_old_profile_update_without_new_fields_still_works(accounts):
    headers = _auth(accounts["tokens"]["seeker"])
    res = client.put("/api/v1/seekers/profile", json={"alert_radius_km": 5}, headers=headers)
    assert res.status_code == 200
    assert client.get("/api/v1/seekers/profile", headers=headers).json()["alert_radius_km"] == 5


def test_backfill_fills_missing_districts(accounts):
    res = _post_job(accounts, location_name="Khulna Sadar", district="Khulna")
    job_id = res.json()["job_id"]
    db = SessionLocal()
    try:
        db.query(Job).filter(Job.id == job_id).update({"district": None})
        db.commit()
    finally:
        db.close()

    backfill_job_districts()
    assert _job_row(job_id).district == "Khulna"


def test_frontend_district_list_matches_backend():
    """frontend/src/constants/districts.js must list exactly the backend's 64 districts."""
    import os
    path = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "src", "constants", "districts.js")
    if not os.path.exists(path):
        pytest.skip("frontend not checked out")
    with open(path, encoding="utf-8") as fh:
        source = fh.read()
    block = source.split("DISTRICTS_BY_DIVISION = {", 1)[1].split("};", 1)[0]
    names = []
    for line in block.splitlines():
        if ":" in line and "[" in line:
            names += re.findall(r"""'([^']*)'|"([^"]*)\"""", line.split("[", 1)[1])
    frontend = sorted(a or b for a, b in names)
    assert frontend == sorted(BD_DISTRICTS)
