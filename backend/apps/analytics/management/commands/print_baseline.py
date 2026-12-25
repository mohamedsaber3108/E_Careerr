"""Print the six numbers as Markdown, with their definitions and samples. Reads only; holds no personal data."""
from django.core.management.base import BaseCommand

from apps.analytics import six_numbers


class Command(BaseCommand):
    help = "Print the six baseline numbers as Markdown (read only)."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=six_numbers.WINDOW_DAYS)

    def handle(self, *args, **options):
        data = six_numbers.build(max(1, options["days"]))
        self.stdout.write(f"# Baseline, last {data['days']} days\n\nTaken at {data['generated_at']}\n")
        self.stdout.write("| Number | Value | Sample | Definition |\n|---|---|---|---|")
        for metric in six_numbers.METRICS:
            row = data["numbers"][metric.key]
            value = six_numbers.shown(metric, row) or "not enough yet"
            self.stdout.write(f"| {metric.label_en} | {value} | {row['sample']} | {metric.definition_en} |")
        renewal = data["numbers"]["paid_conversion"]["renewal"]
        value = "not enough yet" if renewal["value"] is None else f"{renewal['value']:g}%"
        self.stdout.write(f"| Renewal | {value} | {renewal['sample']} | "
                          "Paid periods that ended in the period and were followed by another paid one. |")
