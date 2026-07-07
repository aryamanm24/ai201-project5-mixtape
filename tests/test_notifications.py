"""
tests/test_notifications.py — Mixtape

Regression tests for notification behavior.

These tests would have caught Issue #4 ("I got notified when a friend added my
song to a playlist but not when they rated it"): against the buggy
`rate_song`, which never called `create_notification`, `test_rating_notifies_sharer`
fails because no `song_rated` notification is ever created.
"""

import pytest
from app import create_app, db
from models import User, Song
from services.notification_service import rate_song, get_notifications


@pytest.fixture
def app():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    with app.app_context():
        db.create_all()
        yield app
        db.drop_all()


@pytest.fixture
def seed(app):
    with app.app_context():
        sharer = User(username="sharer", email="sharer@example.com")
        rater = User(username="rater", email="rater@example.com")
        db.session.add_all([sharer, rater])
        db.session.flush()

        song = Song(title="Neon City", artist="The Glowsticks", shared_by=sharer.id)
        db.session.add(song)
        db.session.commit()
        yield {"sharer_id": sharer.id, "rater_id": rater.id, "song_id": song.id}


def test_rating_notifies_sharer(app, seed):
    """Rating a friend's song creates a song_rated notification for the sharer."""
    with app.app_context():
        assert len(get_notifications(seed["sharer_id"])) == 0
        rate_song(seed["rater_id"], seed["song_id"], 5)

        notifs = get_notifications(seed["sharer_id"])
        song_rated = [n for n in notifs if n["type"] == "song_rated"]
        assert len(song_rated) == 1  # Buggy rate_song created 0 notifications


def test_rating_own_song_does_not_notify(app, seed):
    """A user rating their own song should not generate a notification."""
    with app.app_context():
        rate_song(seed["sharer_id"], seed["song_id"], 4)
        assert len(get_notifications(seed["sharer_id"])) == 0
