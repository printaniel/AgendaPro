import smtplib

from django.conf import settings
from django.core import signing
from django.core.mail import send_mail
from django.template.loader import render_to_string


CLIENT_SUBJECT = "Appointment confirmation"
PROFESSIONAL_SUBJECT = "New appointment scheduled"
EMAIL_VERIFICATION_SUBJECT = "Verify your email address"
EMAIL_VERIFICATION_SALT = "email-verification"


class EmailSendError(Exception):
    pass


def send_email(recipient, subject, message):
    try:
        send_mail(subject, message, None, [recipient])
    except (smtplib.SMTPException, OSError) as exc:
        raise EmailSendError("Email transport failure") from exc


def generate_email_verification_token(user):
    return signing.dumps(
        {"uid": user.pk, "email": user.email},
        salt=EMAIL_VERIFICATION_SALT,
    )


def build_email_verification_url(user):
    token = generate_email_verification_token(user)
    base_url = settings.BACKEND_BASE_URL.rstrip("/")
    return f"{base_url}/api/auth/verify-email/{token}/"


def send_verification_email(user):
    recipient = _get_usable_email(user)
    if not recipient:
        return
    message = render_to_string(
        "emails/email_verification.txt",
        {
            "username": user.username,
            "verification_url": build_email_verification_url(user),
            "timeout_minutes": settings.EMAIL_VERIFICATION_TIMEOUT // 60,
        },
    )
    send_email(recipient, EMAIL_VERIFICATION_SUBJECT, message)


def send_verification_email_safely(user):
    try:
        send_verification_email(user)
    except EmailSendError:
        pass


def get_user_from_email_verification_token(token):
    try:
        payload = signing.loads(
            token,
            salt=EMAIL_VERIFICATION_SALT,
            max_age=settings.EMAIL_VERIFICATION_TIMEOUT,
        )
    except (signing.BadSignature, ValueError, TypeError):
        return None

    if not isinstance(payload, dict):
        return None

    uid = payload.get("uid")
    token_email = payload.get("email")
    if uid is None or not isinstance(token_email, str):
        return None

    from management_system.models import User

    try:
        user = User.objects.get(pk=uid)
    except (User.DoesNotExist, ValueError, TypeError):
        return None

    if not user.is_active:
        return None

    current_email = (user.email or "").strip().casefold()
    if current_email != token_email.strip().casefold():
        return None
    if not current_email:
        return None

    return user


def _get_usable_email(user):
    email = (user.email or "").strip()
    return email or None


def _appointment_context(appointment):
    return {
        "customer_name": appointment.customer.username,
        "professional_name": appointment.professional.username,
        "service_name": appointment.service.service_name,
        "start_at": appointment.start_at,
        "end_at": appointment.end_at,
    }


def send_client_confirmation(appointment):
    recipient = _get_usable_email(appointment.customer)
    if not recipient:
        return
    message = render_to_string(
        "emails/appointment_confirmation_client.txt",
        _appointment_context(appointment),
    )
    send_email(recipient, CLIENT_SUBJECT, message)


def send_professional_confirmation(appointment):
    recipient = _get_usable_email(appointment.professional)
    if not recipient:
        return
    message = render_to_string(
        "emails/appointment_confirmation_professional.txt",
        _appointment_context(appointment),
    )
    send_email(recipient, PROFESSIONAL_SUBJECT, message)


def send_appointment_confirmation(appointment):
    try:
        send_client_confirmation(appointment)
    except EmailSendError:
        pass

    try:
        send_professional_confirmation(appointment)
    except EmailSendError:
        pass
