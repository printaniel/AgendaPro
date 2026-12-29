from management_system.api.serializers import WorkScheduleSerializer, WorkTimeSlotOutputSerializer
from management_system.models import WorkTimeSlot
from management_system.services.work_days_services import WorkTimeSlotService
from management_system.api.permissions import IsProfessionalOrAdmin
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

class WorkDaysWriteView(APIView):
    """Vista para crear los días de trabajo de un profesional."""
    permission_classes = [IsAuthenticated, IsProfessionalOrAdmin]
    def post(self, request):
        serializer = WorkScheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        work_days_data = serializer.validated_data['work_days']
        WorkTimeSlotService.replace_work_days(request.user, work_days_data)
        return Response({"message": "Work days created successfully."}, status=status.HTTP_201_CREATED)

class WorkDaysListView(APIView):
    """Vista que un profesional pueda ver sus dias de trabajo."""
    permission_classes = [IsAuthenticated, IsProfessionalOrAdmin]
    
    def get(self, request):
        professional = request.user
        work_days = WorkTimeSlot.objects.filter(professional=professional)
        serializer = WorkTimeSlotOutputSerializer(work_days, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)
    
class WorkDaysListViewForClient(APIView):
    """Vista que un cliente pueda ver los dias de trabajo de un profesional."""
    permission_classes = [IsAuthenticated]
    
    def get(self, request, professional_id):
        work_days = WorkTimeSlot.objects.filter(professional__id=professional_id)
        serializer = WorkTimeSlotOutputSerializer(work_days, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)