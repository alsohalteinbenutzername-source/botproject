import sqlite3

db = sqlite3.connect(r"C:\Users\Praktikant\Documents\botproject\tycoon.db")
try:
    print(db.execute(
        "SELECT user_id, gold, wood, gold_mine, lumber_mill FROM players WHERE user_id = ?",
        (1575096800430260300,),
    ).fetchone())

    db.execute(
        "UPDATE players SET gold = ?, wood = ? WHERE user_id = ?",
        (9999999999, 999999999, 1575096800430260300),
    )
    db.commit()
finally:
    db.close()