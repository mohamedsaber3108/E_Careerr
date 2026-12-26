"""django-allauth adapter: its sign-up pages follow the same policy rule as POST /auth/register/."""
from allauth.account.adapter import DefaultAccountAdapter


class AccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request):
        from apps.legal.services import signup_policy_versions

        return signup_policy_versions() is not None and super().is_open_for_signup(request)
