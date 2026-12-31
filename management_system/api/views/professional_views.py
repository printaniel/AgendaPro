from rest_framework.views import APIView
from rest_framework.generics import ListAPIView, RetrieveAPIView, UpdateAPIView, DestroyAPIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated, AllowAny
from management_system.models import User
from management_system.api.serializers import UserUpdateSerializer, PublicProfessionalSerializer, UserRegisterSerilizer
from management_system.api.permissions import IsProfessionalOrAdmin, IsOwnerOrAdmin
from management_system.domain.exceptions import EntityNotFound
from management_system.services import email_services

class ProfessionalCreateView(APIView):
    
    permission_classes = [AllowAny]  
     
    def post(self, request):
        serializer = UserRegisterSerilizer(
            data = request.data,
            context = {"role": "professional"},
        )     
        if serializer.is_valid():
            user = serializer.save(role = 'professional')
            email_services.send_verification_email_safely(user)
            return Response(serializer.data, status = status.HTTP_201_CREATED)
        return Response({"error": serializer.errors}, status = status.HTTP_400_BAD_REQUEST)
    

class ProfessionalListView(ListAPIView):
    permission_classes = [AllowAny]   
    queryset = User.objects.filter(role = 'professional')
    serializer_class = PublicProfessionalSerializer
    
class ProfessionalRetrieveView(RetrieveAPIView):
    permission_classes = [AllowAny]
    queryset = User.objects.filter(role = 'professional')
    serializer_class = PublicProfessionalSerializer

class ProfessionalUpdateView(UpdateAPIView):
    permission_classes = [IsAuthenticated, IsProfessionalOrAdmin, IsOwnerOrAdmin]
    queryset = User.objects.filter(role = 'professional')
    serializer_class = UserUpdateSerializer

class ProfessionalDestroyView(APIView):
    permission_classes = [IsAuthenticated, IsProfessionalOrAdmin, IsOwnerOrAdmin]
    
    def delete(self, request, pk):

        try:
            professional = User.objects.professionals().get(id = pk)
        except User.DoesNotExist:
            raise EntityNotFound('professional', pk)
        self.check_object_permissions(request, professional)
        professional.deactivate()
        return Response(status = status.HTTP_204_NO_CONTENT)
        
