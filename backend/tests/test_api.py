from __future__ import annotations

from sqlalchemy import select

from app.db.models import AuthSession, User
from app.seed import seed
from tests.conftest import SHEET, arrangement_payload, register


class TestAuth:
    def test_register_login_logout_me(self, client) -> None:  # type: ignore[no-untyped-def]
        assert client.get("/api/auth/me").json() is None
        user = register(client)
        assert user["username"] == "ana" and "password_hash" not in user
        assert client.get("/api/auth/me").json()["username"] == "ana"
        client.post("/api/auth/logout")
        assert client.get("/api/auth/me").json() is None
        response = client.post("/api/auth/login", json={"login": "ana@example.com", "password": "parola123"})
        assert response.status_code == 200
        assert client.get("/api/auth/me").json()["username"] == "ana"

    def test_session_cookie_is_httponly_and_hashed(self, client, db) -> None:  # type: ignore[no-untyped-def]
        response = client.post("/api/auth/register", json={"username": "ion", "email": "ion@example.com", "password": "parola123"})
        cookie_header = response.headers["set-cookie"]
        assert "cc_session=" in cookie_header and "HttpOnly" in cookie_header and "SameSite=lax" in cookie_header
        token = client.cookies.get("cc_session")
        stored = db.scalars(select(AuthSession)).all()
        assert len(stored) == 1 and stored[0].token_hash != token
        user = db.scalar(select(User))
        assert user.password_hash.startswith("$argon2") and "parola123" not in user.password_hash

    def test_wrong_password_and_duplicate(self, client) -> None:  # type: ignore[no-untyped-def]
        register(client)
        assert client.post("/api/auth/login", json={"login": "ana", "password": "gresit123"}).status_code == 401
        dup = client.post("/api/auth/register", json={"username": "ana", "email": "x@example.com", "password": "parola123"})
        assert dup.status_code == 409 and dup.json()["error"]["code"] == "account_exists"

    def test_validation_errors(self, client) -> None:  # type: ignore[no-untyped-def]
        response = client.post("/api/auth/register", json={"username": "a", "email": "nu-email", "password": "scurt"})
        assert response.status_code == 422
        body = response.json()["error"]
        assert body["code"] == "validation_error" and {d["field"] for d in body["details"]} >= {"username", "email", "password"}

    def test_mass_assignment_rejected(self, client) -> None:  # type: ignore[no-untyped-def]
        response = client.post("/api/auth/register", json={"username": "hacker", "email": "h@example.com", "password": "parola123", "role": "moderator"})
        assert response.status_code == 422

    def test_csrf_required(self, app) -> None:  # type: ignore[no-untyped-def]
        from fastapi.testclient import TestClient

        raw = TestClient(app)
        response = raw.post("/api/auth/login", json={"login": "a", "password": "b"})
        assert response.status_code == 403 and response.json()["error"]["code"] == "csrf_failed"

    def test_rate_limit_login(self, client) -> None:  # type: ignore[no-untyped-def]
        from app.core.ratelimit import limiter

        limiter.enabled = True
        codes = [client.post("/api/auth/login", json={"login": "x", "password": "y"}).status_code for _ in range(12)]
        assert codes[:10] == [401] * 10 and codes[-1] == 429


