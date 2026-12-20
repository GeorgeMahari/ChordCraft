"""Development seed data.

All seeded content is flagged `is_demo` and shown with a "Demo" label in the UI. Songs are
traditional or public-domain works; lyrics are included only for public-domain texts
(Amazing Grace, 1779). No view counts, ratings or users' activity are fabricated, and no
YouTube video IDs are invented — users attach real videos themselves.
"""

from __future__ import annotations

import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.models import Arrangement, User
from app.services import arrangements as svc
from app.services import songs as song_service

DEMO_USERNAME = "demo"

AMAZING_GRACE_G = """[Strofa 1]
G              G7        C        G
Amazing grace! How sweet the sound
G                   Em      A7    D
That saved a wretch like me!
G            G7        C       G
I once was lost, but now am found;
         Em      D        G
Was blind, but now I see.

[Strofa 2]
G                 G7          C         G
'Twas grace that taught my heart to fear,
G               Em       A7    D
And grace my fears relieved;
G              G7        C       G
How precious did that grace appear
       Em       D       G
The hour I first believed.
"""

AMAZING_GRACE_D = """[Intro]
D  D7  G  D

[Strofa]
D              D7        G        D
Amazing grace! How sweet the sound
D                   Bm      E7    A
That saved a wretch like me!
D            D7        G       D
I once was lost, but now am found;
         Bm      A        D
Was blind, but now I see.
"""

RISING_SUN = """[Intro]
Am  C  D  F  |  Am  E  Am  E

[Strofă]
Am   C   D   F
Am   C   E   E
Am   C   D   F
Am   E   Am  E

[Refren]
Am   C   D   F
Am   C   E   E
Am   C   D   F
Am   E   Am  E

[Final]
Am   Dm  Am  Dm  Am
"""

GREENSLEEVES = """[Model de ciupit (arpegiu pe Am)]
e|-----0-------0---|
B|---1---1---1---1-|
G|-2-------2-------|
D|-----------------|
A|0-------0--------|
E|-----------------|

[Strofă]
Am      G       F       E
Am      G       E   E7  Am
[Refren]
C       G       Am      E
C       G       E   E7  Am
"""

SCARBOROUGH = """[Strofă]
Am      Am      G       Am
C       Am      D       Am
Am      C       G       Am
G       F       G       Am
"""

TWINKLE = """[Temă]
C   C   F   C
F   C   G   C
[Partea B]
C   F   C   G
C   F   C   G
[Reluare temă]
C   C   F   C
F   C   G   C
"""

SAINTS = """[Strofă]
G   G   G   G
G   G   D   D
G   G7  C   C
G   D   G   G
"""

SEED: list[dict] = [
    {
        "song": ("Amazing Grace", "John Newton (tradițional)"),
        "arrangements": [
            dict(title="Acorduri deschise în G (cu versuri – domeniu public)", arrangement_type="chords_lyrics", original_key="G", tempo_bpm=72,
                 capo_fret=0, difficulty="beginner", tablature_content=AMAZING_GRACE_G,
                 events=["G", "G7", "C", "G", "G", "Em", "A7", "D", "G", "G7", "C", "G", "Em", "D", "G"]),
            dict(title="Variantă în D", arrangement_type="chords_lyrics", original_key="D", tempo_bpm=72, capo_fret=0,
                 difficulty="beginner", tablature_content=AMAZING_GRACE_D, events=[]),
        ],
    },
    {
        "song": ("House of the Rising Sun", "Tradițional"),
        "arrangements": [
            dict(title="Progresie clasică în Am (fără versuri)", arrangement_type="chords", original_key="Am", tempo_bpm=None,
                 capo_fret=0, difficulty="intermediate", tablature_content=RISING_SUN,
                 events=["Am", "C", "D", "F", "Am", "C", "E", "E", "Am", "C", "D", "F", "Am", "E", "Am", "E"]),
        ],
    },
    {
        "song": ("Greensleeves", "Tradițional (sec. XVI)"),
        "arrangements": [
            dict(title="Acorduri și model de ciupit", arrangement_type="fingerstyle", original_key="Am", tempo_bpm=None,
                 capo_fret=0, difficulty="intermediate", tablature_content=GREENSLEEVES, events=[]),
        ],
    },
    {
        "song": ("Scarborough Fair", "Tradițional"),
        "arrangements": [
            dict(title="Acorduri în Am (doric)", arrangement_type="chords", original_key="Am", tempo_bpm=None, capo_fret=0,
                 difficulty="beginner", tablature_content=SCARBOROUGH, events=[]),
        ],
    },
    {
        "song": ("Twinkle, Twinkle, Little Star", "Tradițional"),
        "arrangements": [
            dict(title="Trei acorduri în C", arrangement_type="chords", original_key="C", tempo_bpm=None, capo_fret=0,
                 difficulty="beginner", tablature_content=TWINKLE, events=[]),
        ],
    },
    {
        "song": ("When the Saints Go Marching In", "Tradițional"),
        "arrangements": [
            dict(title="Acorduri în G", arrangement_type="chords", original_key="G", tempo_bpm=None, capo_fret=0,
                 difficulty="beginner", tablature_content=SAINTS, events=[]),
        ],
    },
]


def demo_user(db: Session) -> User:
    user = db.scalar(select(User).where(User.username == DEMO_USERNAME))
    if user is None:
        # Random unusable password: nobody can log in as the demo account.
        user = User(username=DEMO_USERNAME, email="demo@example.invalid", password_hash=hash_password(secrets.token_urlsafe(32)),
                    display_name="Date demonstrative", bio="Cont folosit pentru conținutul demonstrativ.")
        db.add(user)
        db.flush()
    return user


def seed(db: Session) -> int:
    """Insert demo content if missing. Idempotent; returns the number of arrangements created."""
    user = demo_user(db)
    created = 0
    for entry in SEED:
        title, artist = entry["song"]
        song = song_service.create_song(db, title, artist, user, reuse_existing=True)
        song.is_demo = True
        for spec in entry["arrangements"]:
            exists = db.scalar(select(Arrangement.id).where(Arrangement.song_id == song.id, Arrangement.title == spec["title"]))
            if exists:
                continue
            fields = {k: spec.get(k) for k in svc.CONTENT_FIELDS}
            fields["tuning"] = "E A D G B E"
            events = [svc.ResolvedEvent(c, None, None, None, "manual", None) for c in spec["events"]]
            arrangement = Arrangement(song_id=song.id, contributor_id=user.id, status="published", lyrics_rights_confirmed=True,
                                      is_demo=True, content_hash="")
            svc.apply_content(arrangement, fields, events)
            db.add(arrangement)
            db.flush()
            svc.record_revision(db, arrangement, user, "Versiune inițială (date demonstrative)")
            created += 1
    db.commit()
    return created
