"""Average tokens and cost of each AI feature, from real calls. Read only.

    python manage.py print_ai_token_averages --days 30
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import Avg, Count
from django.utils import timezone

from apps.intelligence.models import AIUsage
from apps.payments.entitlements import ai_credit_cost
from apps.payments.plan_changes import usd_per_credit


class Command(BaseCommand):
    help = "Print average input and output tokens and cost per AI feature."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=30)

    def handle(self, *args, **opts):
        rows = (AIUsage.objects.filter(ok=True, created_at__gte=timezone.now() - timedelta(days=opts["days"]))
                .order_by().values("feature", "model_id")
                .annotate(calls=Count("id"), tin=Avg("tokens_in"), tout=Avg("tokens_out"), cost=Avg("cost_usd"))
                .order_by("-calls"))
        self.stdout.write("feature | model | calls | tokens in | tokens out | USD per call | credits per call")
        for r in rows:
            self.stdout.write(f"{r['feature'] or '-'} | {r['model_id'] or '-'} | {r['calls']} | {r['tin']:.0f} | "
                              f"{r['tout']:.0f} | {r['cost']:.6f} | {ai_credit_cost(r['feature'], 1)}")
        unit, real = usd_per_credit()
        self.stdout.write(f"One credit costs USD {unit:.6f} ({'measured' if real else 'assumed, too few calls yet'}).")
