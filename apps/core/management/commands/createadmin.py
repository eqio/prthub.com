"""Create (or promote) the first site administrator: manage.py createadmin --username admin [--password ...]."""
import getpass
import os

from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User


class Command(BaseCommand):
    help = "Create or promote a site administrator."

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True)
        parser.add_argument("--email", default="")
        parser.add_argument("--password", default=os.environ.get("PRTHUB_ADMIN_PASSWORD", ""))

    def handle(self, *a, username, email, password, **o):
        if not password:
            password = getpass.getpass("Password: ")
        if len(password) < 8:
            raise CommandError("Password must be at least 8 characters.")
        u, created = User.objects.get_or_create(username=username)
        u.role = User.ROLE_ADMIN
        u.is_superuser = True
        u.is_active = True
        if email:
            u.email = email
        u.set_password(password)
        u.save()
        self.stdout.write(self.style.SUCCESS(f"{'Created' if created else 'Updated'} administrator {username}."))
