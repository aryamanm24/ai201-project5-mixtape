"""
tests/test_feed.py — Mixtape

Regression tests for the "Friends Listening Now" feed.

These tests would have caught Issue #2 ("Friends Listening Now shows people from
yesterday"): against the buggy `RECENT_THRESHOLD = timedelta(hours=24)`,
`test_excludes_friend_who_listened_hours_ago` fails because a friend who listened
two hours ago is still inside the 24-hour window and appears in the feed.
"""

import pytest
from datetime import datetime, timedelta, timezone
from app import create_app, db
from models import User, Song, ListeningEvent, friendships


@pytest.fixture
def app():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    with app.app_context():
        db.create_all()
        yield app
        db.drop_all()


@pytest.fixture
def seed(app):
    """me is friends with fresh_friend and stale_friend; each listened once."""
    with app.app_context():
        me = User(username="me", email="me@example.com")
        fresh = User(username="fresh", email="fresh@example.com")
        stale = User(username="stale", email="stale@example.com")
        db.session.add_all([me, fresh, stale])
        db.session.flush()

        for a, b in [(me, fresh), (me, stale)]:
            db.session.execute(friendships.insert().values(user_id=a.id, friend_id=b.id))
            db.session.execute(friendships.insert().values(user_id=b.id, friend_id=a.id))

        song = Song(title="Pulse", artist="Metronome", shared_by=me.id)
        db.session.add(song)
        db.session.flush()

        now = datetime.now(timezone.utc)
        db.session.add(ListeningEvent(user_id=fresh.id, song_id=song.id,
                                      listened_at=now - timedelta(minutes=5)))
        db.session.add(ListeningEvent(user_id=stale.id, song_id=song.id,
                                      listened_at=now - timedelta(hours=2)))
        db.session.commit()
        yield {"me_id": me.id}


def test_includes_friend_listening_now(app, seed):
    """A friend who listened 5 minutes ago appears in the feed."""
    with app.app_context():
        from services.feed_service import get_friends_listening_now
        usernames = [e["friend"]["username"] for e in get_friends_listening_now(seed["me_id"])]
        assert "fresh" in usernames


def test_excludes_friend_who_listened_hours_ago(app, seed):
    """A friend who listened 2 hours ago must NOT appear in 'listening now'."""
    with app.app_context():
        from services.feed_service import get_friends_listening_now
        usernames = [e["friend"]["username"] for e in get_friends_listening_now(seed["me_id"])]
        assert "stale" not in usernames  # 24h window bug wrongly included this friend
