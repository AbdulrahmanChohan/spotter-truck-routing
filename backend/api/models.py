import uuid

from django.db import models


class RouteAnalysisSnapshot(models.Model):
    """Persists raw route geometry and 48h+ weather window for instant slider re-scoring."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    mode = models.CharField(max_length=16)
    data_source = models.CharField(max_length=64)
    demo_disclaimer = models.TextField(null=True, blank=True)
    origin_json = models.JSONField()
    destination_json = models.JSONField()
    base_departure_utc = models.DateTimeField()
    checkpoint_interval_miles = models.PositiveSmallIntegerField()
    truck_load_weight_lbs = models.FloatField()
    routes_json = models.JSONField()
    weather_json = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
