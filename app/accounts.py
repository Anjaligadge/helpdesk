"""Users: creating them and checking their passwords."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ROLES, User
from .security import DUMMY_HASH, USERNAME_RE, hash_password, password_problem, verify_password


def authenticate(db: Session, username: str, password: str) -> User | None:
    """Return the user if the password is right and the account is active."""
    user = db.scalars(select(User).where(User.username == username.strip().lower())).first()
    if user is None:
        verify_password(password, DUMMY_HASH)   # same work as a real check, so timing gives nothing away
        return None
    if not verify_password(password, user.password_hash) or not user.active:
        return None
    return user


def validate_new_user(db: Session, username: str, display_name: str, role: str, password: str) -> dict[str, str]:
    errors: dict[str, str] = {}
    if not USERNAME_RE.match(username):
        errors["username"] = "Use 3 to 50 lower-case letters, digits, dots, dashes or underscores."
    elif db.scalars(select(User).where(User.username == username)).first():
        errors["username"] = "That username is already taken."
    if not 1 <= len(display_name) <= 100:
        errors["display_name"] = "Enter a name of 1 to 100 characters."
    if role not in ROLES:
        errors["role"] = "Choose agent or admin."
    problem = password_problem(password)
    if problem:
        errors["password"] = problem
    return errors


def create_user(db: Session, username: str, display_name: str, role: str, password: str) -> User:
    """Create a user. Callers validate first with validate_new_user."""
    user = User(username=username, display_name=display_name, role=role, password_hash=hash_password(password))
    db.add(user)
    db.commit()
    return user


def set_password(db: Session, user: User, password: str) -> None:
    user.password_hash = hash_password(password)
    db.commit()
