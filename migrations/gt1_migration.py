from sqlalchemy import text
from app.database.session import engine

def migrate_gt1():
    print("Running GT1 migrations on MySQL...")
    with engine.connect() as conn:
        # Check departures columns
        res = conn.execute(text("SHOW COLUMNS FROM departures"))
        existing_cols = {row[0] for row in res.fetchall()}

        alter_statements = []
        if "end_date" not in existing_cols:
            alter_statements.append("ADD COLUMN end_date DATE NULL")
        if "early_bird_price" not in existing_cols:
            alter_statements.append("ADD COLUMN early_bird_price INT NULL")
        if "early_bird_until" not in existing_cols:
            alter_statements.append("ADD COLUMN early_bird_until DATE NULL")
        if "price_by_room" not in existing_cols:
            alter_statements.append("ADD COLUMN price_by_room JSON NULL")
        if "tags" not in existing_cols:
            alter_statements.append("ADD COLUMN tags JSON NULL")
        if "tour_leader_id" not in existing_cols:
            alter_statements.append("ADD COLUMN tour_leader_id INT NULL")
        if "sales_closed" not in existing_cols:
            alter_statements.append("ADD COLUMN sales_closed BOOLEAN NOT NULL DEFAULT FALSE")
        if "notes" not in existing_cols:
            alter_statements.append("ADD COLUMN notes TEXT NULL")
        if "is_active" not in existing_cols:
            alter_statements.append("ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE")

        if alter_statements:
            sql = f"ALTER TABLE departures {', '.join(alter_statements)}"
            print("Executing:", sql)
            conn.execute(text(sql))
            conn.commit()
            print("Departures table successfully upgraded for GT1!")
        else:
            print("All departures columns already present.")

        # Ensure foreign key from departures to tour_leaders exists if tour_leaders table exists
        try:
            conn.execute(text("""
                ALTER TABLE departures 
                ADD CONSTRAINT fk_departures_tour_leader 
                FOREIGN KEY (tour_leader_id) REFERENCES tour_leaders(id) ON DELETE SET NULL
            """))
            conn.commit()
            print("Added fk_departures_tour_leader")
        except Exception as e:
            # Foreign key may already exist
            pass

if __name__ == "__main__":
    from app.database.session import init_db
    init_db()
    migrate_gt1()
