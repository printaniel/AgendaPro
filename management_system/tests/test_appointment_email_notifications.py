import logging
import smtplib
from datetime import time, timedelta
from unittest.mock import patch

import pytest
from django.core.mail import send_mail as django_send_mail
from django.db import transaction
from django.template.defaultfilters import date as date_filter
from django.utils import timezone

from management_system.api.command_builders import build_create_appointment_command
from management_system.domain.exceptions import AppointmentConflict
from management_system.models import Appointment, WorkTimeSlot
from management_system.services.appointments_services import AppointmentService
from management_system.services.email_services import (
    CLIENT_SUBJECT,
    PROFESSIONAL_SUBJECT,
    EmailSendError,
    send_appointment_confirmation,
    send_client_confirmation,
    send_email,
)
from management_system.tests.factories import AppointmentFactory


WEEKDAYS = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]


def future_midday(days_ahead: int = 1, hour: int = 10):
    return (timezone.localtime() + timedelta(days=days_ahead)).replace(
        hour=hour, minute=0, second=0, microsecond=0
    )


@pytest.fixture
def workday(professional):
    moment = future_midday()
    local = timezone.localtime(moment)
    return WorkTimeSlot.objects.create(
        professional=professional,
        day=WEEKDAYS[local.weekday()],
        start_time=time(9, 0),
        end_time=time(17, 0),
    )


@pytest.fixture
def create_command(customer, professional, service):
    return build_create_appointment_command(
        customer,
        {
            "customer": customer,
            "professional": professional,
            "service": service,
            "start_at": future_midday(),
        },
    )


