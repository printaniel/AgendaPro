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
        WorkTimeSlotService.validate_work_day_conflicts(request.user, work_days_data)
        
        professional = request.user
        
        # Eliminar los días de trabajo existentes del profesional
        WorkTimeSlot.objects.filter(professional=professional).delete()
        
        # Crear nuevos días de trabajo
        for work_day_data in work_days_data:
            WorkTimeSlot.objects.create(
                professional=professional,
                day=work_day_data['day'],
                start_time=work_day_data['start_time'],
                end_time=work_day_data['end_time']
            )
        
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