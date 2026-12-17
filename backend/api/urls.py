from django.urls import path

from .views import (
    AnalysisDetailView,
    AnalyzeRoutesView,
    DemoScenariosView,
    HealthView,
    WeatherPointCheckView,
)

urlpatterns = [
    path("health/", HealthView.as_view(), name="health"),
    path("demo-scenarios/", DemoScenariosView.as_view(), name="demo-scenarios"),
    path("routes/analyze/", AnalyzeRoutesView.as_view(), name="analyze-routes"),
    path("analyses/<uuid:analysis_id>/", AnalysisDetailView.as_view(), name="analysis-detail"),
    path("weather/check/", WeatherPointCheckView.as_view(), name="weather-check"),
]