@pytest.mark.django_db
class TestAppointmentEmailNotifications:
    def test_create_sends_confirmation_to_customer_and_professional(
        self,
        workday,
        professionalservice,
        customer,
        professional,
        create_command,
        django_capture_on_commit_callbacks,
        mailoutbox,
    ):
        with django_capture_on_commit_callbacks(execute=True):
            appointment = AppointmentService.create_appointment(create_command)

        assert Appointment.objects.filter(id=appointment.id).exists()
        assert len(mailoutbox) == 2
        recipients = {tuple(message.to) for message in mailoutbox}
        assert recipients == {(customer.email,), (professional.email,)}
        subjects = {message.subject for message in mailoutbox}
        assert subjects == {CLIENT_SUBJECT, PROFESSIONAL_SUBJECT}

    def test_edit_appointment_does_not_send_emails(
        self,
        workday,
        customer,
        professional,
        service,
        django_capture_on_commit_callbacks,
        mailoutbox,
    ):
        appointment = AppointmentFactory(
            customer=customer,
            professional=professional,
            service=service,
            start_at=future_midday(hour=10),
            end_at=future_midday(hour=11),
            duration=timedelta(hours=1),
        )

        with django_capture_on_commit_callbacks(execute=True):
            AppointmentService.edit_appointment(
                appointment,
                future_midday(hour=12),
                customer,
            )

        assert mailoutbox == []

    def test_failed_creation_does_not_send_emails(
        self,
        workday,
        professionalservice,
        professional,
        customer,
        service,
        create_command,
        django_capture_on_commit_callbacks,
        mailoutbox,
    ):
        AppointmentFactory(
            customer=customer,
            professional=professional,
            service=service,
            start_at=create_command.start_at,
            end_at=create_command.start_at + timedelta(hours=1),
            duration=timedelta(hours=1),
        )

        with django_capture_on_commit_callbacks(execute=True):
            with pytest.raises(AppointmentConflict):
                AppointmentService.create_appointment(create_command)

        assert len(mailoutbox) == 0
        assert Appointment.objects.count() == 1

    def test_rolled_back_transaction_does_not_send_emails(
        self,
        workday,
        professionalservice,
        customer,
        create_command,
        django_capture_on_commit_callbacks,
        mailoutbox,
    ):
        with django_capture_on_commit_callbacks(execute=True):
            with pytest.raises(RuntimeError):
                with transaction.atomic():
                    AppointmentService.create_appointment(create_command)
                    raise RuntimeError("rollback")

        assert mailoutbox == []
        assert Appointment.objects.count() == 0

    def test_client_transport_failure_does_not_prevent_professional_email(
        self,
        workday,
        professionalservice,
        customer,
        professional,
        create_command,
        django_capture_on_commit_callbacks,
        mailoutbox,
        caplog,
    ):
        caplog.set_level(logging.DEBUG)

        def flaky_send_mail(subject, message, from_email, recipient_list):
            if recipient_list == [customer.email]:
                raise smtplib.SMTPException("client transport failure")
            return django_send_mail(subject, message, from_email, recipient_list)

        with patch(
            "management_system.services.email_services.send_mail",
            side_effect=flaky_send_mail,
        ):
            with django_capture_on_commit_callbacks(execute=True):
                appointment = AppointmentService.create_appointment(create_command)

        assert Appointment.objects.filter(id=appointment.id).exists()
        assert len(mailoutbox) == 1
        assert mailoutbox[0].to == [professional.email]
        assert not [r for r in caplog.records if r.levelno >= logging.ERROR]

    def test_professional_transport_failure_does_not_prevent_client_email(
        self,
        workday,
        professionalservice,
        customer,
        professional,
        create_command,
        django_capture_on_commit_callbacks,
        mailoutbox,
        caplog,
    ):
        caplog.set_level(logging.DEBUG)

        def flaky_send_mail(subject, message, from_email, recipient_list):
            if recipient_list == [professional.email]:
                raise ConnectionRefusedError("professional transport failure")
            return django_send_mail(subject, message, from_email, recipient_list)

        with patch(
            "management_system.services.email_services.send_mail",
            side_effect=flaky_send_mail,
        ):
            with django_capture_on_commit_callbacks(execute=True):
                appointment = AppointmentService.create_appointment(create_command)

        assert Appointment.objects.filter(id=appointment.id).exists()
        assert len(mailoutbox) == 1
        assert mailoutbox[0].to == [customer.email]
        assert not [r for r in caplog.records if r.levelno >= logging.ERROR]

    def test_client_email_content(
        self,
        workday,
        professionalservice,
        customer,
        professional,
        service,
        create_command,
        django_capture_on_commit_callbacks,
        mailoutbox,
    ):
        with django_capture_on_commit_callbacks(execute=True):
            appointment = AppointmentService.create_appointment(create_command)

        client_message = next(m for m in mailoutbox if m.to == [customer.email])

        assert client_message.subject == CLIENT_SUBJECT
        assert customer.username in client_message.body
        assert professional.username in client_message.body
        assert service.service_name in client_message.body
        assert date_filter(appointment.start_at, "F j, Y") in client_message.body
        assert appointment.start_at.strftime("%H:%M") in client_message.body
        assert appointment.end_at.strftime("%H:%M") in client_message.body
        assert "confirmed" in client_message.body.lower()

    def test_professional_email_content(
        self,
        workday,
        professionalservice,
        customer,
        professional,
        service,
        create_command,
        django_capture_on_commit_callbacks,
        mailoutbox,
    ):
        with django_capture_on_commit_callbacks(execute=True):
            appointment = AppointmentService.create_appointment(create_command)

        professional_message = next(
            m for m in mailoutbox if m.to == [professional.email]
        )

        assert professional_message.subject == PROFESSIONAL_SUBJECT
        assert customer.username in professional_message.body
        assert professional.username in professional_message.body
        assert service.service_name in professional_message.body
        assert date_filter(appointment.start_at, "F j, Y") in professional_message.body
        assert appointment.start_at.strftime("%H:%M") in professional_message.body
        assert appointment.end_at.strftime("%H:%M") in professional_message.body
        assert "agenda" in professional_message.body.lower()

    def test_messages_are_plain_text_only(
        self,
        workday,
        professionalservice,
        create_command,
        django_capture_on_commit_callbacks,
        mailoutbox,
    ):
        with django_capture_on_commit_callbacks(execute=True):
            AppointmentService.create_appointment(create_command)

        assert len(mailoutbox) == 2
        for message in mailoutbox:
            assert message.content_subtype == "plain"
            assert message.alternatives == []
            assert message.message().get_content_type() == "text/plain"
            assert "<html" not in message.body.lower()

    def test_missing_client_email_only_sends_to_professional(
        self,
        workday,
        professionalservice,
        customer,
        professional,
        create_command,
        django_capture_on_commit_callbacks,
        mailoutbox,
    ):
        customer.email = "   "
        customer.save(update_fields=["email"])

        with django_capture_on_commit_callbacks(execute=True):
            AppointmentService.create_appointment(create_command)

        assert len(mailoutbox) == 1
        assert mailoutbox[0].to == [professional.email]

    def test_missing_professional_email_only_sends_to_client(
        self,
        workday,
        professionalservice,
        customer,
        professional,
        create_command,
        django_capture_on_commit_callbacks,
        mailoutbox,
    ):
        professional.email = ""
        professional.save(update_fields=["email"])

        with django_capture_on_commit_callbacks(execute=True):
            AppointmentService.create_appointment(create_command)

        assert len(mailoutbox) == 1
        assert mailoutbox[0].to == [customer.email]

    def test_send_callback_does_not_run_before_commit(
        self,
        workday,
        professionalservice,
        create_command,
        django_capture_on_commit_callbacks,
        mailoutbox,
    ):
        with django_capture_on_commit_callbacks(execute=False) as callbacks:
            AppointmentService.create_appointment(create_command)
            assert mailoutbox == []

        assert len(callbacks) == 1
        assert mailoutbox == []

        for callback in callbacks:
            callback()

        assert len(mailoutbox) == 2


class TestEmailSending:
    @pytest.mark.parametrize(
        "error",
        [
            smtplib.SMTPException("smtp failure"),
            ConnectionRefusedError("connection refused"),
        ],
    )
    def test_send_email_wraps_transport_errors(self, error):
        with patch(
            "management_system.services.email_services.send_mail",
            side_effect=error,
        ):
            with pytest.raises(EmailSendError):
                send_email("person@example.com", "Subject", "Body")

    def test_send_email_propagates_non_transport_errors(self):
        with patch(
            "management_system.services.email_services.send_mail",
            side_effect=ValueError("invalid header"),
        ):
            with pytest.raises(ValueError):
                send_email("person@example.com", "Subject", "Body")

    @pytest.mark.django_db
    def test_template_error_propagates_from_coordinator(self, appointment):
        with patch(
            "management_system.services.email_services.render_to_string",
            side_effect=ValueError("template error"),
        ):
            with pytest.raises(ValueError):
                send_appointment_confirmation(appointment)

    @pytest.mark.django_db
    def test_client_without_email_skips_sending(self, mailoutbox):
        appointment = AppointmentFactory(customer__email="")
        send_client_confirmation(appointment)
        assert mailoutbox == []
