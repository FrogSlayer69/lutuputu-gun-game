"""Run the deployed D1 migration against stock SQLite as a schema smoke test."""
from pathlib import Path
import sqlite3
import unittest


class D1MigrationTests(unittest.TestCase):
    def test_migration_and_profile_store_chat_queries(self):
        migration = Path(__file__).parents[1] / "cloudflare" / "migrations" / "0001_init.sql"
        db = sqlite3.connect(":memory:")
        db.executescript(migration.read_text(encoding="utf-8"))
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"profiles", "friendships", "chat_messages", "announcements", "tournaments", "admin_sessions"}.issubset(tables))

        starter = '["hat_00","clothing_00","boots_00","glasses_00"]'
        equipped = '{"hat":"hat_00","clothing":"clothing_00","boots":"boots_00","glasses":"glasses_00"}'
        db.execute(
            "INSERT INTO profiles(player_id,player_secret_hash,username,rating,currency,games_played,wins,cosmetics_json,equipped_json) VALUES(?,?,?,1000,500,0,0,?,?) ON CONFLICT(player_id) DO UPDATE SET username=excluded.username,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')",
            ("player_1234567890", "hash", "AGENT", starter, equipped),
        )
        db.execute(
            "UPDATE profiles SET currency=?,cosmetics_json=?,equipped_json=?,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE player_id=? AND player_secret_hash=? AND currency>=?",
            (375, '["hat_00","clothing_00","boots_00","glasses_00","hat_01"]', '{"hat":"hat_01"}', "player_1234567890", "hash", 125),
        )
        db.execute("INSERT INTO chat_messages(room_code,player_id,username,message) VALUES(?,?,?,?)", ("GLOBAL", "player_1234567890", "AGENT", "hello"))
        balance = db.execute("SELECT currency FROM profiles WHERE player_id=?", ("player_1234567890",)).fetchone()[0]
        self.assertEqual(balance, 375)
        db.close()


if __name__ == "__main__":
    unittest.main()
