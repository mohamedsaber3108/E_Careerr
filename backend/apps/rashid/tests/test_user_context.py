"""Regression test for audit CAR-018: Rashid must not invent a years-of-experience figure."""

from types import SimpleNamespace

from django.test import SimpleTestCase

from apps.rashid.service import RashidService


def _user_with_experiences(experiences):
    brain = SimpleNamespace(
        confidence_score=0.9,
        skills={},
        goals=[],
        preferences={},
        ai_observations={},
        history_summary={"experiences": experiences},
        learning={},
    )
    return SimpleNamespace(rashid_profile=None, career_brain=brain)


class RashidUserContextTests(SimpleTestCase):
    def test_counts_roles_instead_of_claiming_years(self):
        user = _user_with_experiences(
            [{"title": "Data Analyst"}, {"title": "Intern"}, {"title": "Cashier"}]
        )
        ctx = RashidService()._build_user_context(user)
        self.assertIn("3 وظيفة", ctx)
        self.assertIn("Data Analyst", ctx)
        self.assertNotIn("سنوات", ctx)

    def test_no_experiences_adds_no_line(self):
        ctx = RashidService()._build_user_context(_user_with_experiences([]))
        self.assertNotIn("الخبرات السابقة", ctx)
