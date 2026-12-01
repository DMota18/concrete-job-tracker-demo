"""Generate a password hash for APP_PASSWORD_HASH.

Usage:
    python hash_password.py
Then paste the printed value into your .env as:
    APP_PASSWORD_HASH=...
so no plaintext password is ever stored on the server.
"""

from __future__ import annotations

import getpass

from werkzeug.security import generate_password_hash


def main() -> None:
    pw = getpass.getpass("New app password: ")
    if not pw:
        raise SystemExit("empty password")
    if pw != getpass.getpass("Confirm password: "):
        raise SystemExit("passwords did not match")
    print("\nAdd this line to your .env (keep it secret):\n")
    print(f"APP_PASSWORD_HASH={generate_password_hash(pw)}")


if __name__ == "__main__":
    main()
