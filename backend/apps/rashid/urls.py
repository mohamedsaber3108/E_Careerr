"""
URL configuration for Rashid AI Assistant
"""

from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    ConversationViewSet,
    ProfileViewSet,
    StoryBankViewSet,
    get_usage_stats,
    get_config,
    execute_tool_endpoint,
    analyze_job,
    list_tools
)

from . import admin_rules_views, admin_views, memory_views, views_prefs, views_reactions, views_upgrade

app_name = "rashid"

# Router for ViewSets
router = DefaultRouter()
router.register(r'conversations', ConversationViewSet, basename='conversations')
router.register(r'profile', ProfileViewSet, basename='profile')
router.register(r'stories', StoryBankViewSet, basename='star-stories')

urlpatterns = [
    # Profile endpoint without pk (uses current user)
    path('my-profile/', ProfileViewSet.as_view({
        'get': 'retrieve',
        'post': 'create',
        'patch': 'partial_update',
        'put': 'update',
    }), name='profile-detail'),

    # ViewSet routes
    path('', include(router.urls)),

    # Additional endpoints
    path('usage/', get_usage_stats, name='usage-detail'),
    path('usage/history/', get_usage_stats, name='usage-history'),
    path('config/', get_config, name='config-detail'),

    # Tool endpoints
    path('tools/', list_tools, name='rashid-tools'),
    path('tools/execute/', execute_tool_endpoint, name='rashid-tool-execute'),

    # What Rashid remembers about the user (spec 05 task 4)
    path('reactions/config/', views_reactions.ReactionConfigView.as_view(), name='reaction-config'),
    path('upgrade-moment/', views_upgrade.UpgradeMomentView.as_view(), name='upgrade-moment'),
    path('reactions/prefs/', views_prefs.ReactionPrefsView.as_view(), name='reaction-prefs'),
    path('memory/', memory_views.MemoryListView.as_view(), name='memory'),
    path('memory/<int:memory_id>/', memory_views.MemoryDetailView.as_view(), name='memory-item'),

    # Admin: knowledge base (spec 05 task 2)
    path('admin/knowledge/', admin_views.KnowledgeListView.as_view(), name='admin-kb'),
    path('admin/knowledge/collections/<slug:kind>/', admin_views.KnowledgeCollectionView.as_view(),
         name='admin-kb-collection'),
    path('admin/knowledge/build/', admin_views.KnowledgeBuildView.as_view(), name='admin-kb-build'),
    path('admin/knowledge/<int:doc_id>/', admin_views.KnowledgeDetailView.as_view(), name='admin-kb-doc'),
    path('admin/knowledge/<int:doc_id>/restore/', admin_views.KnowledgeRestoreView.as_view(),
         name='admin-kb-restore'),

    # Admin: dynamic rules (spec 05 task 3)
    path('admin/rules/', admin_rules_views.RulesListView.as_view(), name='admin-rules'),
    path('admin/rules/test/', admin_rules_views.RulesTestView.as_view(), name='admin-rules-test'),
    path('admin/rules/<int:rule_id>/', admin_rules_views.RuleDetailView.as_view(), name='admin-rule'),

    # Job analysis
    path('analyze-job/<slug:job_slug>/', analyze_job, name='analyze-job'),
]
