from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from management_system.api.permissions import IsCustomerOrAdmin
from management_system.api.serializers import AvailabilityQuerySerializer
from management_system.services.availability_services import AvailabilityService


class AppointmentAvailabilityView(APIView):
    permission_classes = [IsAuthenticated, IsCustomerOrAdmin]

    def post(self, request):
        serializer = AvailabilityQuerySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        slots = AvailabilityService.get_availability(
            professional=serializer.validated_data["professional"],
            service=serializer.validated_data["service"],
            on_date=serializer.validated_data["date"],
        )
        return Response(slots, status=status.HTTP_200_OK)
