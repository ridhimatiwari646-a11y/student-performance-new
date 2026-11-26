"""In-app notifications."""
from ..extensions import db
from ..models import Notification


def notify(users, message, link=None):
    """Queue a notification for each user (caller commits)."""
    seen = set()
    for user in users:
        user_id = getattr(user, "id", user)
        if user_id is None or user_id in seen:
            continue
        seen.add(user_id)
        db.session.add(Notification(user_id=user_id, message=message[:255],
                                    link=link))


def notify_once(user, message, link=None):
    """Notify unless an identical unread notification already exists."""
    exists = Notification.query.filter_by(user_id=user.id, message=message[:255],
                                          is_read=False).first()
    if not exists:
        notify([user], message, link)