class TestCatalog:
    def test_empty_catalog(self, client) -> None:  # type: ignore[no-untyped-def]
        body = client.get("/api/songs").json()
        assert body["items"] == [] and body["total"] == 0
        home = client.get("/api/home").json()
        assert home["popular"] == [] and home["total_published"] == 0

    def test_search_filters_and_pagination(self, client, db) -> None:  # type: ignore[no-untyped-def]
        seed(db)
        all_songs = client.get("/api/songs", params={"page_size": 2}).json()
        assert all_songs["total"] == 6 and len(all_songs["items"]) == 2 and all_songs["pages"] == 3
        page3 = client.get("/api/songs", params={"page_size": 2, "page": 3}).json()
        assert len(page3["items"]) == 2
        assert client.get("/api/songs", params={"q": "amazing"}).json()["items"][0]["title"] == "Amazing Grace"
        assert client.get("/api/songs", params={"q": "TRADITIONAL"}).json()["total"] >= 4  # diacritics-insensitive
        by_chord = {s["title"] for s in client.get("/api/songs", params={"chord": "E7"}).json()["items"]}
        assert by_chord == {"Greensleeves", "Amazing Grace"}
        by_key = {s["title"] for s in client.get("/api/songs", params={"key": "Am"}).json()["items"]}
        assert "House of the Rising Sun" in by_key and "Amazing Grace" not in by_key
        fingerstyle = client.get("/api/songs", params={"arrangement_type": "fingerstyle"}).json()["items"]
        assert [s["title"] for s in fingerstyle] == ["Greensleeves"]
        assert client.get("/api/songs", params={"difficulty": "advanced"}).json()["total"] == 0
        assert client.get("/api/songs", params={"chord": "Xfoo"}).status_code == 400
        assert client.get("/api/songs", params={"page": 0}).status_code == 422

    def test_enharmonic_chord_search(self, client) -> None:  # type: ignore[no-untyped-def]
        register(client)
        client.post("/api/arrangements", json=arrangement_payload(tablature_content="[A]\nBb  Eb  F\n", chord_events=[]))
        assert client.get("/api/songs", params={"chord": "A#"}).json()["total"] == 1

    def test_song_detail_and_arrangements(self, client, db) -> None:  # type: ignore[no-untyped-def]
        seed(db)
        song = client.get("/api/songs", params={"q": "amazing grace"}).json()["items"][0]
        detail = client.get(f"/api/songs/{song['id']}").json()
        assert detail["arrangement_count"] == 2 and detail["is_demo"]
        arrangements = client.get(f"/api/songs/{song['id']}/arrangements").json()
        assert {a["original_key"] for a in arrangements} == {"G", "D"}
        assert client.get("/api/songs/99999").status_code == 404

    def test_duplicate_song_prevented(self, client) -> None:  # type: ignore[no-untyped-def]
        register(client)
        assert client.post("/api/songs", json={"title": "Ciocârlia", "artist": "Tradițional"}).status_code == 201
        dup = client.post("/api/songs", json={"title": "ciocarlia", "artist": "traditional"})
        assert dup.status_code == 409 and dup.json()["error"]["details"]["song_id"]


