from  rest_framework.generics import ListAPIView
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAdminUser, IsAuthenticated, AllowAny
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
from management_system.api.throttles import ProgressiveIPLoginThrottle
from AgendaPro import settings
from django.http import JsonResponse
from django.contrib.auth import authenticate
from management_system.api.throttles import ProgressiveIPLoginThrottle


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


class LoginView(APIView):
    throttle_classes = [ProgressiveIPLoginThrottle]
    permission_classes = [AllowAny]

    def post(self, request):
        username = request.data.get('username')
        password = request.data.get('password')

        if not username or not password:
            return Response(
                {"error": "Username and password are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        throttle = self.get_throttles()[0]

        user = authenticate(request, username=username, password=password)

        if user is None:
            throttle.register_failure(request, self)
            return Response(
                {"error": "Invalid Credentials"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        # Éxito: resetea el castigo de esta IP
        throttle.reset_failures(request, self)

        refresh = RefreshToken.for_user(user)
        response = Response({"access": str(refresh.access_token)})
        response.set_cookie(
            key='refresh_token',
            value=str(refresh),
            httponly=True,
            secure=not settings.DEBUG,   # HTTPS en prod, HTTP en local
            samesite='Strict',
            max_age=7 * 24 * 60 * 60,
            path='/api/auth/',          
        )
        return response
    