from django.contrib.auth.forms import PasswordResetForm


class VerifiedEmailPasswordResetForm(PasswordResetForm):
    """Only verified addresses can receive recovery links."""

    def get_users(self, email):
        return (u for u in super().get_users(email) if u.email_verified)