class TestArrangements:
    def test_create_requires_auth(self, client) -> None:  # type: ignore[no-untyped-def]
        response = client.post("/api/arrangements", json=arrangement_payload())
        assert response.status_code == 401

    def test_create_and_view_with_transposition(self, client) -> None:  # type: ignore[no-untyped-def]
        register(client)
        created = client.post("/api/arrangements", json=arrangement_payload())
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["version"] == 1 and [s["title"] for s in body["sections"]] == ["Strofa", "Refren"]
        view = client.get(f"/api/arrangements/{body['id']}", params={"semitones": -2}).json()
        assert view["view"]["lines"][1]["text"] == "Gm   Eb  Bb  F"
        assert view["event_display"] == ["Gm", "Eb", "Bb", "F"]
        assert view["view"]["key"] == "Gm"
        assert view["tablature_content"] == SHEET  # original untouched
        latin = client.get(f"/api/arrangements/{body['id']}", params={"naming": "latin"}).json()
        assert latin["event_display"][0] == "Lam"

    def test_publish_requires_rights_confirmation(self, client) -> None:  # type: ignore[no-untyped-def]
        register(client)
        response = client.post("/api/arrangements", json=arrangement_payload(lyrics_rights_confirmed=False))
        assert response.status_code == 400 and response.json()["error"]["code"] == "rights_not_confirmed"
        draft = client.post("/api/arrangements", json=arrangement_payload(lyrics_rights_confirmed=False, status="draft"))
        assert draft.status_code == 201

    def test_invalid_content_rejected(self, client) -> None:  # type: ignore[no-untyped-def]
        register(client)
        assert client.post("/api/arrangements", json=arrangement_payload(original_key="H#")).status_code == 422
        assert client.post("/api/arrangements", json=arrangement_payload(chord_events=[{"chord_name": "Xm"}])).status_code == 422
        assert client.post("/api/arrangements", json=arrangement_payload(capo_fret=20)).status_code == 422
        assert client.post("/api/arrangements", json=arrangement_payload(tuning="E A D")).status_code == 422

    def test_duplicate_submission_prevented(self, client) -> None:  # type: ignore[no-untyped-def]
        register(client)
        assert client.post("/api/arrangements", json=arrangement_payload()).status_code == 201
        dup = client.post("/api/arrangements", json=arrangement_payload())
        assert dup.status_code == 409 and dup.json()["error"]["code"] == "duplicate_arrangement"

    def test_drafts_are_private(self, make_client) -> None:  # type: ignore[no-untyped-def]
        owner, other = make_client(), make_client()
        register(owner, "ana")
        register(other, "ion")
        draft = owner.post("/api/arrangements", json=arrangement_payload(status="draft")).json()
        assert owner.get(f"/api/arrangements/{draft['id']}").status_code == 200
        assert other.get(f"/api/arrangements/{draft['id']}").status_code == 404

    def test_owner_update_versioning_and_conflict(self, client) -> None:  # type: ignore[no-untyped-def]
        register(client)
        arr = client.post("/api/arrangements", json=arrangement_payload()).json()
        update = {k: arr[k] for k in ("title", "arrangement_type", "original_key", "tuning", "capo_fret", "difficulty")}
        update.update(tablature_content=SHEET + "Am\n", chord_events=[], expected_version=1, change_summary="Adăugat final")
        updated = client.patch(f"/api/arrangements/{arr['id']}", json=update)
        assert updated.status_code == 200 and updated.json()["version"] == 2
        stale = client.patch(f"/api/arrangements/{arr['id']}", json=update)
        assert stale.status_code == 409 and stale.json()["error"]["details"]["current_version"] == 2
        revisions = client.get(f"/api/arrangements/{arr['id']}/revisions").json()
        assert [r["revision_number"] for r in revisions] == [2, 1]
        restored = client.post(f"/api/arrangements/{arr['id']}/revisions/1/restore")
        assert restored.json()["version"] == 3 and restored.json()["tablature_content"] == SHEET

    def test_non_owner_cannot_edit_but_can_propose(self, make_client) -> None:  # type: ignore[no-untyped-def]
        owner, other = make_client(), make_client()
        register(owner, "ana")
        register(other, "ion")
        arr = owner.post("/api/arrangements", json=arrangement_payload()).json()
        content = {k: arr[k] for k in ("title", "arrangement_type", "original_key", "tuning", "capo_fret", "difficulty")}
        content.update(tablature_content=SHEET.replace("G", "G7"), chord_events=[])
        assert other.patch(f"/api/arrangements/{arr['id']}", json={**content, "expected_version": 1}).status_code == 403
        assert other.delete(f"/api/arrangements/{arr['id']}").status_code == 403
        proposal = other.post(f"/api/arrangements/{arr['id']}/proposals", json={**content, "base_version": 1, "change_summary": "G7 în loc de G"})
        assert proposal.status_code == 201
        pid = proposal.json()["id"]
        assert other.post(f"/api/arrangements/{arr['id']}/proposals", json={**content, "base_version": 1, "change_summary": "din nou"}).status_code == 409
        assert other.post(f"/api/proposals/{pid}/review", json={"decision": "accept"}).status_code == 403
        accepted = owner.post(f"/api/proposals/{pid}/review", json={"decision": "accept"})
        assert accepted.status_code == 200 and accepted.json()["status"] == "accepted"
        detail = owner.get(f"/api/arrangements/{arr['id']}").json()
        assert detail["version"] == 2 and "G7" in detail["tablature_content"]
        assert detail["contributor"]["username"] == "ana"  # ownership unchanged
        revisions = owner.get(f"/api/arrangements/{arr['id']}/revisions").json()
        assert revisions[0]["user"]["username"] == "ion"  # credit to proposer

    def test_outdated_proposal_cannot_overwrite(self, make_client) -> None:  # type: ignore[no-untyped-def]
        owner, other = make_client(), make_client()
        register(owner, "ana")
        register(other, "ion")
        arr = owner.post("/api/arrangements", json=arrangement_payload()).json()
        content = {k: arr[k] for k in ("title", "arrangement_type", "original_key", "tuning", "capo_fret", "difficulty")}
        pid = other.post(f"/api/arrangements/{arr['id']}/proposals",
                         json={**content, "tablature_content": "Am\n", "chord_events": [], "base_version": 1, "change_summary": "simplificare"}).json()["id"]
        owner.patch(f"/api/arrangements/{arr['id']}", json={**content, "tablature_content": SHEET + "C\n", "chord_events": [], "expected_version": 1})
        response = owner.post(f"/api/proposals/{pid}/review", json={"decision": "accept"})
        assert response.status_code == 409 and response.json()["error"]["code"] == "proposal_outdated"

    def test_chord_events_crud_and_corrections(self, make_client) -> None:  # type: ignore[no-untyped-def]
        owner, other = make_client(), make_client()
        register(owner, "ana")
        register(other, "ion")
        arr = owner.post("/api/arrangements", json=arrangement_payload()).json()
        first = arr["chord_events"][0]
        added = owner.post(f"/api/arrangements/{arr['id']}/chord-events", json={"chord_name": "Dm", "start_time_seconds": 12.5})
        assert added.status_code == 201 and added.json()["event_order"] == 4
        assert other.post(f"/api/arrangements/{arr['id']}/chord-events", json={"chord_name": "Dm"}).status_code == 403
        patched = owner.patch(f"/api/chord-events/{first['id']}", json={"start_time_seconds": 1.0, "duration_seconds": 2.0})
        assert patched.status_code == 200 and patched.json()["id"] == first["id"]
        correction = other.post("/api/corrections", json={"chord_event_id": first["id"], "proposed_chord": "Am7", "comment": "se aude septima"})
        assert correction.status_code == 201
        cid = correction.json()["id"]
        listed = other.get(f"/api/arrangements/{arr['id']}/corrections").json()
        assert listed[0]["proposed_chord"] == "Am7"
        reviewed = owner.post(f"/api/corrections/{cid}/review", json={"decision": "accept"})
        assert reviewed.json()["review_status"] == "accepted"
        detail = owner.get(f"/api/arrangements/{arr['id']}").json()
        event = detail["chord_events"][0]
        assert event["chord_name"] == "Am7" and event["source_type"] == "corrected" and event["id"] == first["id"]
        assert owner.delete(f"/api/chord-events/{added.json()['id']}").status_code == 200
        stale = owner.put(f"/api/arrangements/{arr['id']}/chord-events", json={"expected_version": detail["version"], "chord_events": []})
        assert stale.status_code == 409
        replaced = owner.put(f"/api/arrangements/{arr['id']}/chord-events",
                             json={"expected_version": detail["version"] + 1, "chord_events": [{"chord_name": "C", "start_time_seconds": 0}]})
        assert replaced.status_code == 200 and len(replaced.json()["chord_events"]) == 1

    def test_ratings_reports_favorites(self, make_client) -> None:  # type: ignore[no-untyped-def]
        owner, other = make_client(), make_client()
        register(owner, "ana")
        register(other, "ion")
        arr = owner.post("/api/arrangements", json=arrangement_payload()).json()
        assert owner.put(f"/api/arrangements/{arr['id']}/rating", json={"value": 5}).status_code == 400
        assert other.put(f"/api/arrangements/{arr['id']}/rating", json={"value": 4}).status_code == 200
        assert other.get(f"/api/arrangements/{arr['id']}").json()["rating_average"] == 4.0
        assert other.post(f"/api/arrangements/{arr['id']}/reports", json={"reason": "copyright", "details": "versuri"}).status_code == 201
        assert other.post(f"/api/arrangements/{arr['id']}/reports", json={"reason": "abuse"}).status_code == 409
        assert other.get("/api/reports").status_code == 403
        fav = other.post("/api/favorites", json={"arrangement_id": arr["id"]})
        assert fav.status_code == 201
        assert other.post("/api/favorites", json={"arrangement_id": arr["id"]}).status_code == 409
        assert other.post("/api/favorites", json={"song_id": arr["song_id"], "arrangement_id": arr["id"]}).status_code == 422
        assert len(other.get("/api/favorites").json()) == 1
        assert owner.delete(f"/api/favorites/{fav.json()['id']}").status_code == 404  # not theirs
        assert other.delete(f"/api/favorites/{fav.json()['id']}").status_code == 200

    def test_profile_activity_and_export(self, client) -> None:  # type: ignore[no-untyped-def]
        register(client)
        client.post("/api/arrangements", json=arrangement_payload())
        assert len(client.get("/api/users/me/arrangements").json()) == 1
        assert client.get("/api/users/me/activity").json()[0]["kind"] == "revision"
        export = client.get("/api/users/me/export").json()
        assert export["arrangements"][0]["revisions"] and "password_hash" not in str(export)
        profile = client.get("/api/users/ana").json()
        assert profile["stats"]["published"] == 1 and "email" not in profile["user"]
        assert client.get("/api/favorites").status_code == 200

    def test_protected_endpoints_require_login(self, client) -> None:  # type: ignore[no-untyped-def]
        for method, url in [("get", "/api/favorites"), ("get", "/api/users/me/arrangements"), ("get", "/api/users/me/export"),
                            ("post", "/api/songs"), ("get", "/api/audio/jobs/x")]:
            response = getattr(client, method)(url, **({"json": {"title": "a", "artist": "b"}} if method == "post" else {}))
            assert response.status_code == 401, url

    def test_view_count_only_real_views(self, make_client) -> None:  # type: ignore[no-untyped-def]
        owner, other = make_client(), make_client()
        register(owner, "ana")
        arr = owner.post("/api/arrangements", json=arrangement_payload()).json()
        owner.get(f"/api/arrangements/{arr['id']}?count_view=true")
        other.get(f"/api/arrangements/{arr['id']}?count_view=true")
        assert other.get(f"/api/arrangements/{arr['id']}").json()["view_count"] == 1
        assert other.get("/api/home").json()["popular"][0]["total_views"] == 1


