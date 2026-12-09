import pytest
from django.core.management import call_command
from django.test import Client

from apps.accounts.models import User


@pytest.fixture
def seeded(db):
    call_command("seed_demo")


def make_user(name, role="user", **kw):
    u = User.objects.create_user(username=name, password="pw-12345-x", role=role, **kw)
    return u


@pytest.fixture
def alice(db):
    return make_user("alice")


@pytest.fixture
def bob(db):
    return make_user("bob")


@pytest.fixture
def admin(db):
    return make_user("root", role="admin")


@pytest.fixture
def operator(db):
    return make_user("ops", role="operator")


def client_for(user=None):
    c = Client(HTTP_HOST="localhost")
    if user:
        c.force_login(user)
    return c


@pytest.fixture
def anon():
    return client_for()


@pytest.fixture
def as_user():
    return client_for


@pytest.fixture(autouse=True)
def _run_on_commit_immediately(monkeypatch):
    """pytest wraps tests in a transaction, so on_commit hooks (search reindex, job defer) would never fire."""
    from django.db import transaction
    monkeypatch.setattr(transaction, "on_commit", lambda func, using=None, robust=False: func())
