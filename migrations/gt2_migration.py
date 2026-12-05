from sqlalchemy import text
from app.database.session import engine

def migrate_gt2():
    print("Running GT2 index migrations on MySQL...")
    with engine.connect() as conn:
        res = conn.execute(text("SHOW INDEX FROM departures"))
        existing_indexes = {row[2] for row in res.fetchall()}

        if "ix_departures_package_start" not in existing_indexes:
            try:
                conn.execute(text("CREATE INDEX ix_departures_package_start ON departures (package_id, start_date)"))
                conn.commit()
                print("Created index ix_departures_package_start")
            except Exception as e:
                print("Warning creating ix_departures_package_start:", e)

        if "ix_departures_start_status" not in existing_indexes:
            try:
                conn.execute(text("CREATE INDEX ix_departures_start_status ON departures (start_date, status)"))
                conn.commit()
                print("Created index ix_departures_start_status")
            except Exception as e:
                print("Warning creating ix_departures_start_status:", e)

    print("GT2 index migration complete.")

if __name__ == "__main__":
    migrate_gt2()
