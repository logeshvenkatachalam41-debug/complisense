"""Create the Principal account, or reset its password.  Run:  python create_principal.py"""
import getpass

import accounts
import database as db

if __name__ == "__main__":
    db.init_db()
    name = input("Principal username: ")
    first = getpass.getpass("Password (8+ characters, typing is hidden): ")
    if first != getpass.getpass("Confirm password: "):
        print("Passwords do not match. Run again.")
    else:
        try:
            accounts.create_principal(name, first)
            print("Principal account saved.")
        except ValueError as error:
            print(error)
