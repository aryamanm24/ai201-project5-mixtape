"""
demo_issue3.py — visual demo for Issue #3 (duplicate search results).

Issue #3 is *masked* at the service level: SQLAlchemy's legacy Query.all()
de-duplicates whole entities by identity, so search_songs() already returns one
row per song. This script exposes the underlying join fan-out (one row per tag)
and shows that .distinct() collapses it back — i.e. the fix is correct at the SQL
level regardless of how the query is executed.

Run:  python demo_issue3.py   (from the repo root, with the DB seeded)
This is throwaway demo scaffolding — safe to delete.
"""

from sqlalchemy import select
from app import create_app, db
from models import Song, song_tags
from services.search_service import search_songs

app = create_app()
with app.app_context():
    q = "Crown Heights"   # a song with 3 tags
    base = select(Song).outerjoin(song_tags, Song.id == song_tags.c.song_id).where(
        Song.title.ilike(f"%{q}%")
    )
    print(f"Searching for a 3-tag song: {q!r}\n")
    print("  search_songs() returns:     ", len(search_songs(q)),
          "row(s)   <- what the API/user sees (masked by ORM)")
    print("  raw join WITHOUT distinct(): ", len(db.session.execute(base).scalars().all()),
          "rows    <- the real fan-out bug")
    print("  raw join WITH   distinct(): ", len(db.session.execute(base.distinct()).scalars().all()),
          "row(s)   <- the fix")
