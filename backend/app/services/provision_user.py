"""Create a SupportIQ account from a trusted operator shell."""

import argparse
from getpass import getpass

from email_validator import validate_email
from sqlalchemy import select

from app.core.security import hash_password
from app.db import SessionLocal
from app.models import Role, User, UserRole
from app.services.seed import ROLES
from app.services.time_service import utc_now


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    parser.add_argument("name")
    parser.add_argument("role", choices=ROLES)
    args = parser.parse_args()
    address = validate_email(args.email, check_deliverability=False).normalized.lower()
    if len(address) > 200 or not 2 <= len(args.name.strip()) <= 120:
        parser.error("Email or name is outside the supported length")
    password = getpass("Password: ")
    if not 14 <= len(password) <= 200 or password != getpass("Confirm password: "):
        parser.error("Use a matching password of 14 to 200 characters")

    with SessionLocal.begin() as db:
        role = db.scalar(select(Role).where(Role.name == args.role))
        if role is None:
            parser.error("Start the migrated application once to initialize roles")
        if db.scalar(select(User.id).where(User.email == address)) is not None:
            parser.error("Account already exists")
        user = User(email=address, full_name=args.name.strip(), password_hash=hash_password(password),
                    is_active=True, created_at=utc_now())
        db.add(user)
        db.flush()
        db.add(UserRole(user_id=user.id, role_id=role.id))
    print("Account created.")


if __name__ == "__main__":
    main()
