"""Create a department staff account.  Run:  python create_staff.py
(The Principal can also do this inside the website: Staff Accounts.)"""
import getpass

import accounts
import database as db

if __name__ == "__main__":
    db.init_db()
    for number, name in enumerate(accounts.DEPARTMENTS, 1):
        print(f"  {number}. {name}")
    choice = input("Department number: ").strip()
    if not choice.isdigit() or not 1 <= int(choice) <= len(accounts.DEPARTMENTS):
        print("Invalid number. Run again.")
    else:
        name = input("Staff username: ")
        first = getpass.getpass("Password (8+ characters, typing is hidden): ")
        if first != getpass.getpass("Confirm password: "):
            print("Passwords do not match. Run again.")
        else:
            try:
                accounts.create_staff(name, first, accounts.DEPARTMENTS[int(choice) - 1])
                print("Staff account saved.")
            except ValueError as error:
                print(error)
