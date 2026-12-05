from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .engine import build_assessment, build_demo
from .providers import ProviderError, distance_m, geocode, route_options, suggest_locations


class AssessmentInput(serializers.Serializer):
    origin = serializers.CharField(max_length=160, trim_whitespace=True)
    destination = serializers.CharField(max_length=160, trim_whitespace=True)
    departure = serializers.DateTimeField()
    loadLb = serializers.FloatField(min_value=0, max_value=100000)
    spacingMiles = serializers.ChoiceField(choices=(10, 25, 50), default=25)

    def validate(self, values):
        now = timezone.now()
        departure = values["departure"]
        if not now - timedelta(minutes=5) <= departure <= now + timedelta(hours=48):
            raise serializers.ValidationError({"departure": "Choose a departure within the next 48 hours."})
        if values["origin"].casefold() == values["destination"].casefold():
            raise serializers.ValidationError({"destination": "Choose a different destination."})
        return values


@api_view(["GET"])
def health(request):
    return Response({"status": "ok", "liveRoutingConfigured": bool(settings.HERE_API_KEY)})


@api_view(["GET"])
def demo(request):
    return Response(build_demo())


@api_view(["GET"])
def location_suggestions(request):
    query = request.query_params.get("q", "").strip()
    if len(query) < 2 or len(query) > 160:
        return Response({"items": []})
    if not settings.HERE_API_KEY:
        return Response(
            {"detail": "Location suggestions require HERE_API_KEY."},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    try:
        return Response({"items": suggest_locations(query, settings.HERE_API_KEY)})
    except ProviderError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)


@api_view(["POST"])
def assess(request):
    form = AssessmentInput(data=request.data)
    form.is_valid(raise_exception=True)
    if not settings.HERE_API_KEY:
        return Response(
            {"detail": "Live routing is not configured. Add HERE_API_KEY to the backend environment, or explore the labeled sample trip."},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    values = form.validated_data
    try:
        origin = geocode(values["origin"], settings.HERE_API_KEY)
        destination = geocode(values["destination"], settings.HERE_API_KEY)
        if distance_m((origin["lat"], origin["lon"]), (destination["lat"], destination["lon"])) < 1000:
            return Response({"destination": ["Choose a destination at least one kilometer from the origin."]}, status=status.HTTP_400_BAD_REQUEST)
        routes = route_options(origin, destination, values["departure"], settings.HERE_API_KEY)
        result = build_assessment(origin, destination, values["departure"], values["loadLb"], values["spacingMiles"], routes)
        return Response(result)
    except ProviderError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
