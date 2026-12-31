from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.generics import ListAPIView, RetrieveAPIView, UpdateAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated, IsAdminUser
from management_system.api.serializers import UserRegisterSerilizer, ReadUserSerializer, UserUpdateSerializer
from management_system.models import User
from management_system.api.permissions import IsCustomerOrAdmin, IsOwnerOrAdmin
from management_system.domain.exceptions import EntityNotFound
from management_system.services import email_services


class CustomerCreateView(APIView):

    permission_classes = [AllowAny]

    def post(self, request):

        serializer = UserRegisterSerilizer(
            data = request.data,
            context = {"role": "customer"},
        )

        if serializer.is_valid():
            user = serializer.save(role = 'customer')
            email_services.send_verification_email_safely(user)
            return Response(serializer.data, status = status.HTTP_201_CREATED)
        return Response({"error":serializer.errors}, status = status.HTTP_400_BAD_REQUEST )

class CustomerListView(ListAPIView):
    permission_classes = [IsAuthenticated, IsAdminUser]
    queryset = User.objects.filter(role = 'customer')
    serializer_class = ReadUserSerializer

class CustomerRetrieveView(RetrieveAPIView):
    permission_classes = [IsAuthenticated, IsCustomerOrAdmin, IsOwnerOrAdmin]
    queryset = User.objects.filter(role = 'customer')
    serializer_class = ReadUserSerializer

class CustomerUpdateView(UpdateAPIView):
    permission_classes = [IsAuthenticated, IsCustomerOrAdmin, IsOwnerOrAdmin]
    queryset = User.objects.filter(role = 'customer')
    serializer_class = UserUpdateSerializer

class CustomerDestroyView(APIView):
    permission_classes = [IsAuthenticated, IsCustomerOrAdmin, IsOwnerOrAdmin]
    
    def delete(self, request, pk):
        try:
            customer = User.objects.customers().get(id = pk)
        except User.DoesNotExist:
            raise EntityNotFound('customer', pk)
        
        self.check_object_permissions(request, customer)
        customer.deactivate()
        return Response(status = status.HTTP_204_NO_CONTENT)


