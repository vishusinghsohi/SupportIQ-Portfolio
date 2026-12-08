"""Backfill existing portfolio knowledge bases and rebuild their MiniLM indexes."""

from argparse import ArgumentParser
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal, set_scope
from app.models import User
from app.models.accounts import LEGACY_ORG_ID, Membership, Organization, Workspace
from app.services.portfolio_access import PREFIX, address
from app.services.portfolio_knowledge import seed_portfolio_knowledge
from app.services.self_service import WORKSPACE_SLUG
from app.services.semantic_search import index_documents


def portfolio_organizations(db: Session) -> list[int]:
    candidates = db.execute(
        select(Organization.id, Organization.name, Workspace.slug)
        .join(Workspace, Workspace.organization_id == Organization.id)
        .where(Organization.legacy.is_(False), Organization.id != LEGACY_ORG_ID,
               (Workspace.slug == WORKSPACE_SLUG) | Organization.name.startswith(PREFIX))
        .order_by(Organization.id)
    ).all()
    eligible = set()
    for organization_id, name, slug in candidates:
        if slug == WORKSPACE_SLUG:
            eligible.add(organization_id)
            continue
        grant = name.removeprefix(PREFIX)
        if slug != "default" or not re.fullmatch(r"[a-f0-9]{16}", grant):
            continue
        # Invitation workspaces predate the portfolio slug. Match their dormant
        # owner and membership as well as the generated workspace name.
        owner = db.scalar(select(User.id).join(Membership, Membership.user_id == User.id).where(
            Membership.organization_id == organization_id, Membership.role == "administrator",
            User.email == address(grant, "owner"), User.is_active.is_(False),
        ))
        if owner is not None:
            eligible.add(organization_id)
    return sorted(eligible)


def backfill_organization(db: Session, organization_id: int) -> tuple[int, int]:
    if organization_id not in portfolio_organizations(db):
        raise ValueError("Organization is not an existing portfolio workspace")
    set_scope(db, organization_id)
    db.scalar(select(Organization.id).where(Organization.id == organization_id).with_for_update())
    added = seed_portfolio_knowledge(db, semantic_search=False)
    return added, index_documents(db, preserve_rows=True)


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--organization", type=int, action="append", help="Limit to specific organization IDs")
    parser.add_argument("--apply", action="store_true", help="Apply changes. By default, list eligible targets.")
    args = parser.parse_args()
    with SessionLocal() as db:
        eligible = portfolio_organizations(db)
    targets = sorted(set(args.organization)) if args.organization else eligible
    if not set(targets).issubset(eligible):
        parser.error("Each requested organization must be an existing portfolio workspace")
    print("Portfolio organization IDs:", ", ".join(map(str, targets)) or "none")
    if args.apply:
        for organization_id in targets:
            with SessionLocal.begin() as db:
                added, indexed = backfill_organization(db, organization_id)
            print(f"Organization {organization_id}: inserted {added} policies, indexed {indexed} passages", flush=True)


if __name__ == "__main__":
    main()
