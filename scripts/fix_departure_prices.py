"""
One-time database migration script: fix_departure_prices.py
Ensures every Departure has a valid canonical `price` (in integer paise),
filling it from `price_override` or `package.base_price` when empty or inconsistent.
Keeps legacy `price_override` in sync.
Safe to run multiple times (idempotent) with --dry-run option.

Usage:
    python -m scripts.fix_departure_prices [--dry-run]
"""
import argparse
import sys
import os

# Ensure backend root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.database.session import SessionLocal
from app.models import Departure, Package


def fix_departure_prices(dry_run: bool = False) -> int:
    with SessionLocal() as db:
        departures = db.query(Departure).all()
        changed_count = 0
        total_count = len(departures)

        print(f"Scanning {total_count} departures in database... (dry_run={dry_run})")

        for dep in departures:
            pkg = dep.package
            target_price = None

            # 1. Determine canonical price
            if dep.price is not None and dep.price > 0:
                target_price = dep.price
            elif dep.price_override is not None and dep.price_override > 0:
                target_price = dep.price_override
            elif pkg and pkg.base_price is not None and pkg.base_price > 0:
                target_price = pkg.base_price

            # If target_price could not be determined, fallback to 10,000 INR in paise (1,000,000)
            if not target_price:
                target_price = 1000000

            # 2. Check if update is needed
            needs_update = (dep.price != target_price) or (dep.price_override != target_price)

            if needs_update:
                old_price = dep.price
                old_override = dep.price_override
                print(
                    f"  [ID {dep.id}] '{pkg.title if pkg else 'Unknown'}' | "
                    f"old: price={old_price}, override={old_override} -> new: price={target_price}, override={target_price}"
                )
                if not dry_run:
                    dep.price = target_price
                    dep.price_override = target_price  # Keep legacy in sync
                changed_count += 1

        if not dry_run and changed_count > 0:
            db.commit()
            print(f"Successfully updated and committed {changed_count} of {total_count} departures.")
        elif dry_run:
            print(f"[DRY RUN] {changed_count} of {total_count} departures would be updated. No changes committed.")
        else:
            print(f"All {total_count} departures already have consistent prices. 0 rows changed.")

        return changed_count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fix departure prices in database")
    parser.add_argument("--dry-run", action="store_true", help="Simulate changes without committing")
    args = parser.parse_args()

    fix_departure_prices(dry_run=args.dry_run)
