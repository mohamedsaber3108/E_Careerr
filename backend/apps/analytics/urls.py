from django.urls import path
from apps.analytics.views import (
    AdminStatsView,
    AdminChartsView,
    ClickAnalyticsView,
    SearchAnalyticsView,
    ConversionAnalyticsView,
    ActivityLogListView,
)
from apps.analytics.views_events import EventIngestView
from apps.analytics.views_picks import DailyPicksView
from apps.analytics.views_plan import DailyPlanView
from apps.analytics.views_monthly import MonthlyReportView
from apps.analytics.views_dismiss import RecommendationDismissView
from apps.analytics.views_dashboard import AnalyticsDashboardView, UserJourneyView

urlpatterns = [
    path("events/", EventIngestView.as_view(), name="analytics-events"),
    path("daily-picks/", DailyPicksView.as_view(), name="analytics-daily-picks"),
    path("daily-plan/", DailyPlanView.as_view(), name="analytics-daily-plan"),
    path("monthly-report/", MonthlyReportView.as_view(), name="analytics-monthly-report"),
    path("recommendation-dismiss/", RecommendationDismissView.as_view(), name="analytics-recommendation-dismiss"),
    path("stats/", AdminStatsView.as_view(), name="analytics-stats"),
    path("charts/", AdminChartsView.as_view(), name="analytics-charts"),
    path("clicks/", ClickAnalyticsView.as_view(), name="analytics-clicks"),
    path("searches/", SearchAnalyticsView.as_view(), name="analytics-searches"),
    path("conversion/", ConversionAnalyticsView.as_view(), name="analytics-conversion"),
    path("activity-logs/", ActivityLogListView.as_view(), name="analytics-activity-logs"),
    path("dashboard/", AnalyticsDashboardView.as_view(), name="analytics-dashboard"),
    path("user/<int:user_id>/", UserJourneyView.as_view(), name="analytics-user-journey"),
]
