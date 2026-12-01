"""Local POS accounts and password verification."""

from dataclasses import dataclass
from hashlib import scrypt
from hmac import compare_digest
from secrets import token_bytes, token_urlsafe


@dataclass(frozen=True)
class Account:
    user_id: str
    role: str


def _hash(password, salt):
    return scrypt(password.encode("utf-8"), salt=salt, n=2**15, r=8, p=3,
                  maxmem=64 * 1024 * 1024, dklen=32)


def initialize_accounts(database):
    """Return generated credentials only when provisioning a new database."""
    database.execute("""
        CREATE TABLE IF NOT EXISTS accounts (
            user_id TEXT PRIMARY KEY,
            role TEXT NOT NULL CHECK(role IN ('owner', 'staff')),
            salt BLOB NOT NULL,
            password_hash BLOB NOT NULL
        )
    """)
    with database:
        database.execute("BEGIN IMMEDIATE")
        if database.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
            return {}
        issued = {}
        for role in ("owner", "staff"):
            password = token_urlsafe(18)
            salt = token_bytes(16)
            database.execute("INSERT INTO accounts VALUES (?, ?, ?, ?)",
                             (role, role, salt, _hash(password, salt)))
            issued[role] = password
        return issued


def authenticate(database, user_id, password):
    user_id = user_id.strip().casefold()
    row = database.execute("""
        SELECT role, salt, password_hash FROM accounts WHERE user_id = ?
    """, (user_id,)).fetchone()
    # Run the same password derivation when an ID is unknown.
    role, salt, expected = row or (None, b"\0" * 16, b"\0" * 32)
    if compare_digest(_hash(password, salt), expected) and role:
        return Account(user_id, role)
    return None


def change_password(database, account, current_password, new_password):
    if not 12 <= len(new_password) <= 256:
        raise ValueError("Use a password between 12 and 256 characters.")
    if not new_password.strip():
        raise ValueError("Enter a new password.")
    with database:
        database.execute("BEGIN IMMEDIATE")
        if authenticate(database, account.user_id, current_password) != account:
            raise ValueError("The current password is incorrect.")
        salt = token_bytes(16)
        database.execute("UPDATE accounts SET salt = ?, password_hash = ? WHERE user_id = ?",
                         (salt, _hash(new_password, salt), account.user_id))
