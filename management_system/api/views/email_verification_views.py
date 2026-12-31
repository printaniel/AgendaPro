from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from management_system.api.throttles import EmailVerificationResendThrottle
from management_system.services import email_services


class VerifyEmailView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, token):
        user = email_services.get_user_from_email_verification_token(token)
        if user is None:
            return Response(
                {"error": "Invalid or expired verification token"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not user.email_verified:
            user.email_verified = True
            user.save(update_fields=["email_verified"])

        return Response({"email_verified": True}, status=status.HTTP_200_OK)


class ResendVerificationEmailView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [EmailVerificationResendThrottle]

    def post(self, request):
        user = request.user
        if not user.email_verified:
            email_services.send_verification_email_safely(user)
        return Response(status=status.HTTP_204_NO_CONTENT)