class TestChordsApi:
    def test_transpose_endpoint(self, client) -> None:  # type: ignore[no-untyped-def]
        body = client.post("/api/chords/transpose", json={"chords": ["Am", "F", "C", "G", "Cfoo"], "semitones": -2, "key": "Am"}).json()
        assert [r["result"] for r in body["results"]] == ["Gm", "Eb", "Bb", "F", "Cfoo"]
        assert body["results"][-1]["supported"] is False and body["key"] == "Gm"

    def test_chord_lookup(self, client) -> None:  # type: ignore[no-untyped-def]
        body = client.get("/api/chords/F%23m7").json()
        assert body["notes"] == ["F#", "A", "C#", "E"] and body["voicings"]
        slash = client.get("/api/chords/C/G").json()
        assert slash["bass"] == "G"
        assert client.get("/api/chords/Hm").status_code == 404
        dictionary = client.get("/api/chords").json()
        assert len(dictionary["entries"]) == len(dictionary["roots"]) * len(dictionary["qualities"])

    def test_render_sheet(self, client) -> None:  # type: ignore[no-untyped-def]
        body = client.post("/api/chords/render-sheet", json={"text": "[Intro]\nAm G\ne|--0--|", "semitones": 2}).json()
        assert [l["kind"] for l in body["lines"]] == ["section", "chord", "tab"]
        assert body["lines"][1]["text"] == "Bm A" and body["sections"][0]["title"] == "Intro"


