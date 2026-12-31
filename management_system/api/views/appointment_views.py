from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import IsAuthenticated, IsAdminUser
from management_system.api.serializers import (
    CustomerAppointmentSerializer,
    ProfessionalAppointmentSerializer,
    AppointmentUpdateSerializer,
    ReadAppointmentSerializer,
    BaseAppointmentSerializer
    )
from management_system.models import Appointment, User
from management_system.services.appointments_services import AppointmentService
from management_system.domain.exceptions import InvalidRole
from management_system.api.permissions import (
    IsAppointmentOwnerOrAdmin,
    IsAppointmentProfessional,
    IsEmailVerifiedForBooking,
)
from management_system.api.command_builders import build_create_appointment_command



class AppointmentCreateView(APIView):

    permission_classes = [IsAuthenticated, IsEmailVerifiedForBooking]

    def post(self, request):
          
        serializer = self._serializer_for(user = request.user, data = request.data)
                    
        serializer.is_valid(raise_exception = True)
        command = build_create_appointment_command(request.user, serializer.validated_data)
        appointment = AppointmentService.create_appointment(command)
        read_serializer = ReadAppointmentSerializer(instance = appointment)
        return Response(read_serializer.data, status = status.HTTP_201_CREATED)
    
    
    @staticmethod
    def _serializer_for(user, data):
        if user.role == User.Role.PROFESSIONAL:
            return ProfessionalAppointmentSerializer(data=data)
        if user.role == User.Role.CUSTOMER:
            return CustomerAppointmentSerializer(data=data)
        raise InvalidRole()


class AppointmentListView(ListAPIView):
    permission_classes = [IsAdminUser]
    queryset = Appointment.objects.all()
    serializer_class = BaseAppointmentSerializer


class AppointmentRetrieveView(RetrieveAPIView):
    permission_classes = [IsAuthenticated, IsAppointmentOwnerOrAdmin]
    queryset = Appointment.objects.all()
    serializer_class = BaseAppointmentSerializer

class AppointmentUpdateView(APIView):

    permission_classes = [IsAuthenticated, IsAppointmentOwnerOrAdmin]

    def patch(self, request, pk):
        appointment = AppointmentService.get_not_cancelled_appointment(pk)
        
        self.check_object_permissions(request, appointment)
        serializer = AppointmentUpdateSerializer(instance = appointment, data = request.data, partial = True)
        serializer.is_valid(raise_exception = True)

        AppointmentService.edit_appointment(appointment, serializer.validated_data.get('start_at'), request.user)
        read_serializer_result = ReadAppointmentSerializer(instance = appointment)    
        return Response(read_serializer_result.data,status = status.HTTP_200_OK)



class AppointmentCancelView(APIView):

    permission_classes = [IsAuthenticated, IsAppointmentOwnerOrAdmin]
    def put(self, request, pk):
        appointment = AppointmentService.get_not_cancelled_appointment(pk)

        self.check_object_permissions(request, appointment)

        AppointmentService.cancel_appointment(appointment, request.user)
        return Response({"message": f"Appointment with id {pk} has been cancelled"}, status = status.HTTP_200_OK)


class AppointmentCompleteView(APIView):

    permission_classes = [IsAuthenticated, IsAppointmentProfessional]

    def post(self, request, pk):
        appointment = AppointmentService.get_not_cancelled_appointment(pk)

        self.check_object_permissions(request, appointment)

        AppointmentService.complete_appointment(appointment)
        read_serializer = ReadAppointmentSerializer(instance = appointment)
        return Response(read_serializer.data, status = status.HTTP_200_OK)
        
        
        