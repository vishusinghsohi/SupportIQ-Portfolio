"""Preview or apply a previously approved cutoff to closed tickets in one tenant."""

import argparse
from datetime import timedelta

from sqlalchemy import delete, func, select

from app.db import SessionLocal, set_scope
from app.models import Ticket
from app.models.accounts import AuthSession, EmailAction, Organization, RequestBucket
from app.services.time_service import utc_now


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--organization", type=int, required=True)
    parser.add_argument("--days", type=int, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--purge-expired-account-metadata", action="store_true",
                        help="Also expire global one-time actions, revocation records and limiter buckets")
    args = parser.parse_args()
    if args.organization <= 1 or args.days < 90:
        parser.error("Choose a beta organization and a retention window of at least 90 days")
    now = utc_now()
    cutoff = now - timedelta(days=args.days)
    with SessionLocal.begin() as db:
        if db.get(Organization, args.organization) is None:
            parser.error("Organization was not found")
        set_scope(db, args.organization)
        eligible = (Ticket.organization_id == args.organization, Ticket.status == "Closed", Ticket.closed_at < cutoff)
        count = db.scalar(select(func.count(Ticket.id)).where(*eligible))
        print(f"Organization {args.organization}: {count} eligible closed tickets before {cutoff.date()}.")
        if args.apply:
            db.execute(delete(Ticket).where(*eligible))
            if args.purge_expired_account_metadata:
                stale = now - timedelta(days=7)
                db.execute(delete(EmailAction).where(EmailAction.expires_at < stale))
                db.execute(delete(AuthSession).where(AuthSession.expires_at < stale))
                db.execute(delete(RequestBucket).where(RequestBucket.window < int(stale.timestamp()) // 60))
            print("Approved retention applied.")


if __name__ == "__main__":
    main()