class TestYouTube:
    def test_url_parsing(self, client) -> None:  # type: ignore[no-untyped-def]
        valid = [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ?t=10",
            "youtube.com/embed/dQw4w9WgXcQ",
            "https://m.youtube.com/watch?v=dQw4w9WgXcQ&feature=share",
            "https://www.youtube.com/shorts/dQw4w9WgXcQ",
            "dQw4w9WgXcQ",
        ]
        for url in valid:
            assert client.get("/api/youtube/parse", params={"url": url}).json()["video_id"] == "dQw4w9WgXcQ", url
        invalid = ["https://vimeo.com/123", "https://youtube.com/watch?v=short", "javascript:alert(1)", "https://evil.com/watch?v=dQw4w9WgXcQ", ""]
        for url in invalid:
            response = client.get("/api/youtube/parse", params={"url": url})
            assert response.status_code == 422 or response.json()["valid"] is False, url

    def test_metadata_without_api_key_degrades(self, client) -> None:  # type: ignore[no-untyped-def]
        body = client.get("/api/youtube/videos/dQw4w9WgXcQ").json()
        assert body == {**body, "video_id": "dQw4w9WgXcQ", "metadata_available": False}
        assert client.get("/api/youtube/search", params={"q": "test"}).status_code == 503
        assert client.get("/api/youtube/videos/bad").status_code == 422

    def test_attach_video_to_song(self, client) -> None:  # type: ignore[no-untyped-def]
        register(client)
        arr = client.post("/api/arrangements", json=arrangement_payload()).json()
        media = client.post(f"/api/songs/{arr['song_id']}/media", json={"url": "https://youtu.be/dQw4w9WgXcQ"})
        assert media.status_code == 201 and media.json()["external_id"] == "dQw4w9WgXcQ"
        assert client.post(f"/api/songs/{arr['song_id']}/media", json={"url": "https://youtu.be/dQw4w9WgXcQ"}).status_code == 409
        assert client.post(f"/api/songs/{arr['song_id']}/media", json={"url": "https://example.com/x"}).status_code == 422
        assert client.get(f"/api/songs/{arr['song_id']}").json()["has_video"] is True


class TestSystem:
    def test_health_and_info(self, client) -> None:  # type: ignore[no-untyped-def]
        assert client.get("/api/health").json() == {"status": "ok"}
        info = client.get("/api/system/info").json()
        assert info["app"]["name"] and info["youtube_metadata_configured"] is False

    def test_consistent_404(self, client) -> None:  # type: ignore[no-untyped-def]
        body = client.get("/api/arrangements/12345").json()
        assert body["error"]["code"] == "not_found"


def test_migrations_match_models(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """Alembic migrations create the same schema as the ORM models (no pending changes)."""
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy import create_engine

    from app.cli import alembic_config
    from app.db.models import Base

    url = f"sqlite:///{(tmp_path / 'migrated.db').as_posix()}"
    config = alembic_config()
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")
    engine = create_engine(url)
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    engine.dispose()
    assert diff == []
