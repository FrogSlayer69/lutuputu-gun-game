PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS profiles (
    player_id TEXT PRIMARY KEY,
    player_secret_hash TEXT NOT NULL DEFAULT '',
    username TEXT NOT NULL DEFAULT 'AGENT',
    rating INTEGER NOT NULL DEFAULT 1000 CHECK (rating BETWEEN 0 AND 4000),
    currency INTEGER NOT NULL DEFAULT 500 CHECK (currency >= 0),
    games_played INTEGER NOT NULL DEFAULT 0 CHECK (games_played >= 0),
    wins INTEGER NOT NULL DEFAULT 0 CHECK (wins >= 0),
    cosmetics_json TEXT NOT NULL DEFAULT '[]',
    equipped_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE INDEX IF NOT EXISTS profiles_rating_idx ON profiles(rating DESC, wins DESC);

CREATE TABLE IF NOT EXISTS friendships (
    player_id TEXT NOT NULL,
    friend_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','accepted','blocked')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (player_id, friend_id),
    FOREIGN KEY (player_id) REFERENCES profiles(player_id) ON DELETE CASCADE,
    FOREIGN KEY (friend_id) REFERENCES profiles(player_id) ON DELETE CASCADE,
    CHECK (player_id <> friend_id)
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    room_code TEXT NOT NULL,
    player_id TEXT NOT NULL,
    username TEXT NOT NULL,
    message TEXT NOT NULL CHECK (length(message) <= 120),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE INDEX IF NOT EXISTS chat_room_time_idx ON chat_messages(room_code, id DESC);

CREATE TABLE IF NOT EXISTS announcements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE IF NOT EXISTS tournaments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'dm',
    starts_at TEXT NOT NULL,
    max_players INTEGER NOT NULL DEFAULT 16 CHECK (max_players BETWEEN 2 AND 128),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','running','complete','cancelled')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE IF NOT EXISTS tournament_entries (
    tournament_id INTEGER NOT NULL,
    player_id TEXT NOT NULL,
    seed INTEGER,
    wins INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (tournament_id, player_id),
    FOREIGN KEY (tournament_id) REFERENCES tournaments(id) ON DELETE CASCADE,
    FOREIGN KEY (player_id) REFERENCES profiles(player_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS game_saves (
    save_key TEXT PRIMARY KEY,
    state_json TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE IF NOT EXISTS admin_codes (
    email TEXT PRIMARY KEY,
    code_hash TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS admin_sessions (
    token_hash TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS admin_settings (
    setting_key TEXT PRIMARY KEY,
    setting_value TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

INSERT INTO announcements (title, body)
SELECT 'Welcome back, agents', 'New weapons, abilities, and multiplayer modes are ready to play.'
WHERE NOT EXISTS (SELECT 1 FROM announcements);

INSERT INTO tournaments (title, mode, starts_at, max_players)
SELECT 'Weekly Arena Cup', 'dm', strftime('%Y-%m-%dT%H:%M:%fZ','now', '+7 days'), 16
WHERE NOT EXISTS (SELECT 1 FROM tournaments);
