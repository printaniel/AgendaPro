import smtplib

from django.core.mail import send_mail
from django.template.loader import render_to_string


CLIENT_SUBJECT = "Appointment confirmation"
PROFESSIONAL_SUBJECT = "New appointment scheduled"


class EmailSendError(Exception):
    pass


def send_email(recipient, subject, message):
    try:
        send_mail(subject, message, None, [recipient])
    except (smtplib.SMTPException, OSError) as exc:
        raise EmailSendError("Email transport failure") from exc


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
