from django.urls import path
from assessment.views import assess, demo, health, location_suggestions

urlpatterns = [
    path("api/health", health),
    path("api/assessments", assess),
    path("api/assessments/demo", demo),
    path("api/locations/suggest", location_suggestions),
]

