import argparse
from getpass import getpass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from hr_platform.auth.models import HRUser
from hr_platform.auth.security import hash_password
from hr_platform.database import get_database_engine, validate_database_mode


def create_hr_account(email: str) -> None:
    normalized_email = email.strip().lower()
    if "@" not in normalized_email or len(normalized_email) > 320:
        raise SystemExit("Provide a valid email address.")

    password = getpass("New HR password (minimum 12 characters): ")
    confirmation = getpass("Confirm password: ")
    if len(password) < 12:
        raise SystemExit("Password must contain at least 12 characters.")
    if password != confirmation:
        raise SystemExit("Passwords do not match.")

    with Session(get_database_engine()) as database:
        validate_database_mode(database)
        if database.scalar(select(HRUser.id).where(HRUser.email == normalized_email)) is not None:
            raise SystemExit("An HR account with this email already exists.")
        database.add(HRUser(email=normalized_email, password_hash=hash_password(password)))
        try:
            database.commit()
        except IntegrityError:
            database.rollback()
            raise SystemExit("An HR account with this email already exists.") from None

    print("HR account created.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="hr-platform")
    subparsers = parser.add_subparsers(dest="command", required=True)
    create_parser = subparsers.add_parser("create-hr", help="Create an HR login account")
    create_parser.add_argument("--email", required=True)
    args = parser.parse_args()

    if args.command == "create-hr":
        create_hr_account(args.email)


if __name__ == "__main__":
    main()
