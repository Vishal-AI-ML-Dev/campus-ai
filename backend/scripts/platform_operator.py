"""Manage CampusAI operators (who review institute applications).

    uv run python -m scripts.platform_operator add <email> "<full name>"
    uv run python -m scripts.platform_operator remove <email>
    uv run python -m scripts.platform_operator list

Uses MIGRATION_DATABASE_URL (the owner role): the application's own database
role cannot write this table, so no API bug can create an operator. ``add``
creates a NEW account in the internal "campusai-operations" institute and asks
for its password without echo. An existing account is never promoted, because
its institute's admins could reset its password.
"""

import getpass
import sys

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models import PlatformOperator, Tenant, User, UserRole

OPERATIONS_SLUG = "campusai-operations"
MIN_PASSWORD = 12


def add(db: Session, email: str, full_name: str, password: str) -> User:
    try:
        email = TypeAdapter(EmailStr).validate_python(email.strip()).lower()
    except ValidationError:
        raise SystemExit("That is not a valid e-mail address.")
    if len(password) < MIN_PASSWORD:
        raise SystemExit(f"The password needs at least {MIN_PASSWORD} characters.")
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise SystemExit("An account with this e-mail already exists; operators need their own account.")
    tenant = db.scalar(select(Tenant).where(Tenant.slug == OPERATIONS_SLUG))
    if tenant is None:
        tenant = Tenant(name="CampusAI Operations", slug=OPERATIONS_SLUG, is_active=True)
        db.add(tenant)
        db.flush()
    user = User(tenant_id=tenant.id, email=email, full_name=full_name.strip(),
                hashed_password=hash_password(password), role=UserRole.admin)
    db.add(user)
    db.flush()
    db.add(PlatformOperator(user_id=user.id))
    db.commit()
    return user


def remove(db: Session, email: str) -> bool:
    """Take the operator right away and disable the account."""
    user = db.scalar(select(User).where(User.email == email.lower().strip()))
    row = db.get(PlatformOperator, user.id) if user else None
    if row is None:
        return False
    db.delete(row)
    user.is_active = False
    db.commit()
    return True


def main(argv: list[str]) -> int:
    if not (argv[:1] == ["list"] and len(argv) == 1 or argv[:1] == ["remove"] and len(argv) == 2
            or argv[:1] == ["add"] and len(argv) == 3):
        print(__doc__)
        return 1
    if not settings.MIGRATION_DATABASE_URL:
        print("MIGRATION_DATABASE_URL (owner role) is not set.")
        return 1
    with Session(create_engine(settings.MIGRATION_DATABASE_URL, future=True)) as db:
        if argv[0] == "add":
            password = getpass.getpass("Password for the new operator: ")
            if password != getpass.getpass("Repeat: "):
                print("The passwords do not match.")
                return 1
            add(db, argv[1], argv[2], password)
            print("Operator created.")
        elif argv[0] == "remove":
            print("Operator removed." if remove(db, argv[1]) else "No such operator.")
        else:
            for email in db.scalars(select(User.email).join(PlatformOperator, PlatformOperator.user_id == User.id)):
                print(email)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
