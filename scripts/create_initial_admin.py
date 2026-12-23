"""Create the first administrator in the database configured for this app."""

from getpass import getpass

from werkzeug.security import generate_password_hash

from website import create_app, db
from website.models import User


def main():
    app = create_app()
    with app.app_context():
        if db.session.query(User.id).first() is not None:
            raise SystemExit(
                'This database already has a user. Use the normal user management page instead.'
            )

        full_name = input('Administrator full name: ').strip()
        username = input('Administrator username: ').strip()
        email = input('Administrator email: ').strip()
        password = getpass('Administrator password (minimum 6 characters): ')
        confirm = getpass('Confirm password: ')

        if not all((full_name, username, email, password)):
            raise SystemExit('All fields are required.')
        if len(password) < 6:
            raise SystemExit('Password must be at least 6 characters.')
        if password != confirm:
            raise SystemExit('Passwords do not match.')

        user = User(
            full_name=full_name,
            username=username,
            email=email,
            role='Admin',
            password=generate_password_hash(password, method='pbkdf2:sha256'),
        )
        db.session.add(user)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise

        print(f'Administrator {username!r} created in the {app.config["DB_BACKEND"]} database.')


if __name__ == '__main__':
    main()
