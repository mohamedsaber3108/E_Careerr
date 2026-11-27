"""
Monitoring & Observability Views

Owner decision OD-17 (2026-11-26): all 8 routes are admin-only (role=admin,
like the admin API). Public liveness stays at /health/ (apps/core/views.py).
"""
import logging
import os
from rest_framework.decorators import api_view, permission_classes
from apps.core.permissions import IsAdminRole
from rest_framework.response import Response
from rest_framework import status

from apps.core.monitoring_service import get_monitoring_service

logger = logging.getLogger(__name__)


@api_view(['GET'])
@permission_classes([IsAdminRole])
def health_check(request):
    """
    Health check endpoint — performs real DB and Redis connectivity checks.
    Returns 503 when a critical component is down.
    """
    from django.db import connection
    from django.utils import timezone

    components = {}
    all_healthy = True

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        components["database"] = "healthy"
    except Exception:
        logger.warning("monitoring health: database check failed", exc_info=True)
        components["database"] = "unhealthy"
        all_healthy = False

    try:
        import redis as _redis
        r = _redis.from_url(os.getenv('CELERY_BROKER_URL', 'redis://localhost:6379/0'))
        r.ping()
        components["redis"] = "healthy"
    except Exception:
        logger.warning("monitoring health: redis check failed", exc_info=True)
        components["redis"] = "unhealthy"
        all_healthy = False

    http_status = status.HTTP_200_OK if all_healthy else status.HTTP_503_SERVICE_UNAVAILABLE
    return Response({
        "status": "healthy" if all_healthy else "unhealthy",
        "service": "ecareer-backend",
        "timestamp": timezone.now().isoformat(),
        "components": components,
    }, status=http_status)


@api_view(['GET'])
@permission_classes([IsAdminRole])
def detailed_health_check(request):
    """
    Detailed health check endpoint.
    
    Returns comprehensive health status including:
    - Database connection
    - Redis connection
    - Celery workers
    - Sentry status
    """
    monitoring_service = get_monitoring_service()
    health_status = monitoring_service.get_health_status()
    
    # Add database status
    try:
        from django.db import connection
        connection.cursor()
        db_status = "healthy"
    except Exception as e:
        db_status = f"unhealthy: {str(e)}"
    
    # Add Redis status
    try:
        import redis
        r = redis.from_url(os.getenv('CELERY_BROKER_URL', 'redis://localhost:6379/0'))
        r.ping()
        redis_status = "healthy"
    except Exception as e:
        redis_status = f"unhealthy: {str(e)}"
    
    return Response({
        "status": "healthy" if db_status == "healthy" and redis_status == "healthy" else "degraded",
        "service": "ecareer-backend",
        "timestamp": health_status["monitoring_service"]["timestamp"],
        "components": {
            "database": db_status,
            "redis": redis_status,
            "sentry": "enabled" if monitoring_service.sentry_enabled else "disabled",
        },
    }, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAdminRole])
def metrics(request):
    """
    Metrics endpoint — returns real accumulated metrics from the singleton.
    """
    from apps.core.services.prometheus_metrics import get_prometheus_metrics

    prom = get_prometheus_metrics()
    return Response(prom.get_metrics(), status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAdminRole])
def sentry_test(request):
    """
    Sentry test endpoint.
    
    Triggers a test exception to verify Sentry is working.
    """
    try:
        # Trigger a test exception
        raise Exception("Test exception from Sentry test endpoint")
    except Exception as e:
        monitoring_service = get_monitoring_service()
        monitoring_service.capture_exception(e, {"test": True})
        
        return Response({
            "message": "Test exception sent to Sentry",
            "sentry_enabled": monitoring_service.sentry_enabled,
        }, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAdminRole])
def health_history(request):
    """
    Get health check history.
    
    Returns a list of health check records for all components.
    """
    from .models import HealthCheck
    from .serializers import HealthCheckSerializer
    
    health_checks = HealthCheck.objects.all().order_by('-checked_at')[:100]
    serializer = HealthCheckSerializer(health_checks, many=True)
    
    return Response(serializer.data, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAdminRole])
def metrics_history(request):
    """
    Get performance metrics history.
    
    Returns a list of performance metric records.
    """
    from .models import PerformanceMetric
    from .serializers import PerformanceMetricSerializer
    
    metrics = PerformanceMetric.objects.all().order_by('-recorded_at')[:100]
    serializer = PerformanceMetricSerializer(metrics, many=True)
    
    return Response(serializer.data, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAdminRole])
def error_logs(request):
    """
    Get error logs.
    
    Returns a list of error log records.
    """
    from .models import ErrorLog
    from .serializers import ErrorLogSerializer
    
    errors = ErrorLog.objects.all().order_by('-created_at')[:100]
    serializer = ErrorLogSerializer(errors, many=True)
    
    return Response(serializer.data, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAdminRole])
def uptime_records(request):
    """
    Get uptime records.
    
    Returns a list of uptime records.
    """
    from .models import UptimeRecord
    from .serializers import UptimeRecordSerializer
    
    uptime = UptimeRecord.objects.all().order_by('-recorded_at')[:100]
    serializer = UptimeRecordSerializer(uptime, many=True)
    
    return Response(serializer.data, status=status.HTTP_200_OK)
