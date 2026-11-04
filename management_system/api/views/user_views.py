from  rest_framework.generics import ListAPIView
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework import status
from rest_framework_simplejwt.views import TokenRefreshView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken, BlacklistedToken
from management_system.models import User
from management_system.api.serializers import (
    CustomerSerializer,
    PrivateProfessionalSerializer,
    ReadUserSerializer, 
    ChangePasswordSerializer
)
from django.http import JsonResponse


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
        for token in OutstandingToken.objects.filter(user=request.user):
            BlacklistedToken.objects.get_or_create(token=token)
        return Response(status= status.HTTP_204_NO_CONTENT)
    
    
    
class CookieTokenRefreshView(TokenRefreshView):
    def post(self, request, *args, **kwargs):
        refresh_token = request.COOKIES.get('refresh_token')
        if not refresh_token:
            return Response({"error": "No refresh token"}, status = 401)
        
        serializer = self.get_serializer(data = {"refresh": refresh_token})
        try:
            serializer.is_valid(raise_exception = True)
        except TokenError:
            return Response({"error": "Invalid or Expired token"}, status = 401)

        data = serializer.validated_data
        response = Response({"access": data["access"]})
        
        if 'refresh' in data:
            response.set_cookie(
                "refresh_token", data["refresh"],
                httponly=True, secure=True, samesite="Strict",
                max_age=7 * 24 * 60 * 60, path="/api/auth/",
            )
        return response

def login_view(request):
    user = User.objects.filter(request.get('username', '')).first()
    if not user or user.check_password(request.get('password'), ''):
        return Response({"error": "Invalid Credentials"}, status = status.HTTP_400_BAD_REQUEST)
    
    user.is_authenticated = True
    user.save()
    refresh = RefreshToken.for_user(user)
    response = JsonResponse({"access": str(refresh.access_token)})
    response.set_cookie(
        key = 'refresh_token',
        value = (str(refresh)),
        httponly = True,
        secure = True,
        samesite = 'Strict',
        max_age = 7 * 24 * 60 * 60,
        path = 'api/auth/'   
    )
    return response


        
    