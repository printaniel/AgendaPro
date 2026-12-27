from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from management_system.api.permissions import IsProfessionalOrAdmin
from management_system.api.serializers import (
    BlockedTimeCreateSerializer,
    BlockedTimeOutputSerializer,
    BlockedTimeUpdateSerializer,
)
from management_system.models import ProfessionalBlockedTime
from management_system.services.blocked_times_services import BlockedTimeService


class BlockedTimeListView(APIView):
    permission_classes = [IsAuthenticated, IsProfessionalOrAdmin]

    def get(self, request):
        blocked_times = ProfessionalBlockedTime.objects.all()
        if request.user.is_staff:
            professional_id = request.query_params.get("professional")
            if professional_id:
                blocked_times = blocked_times.filter(professional_id=professional_id)
        else:
            blocked_times = blocked_times.filter(professional=request.user)

        date_param = request.query_params.get("date")
        if date_param:
            parsed_date = parse_date(date_param)
            if parsed_date is None:
                raise ValidationError(
                    {"date": ["Date has wrong format. Use YYYY-MM-DD."]}
                )
            blocked_times = blocked_times.filter(date=parsed_date)

        blocked_times = blocked_times.order_by("date", "start_time", "id")
        serializer = BlockedTimeOutputSerializer(blocked_times, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class BlockedTimeCreateView(APIView):
    permission_classes = [IsAuthenticated, IsProfessionalOrAdmin]

    def post(self, request):
        serializer = BlockedTimeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        if request.user.is_staff:
            professional = serializer.validated_data.get("professional")
            if professional is None:
                raise ValidationError(
                    {"professional": ["This field is required for admin users."]}
                )
        else:
            professional = request.user

        blocked_time = BlockedTimeService.create_blocked_time(
            professional=professional,
            on_date=serializer.validated_data["date"],
            start_time=serializer.validated_data["start_time"],
            end_time=serializer.validated_data["end_time"],
        )
        return Response(
            BlockedTimeOutputSerializer(blocked_time).data,
            status=status.HTTP_201_CREATED,
        )


class BlockedTimeUpdateView(APIView):
    permission_classes = [IsAuthenticated, IsProfessionalOrAdmin]

    def patch(self, request, pk):
        serializer = BlockedTimeUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        blocked_time = BlockedTimeService.update_blocked_time(
            blocked_time_id=pk,
            actor=request.user,
            on_date=serializer.validated_data.get("date"),
            start_time=serializer.validated_data.get("start_time"),
            end_time=serializer.validated_data.get("end_time"),
        )
        return Response(
            BlockedTimeOutputSerializer(blocked_time).data,
            status=status.HTTP_200_OK,
        )


class BlockedTimeDeleteView(APIView):
    permission_classes = [IsAuthenticated, IsProfessionalOrAdmin]

    def delete(self, request, pk):
        BlockedTimeService.delete_blocked_time(pk, request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
