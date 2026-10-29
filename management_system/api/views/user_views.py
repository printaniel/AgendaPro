from  rest_framework.generics import ListAPIView
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework import status
from management_system.models import User
from management_system.api.serializers import (
    CustomerSerializer,
    PrivateProfessionalSerializer,
    ReadUserSerializer, 
    ChangePasswordSerializer
)

class UserListView(ListAPIView):
    permission_classes = [IsAdminUser]
    queryset = User.objects.all()
    serializer_class = ReadUserSerializer

class RoleSeparetedUserListView(APIView):

    permission_classes = [IsAdminUser]
    def get(self, request):

        professionals = User.objects.professionals()
        customers = User.objects.customers()

        customer_serializer = CustomerSerializer(customers, many = True)
        professional_serializer = PrivateProfessionalSerializer(professionals, many = True)

        return Response({'professionals': professional_serializer.data, 'customers': customer_serializer.data})
    
class ChangePasswordView(APIView):
    
    permission_classes = [IsAuthenticated]
    
    def post(self, request):
        serializer = ChangePasswordSerializer(data = request.data, context = {"request": request})
        serializer.is_valid(raise_exception = True)
        request.user.set_password(serializer.validated_data['new_password'])
        request.user.save(update_fields = ['password'])
        return Response(status= status.HTTP_204_NO_CONTENT)
        
    