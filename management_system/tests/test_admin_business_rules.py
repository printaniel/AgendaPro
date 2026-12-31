from datetime import datetime, time, timedelta

import pytest
from django.db import IntegrityError, connection, transaction
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from management_system.domain.commands import CreateAppointmentCommand
from management_system.domain.exceptions import AppointmentPastDate
from management_system.models import Appointment, ProfessionalBlockedTime, WorkTimeSlot
from management_system.services.appointments_services import AppointmentService
from management_system.tests.factories import DEFAULT_PASSWORD


WEEKDAYS = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]


def next_weekday_date(weekday: str):
    now = timezone.localtime()
    target = WEEKDAYS.index(weekday)
    days_ahead = (target - now.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return (now + timedelta(days=days_ahead)).date()


def at_local(on_date, hour, minute=0):
    return timezone.make_aware(
        datetime.combine(on_date, time(hour, minute)),
        timezone.get_current_timezone(),
    )


@pytest.fixture
def django_admin_client(admin):
    client = Client()
    assert client.login(username=admin.username, password=DEFAULT_PASSWORD)
    return client


@pytest.fixture
def prepared_booking(professional, customer, service, professionalservice_maker, work_time_slot_maker):
    on_date = next_weekday_date("monday")
    start_at = at_local(on_date, 10)
    work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
    professionalservice_maker(
        professional, service, price=10, duration=timedelta(hours=1)
    )
    return {
        "professional": professional,
        "customer": customer,
        "service": service,
        "on_date": on_date,
        "start_at": start_at,
    }


@pytest.mark.django_db
class TestAppointmentAdmin:

    def test_admin_cannot_use_standard_change_or_delete(self, django_admin_client, prepared_booking, appointment_maker):
        data = prepared_booking
        appointment = appointment_maker(
            data["professional"], data["customer"], data["service"],
            start_at=data["start_at"], price=10,
            duration=timedelta(hours=1),
            end_at=data["start_at"] + timedelta(hours=1),
        )
        change_url = reverse("admin:management_system_appointment_change", args=[appointment.pk])
        post_change = django_admin_client.post(change_url, {"start_at": "2030-01-01 10:00:00"})
        assert post_change.status_code == 403
        appointment.refresh_from_db()
        assert appointment.start_at == data["start_at"]

        delete_url = reverse("admin:management_system_appointment_delete", args=[appointment.pk])
        post_delete = django_admin_client.post(delete_url, {"post": "yes"})
        assert post_delete.status_code == 403
        assert Appointment.objects.filter(pk=appointment.pk).exists()

        add_url = reverse("admin:management_system_appointment_add")
        assert django_admin_client.post(add_url, {}).status_code == 403

    def test_admin_can_create_reschedule_and_cancel(self, django_admin_client, prepared_booking):
        data = prepared_booking
        create_url = reverse("admin:management_system_appointment_create")
        response = django_admin_client.post(
            create_url,
            {
                "customer": data["customer"].pk,
                "professional": data["professional"].pk,
                "service": data["service"].pk,
                "start_at": timezone.localtime(data["start_at"]).strftime("%Y-%m-%d %H:%M"),
            },
        )
        assert response.status_code == 302
        appointment = Appointment.objects.get()
        assert appointment.professional == data["professional"]

        reschedule_url = reverse(
            "admin:management_system_appointment_reschedule", args=[appointment.pk]
        )
        new_start = data["start_at"] + timedelta(hours=2)
        response = django_admin_client.post(
            reschedule_url,
            {"start_at": timezone.localtime(new_start).strftime("%Y-%m-%d %H:%M")},
        )
        assert response.status_code == 302
        appointment.refresh_from_db()
        assert appointment.start_at == new_start

        changelist_url = reverse("admin:management_system_appointment_changelist")
        response = django_admin_client.post(
            changelist_url,
            {
                "action": "cancel_appointments",
                "_selected_action": [str(appointment.pk)],
                "select_across": "0",
                "index": "0",
            },
        )
        assert response.status_code == 302
        appointment.refresh_from_db()
        assert appointment.status == Appointment.Status.CANCELLED

    def test_admin_create_rejects_past_date_with_message(self, django_admin_client, prepared_booking):
        data = prepared_booking
        create_url = reverse("admin:management_system_appointment_create")
        response = django_admin_client.post(
            create_url,
            {
                "customer": data["customer"].pk,
                "professional": data["professional"].pk,
                "service": data["service"].pk,
                "start_at": "2000-01-01 10:00",
            },
        )
        assert response.status_code == 200
        assert Appointment.objects.count() == 0
        assert b"past" in response.content

    def test_admin_create_respects_work_schedule_and_blocks(self, django_admin_client, prepared_booking, blocked_time_maker):
        data = prepared_booking
        create_url = reverse("admin:management_system_appointment_create")
        payload = {
            "customer": data["customer"].pk,
            "professional": data["professional"].pk,
            "service": data["service"].pk,
            "start_at": timezone.localtime(data["start_at"]).strftime("%Y-%m-%d %H:%M"),
        }
        blocked_time_maker(
            data["professional"], data["on_date"], time(10, 0), time(11, 0)
        )
        response = django_admin_client.post(create_url, payload)
        assert response.status_code == 200
        assert Appointment.objects.count() == 0


@pytest.mark.django_db
class TestWorkTimeSlotAdmin:

    def test_admin_cannot_use_standard_write_paths(self, django_admin_client, professional, work_time_slot_maker):
        slot = work_time_slot_maker(
            professional, "monday", time(9, 0), time(17, 0)
        )
        add_url = reverse("admin:management_system_worktimeslot_add")
        assert django_admin_client.post(add_url, {}).status_code == 403

        change_url = reverse(
            "admin:management_system_worktimeslot_change", args=[slot.pk]
        )
        assert django_admin_client.post(change_url, {"day": "tuesday"}).status_code == 403
        slot.refresh_from_db()
        assert slot.day == "monday"

        delete_url = reverse(
            "admin:management_system_worktimeslot_delete", args=[slot.pk]
        )
        assert django_admin_client.post(delete_url, {"post": "yes"}).status_code == 403
        assert WorkTimeSlot.objects.filter(pk=slot.pk).exists()

    def test_edit_workdays_replaces_week(self, django_admin_client, professional, work_time_slot_maker):
        work_time_slot_maker(professional, "monday", time(9, 0), time(17, 0))
        url = reverse(
            "admin:management_system_worktimeslot_edit_workdays",
            args=[professional.pk],
        )
        response = django_admin_client.post(
            url,
            {
                "start_tuesday": "09:00",
                "end_tuesday": "12:00",
            },
        )
        assert response.status_code == 302
        assert list(
            WorkTimeSlot.objects.filter(professional=professional).values_list(
                "day", "start_time", "end_time"
            )
        ) == [("tuesday", time(9, 0), time(12, 0))]

    def test_edit_workdays_rejects_conflicts_and_shows_appointment(
        self, django_admin_client, professional, work_time_slot_maker,
        customer, service, appointment_maker,
    ):
        work_time_slot_maker(professional, "monday", time(9, 0), time(17, 0))
        on_date = next_weekday_date("monday")
        start_at = at_local(on_date, 10)
        appointment = appointment_maker(
            professional, customer, service, start_at=start_at, price=1,
            duration=timedelta(hours=1), end_at=start_at + timedelta(hours=1),
        )
        url = reverse(
            "admin:management_system_worktimeslot_edit_workdays",
            args=[professional.pk],
        )
        response = django_admin_client.post(
            url,
            {"start_tuesday": "09:00", "end_tuesday": "12:00"},
        )
        assert response.status_code == 200
        assert str(appointment.pk).encode() in response.content
        assert WorkTimeSlot.objects.filter(professional=professional, day="monday").exists()

    def test_edit_workdays_rejects_overlapping_intervals_via_serializer(
        self, django_admin_client, professional
    ):
        url = reverse(
            "admin:management_system_worktimeslot_edit_workdays",
            args=[professional.pk],
        )
        raw_data = (
            "start_monday=09:00&start_monday=10:30"
            "&end_monday=11:00&end_monday=12:00"
        )
        response = django_admin_client.post(
            url, raw_data, content_type="application/x-www-form-urlencoded"
        )
        assert response.status_code == 200
        assert WorkTimeSlot.objects.filter(professional=professional).count() == 0


@pytest.mark.django_db
class TestProfessionalBlockedTimeAdmin:

    def _make_block(self, professional, blocked_time_maker):
        on_date = next_weekday_date("monday")
        return blocked_time_maker(professional, on_date, time(10, 0), time(11, 0))

    def test_admin_cannot_use_standard_write_paths(self, django_admin_client, professional, blocked_time_maker):
        block = self._make_block(professional, blocked_time_maker)
        add_url = reverse("admin:management_system_professionalblockedtime_add")
        assert django_admin_client.post(add_url, {}).status_code == 403
        change_url = reverse(
            "admin:management_system_professionalblockedtime_change", args=[block.pk]
        )
        assert django_admin_client.post(change_url, {"date": "2030-01-01"}).status_code == 403
        delete_url = reverse(
            "admin:management_system_professionalblockedtime_delete", args=[block.pk]
        )
        assert django_admin_client.post(delete_url, {"post": "yes"}).status_code == 403
        assert ProfessionalBlockedTime.objects.filter(pk=block.pk).exists()

    def test_admin_custom_create_update_delete(self, django_admin_client, professional, work_time_slot_maker):
        on_date = next_weekday_date("monday")
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        create_url = reverse("admin:management_system_professionalblockedtime_create")
        response = django_admin_client.post(
            create_url,
            {
                "professional": professional.pk,
                "date": on_date.isoformat(),
                "start_time": "10:00",
                "end_time": "11:00",
            },
        )
        assert response.status_code == 302
        block = ProfessionalBlockedTime.objects.get()

        update_url = reverse(
            "admin:management_system_professionalblockedtime_update", args=[block.pk]
        )
        response = django_admin_client.post(
            update_url,
            {"start_time": "10:30", "end_time": "11:30"},
        )
        assert response.status_code == 302
        block.refresh_from_db()
        assert block.start_time == time(10, 30)

        delete_url = reverse(
            "admin:management_system_professionalblockedtime_delete_block",
            args=[block.pk],
        )
        response = django_admin_client.post(delete_url)
        assert response.status_code == 302
        assert not ProfessionalBlockedTime.objects.filter(pk=block.pk).exists()


@pytest.mark.django_db
class TestAppointmentServiceRules:

    def test_create_rejects_past_date(self, customer, professional, service, professionalservice):
        command = CreateAppointmentCommand(
            customer=customer,
            professional=professional,
            service=service,
            start_at=timezone.now() - timedelta(hours=1),
            created_by=customer,
        )
        with pytest.raises(AppointmentPastDate):
            AppointmentService.create_appointment(command)

    def test_edit_rejects_past_date_for_customer(self, customer, professional, service, appointment, work_time_slot_maker):
        appointment.professional = professional
        appointment.customer = customer
        appointment.service = service
        appointment.save()
        work_time_slot_maker(
            professional, "monday", time(0, 0), time(23, 59)
        )
        with pytest.raises(AppointmentPastDate):
            AppointmentService.edit_appointment(
                appointment, timezone.now() - timedelta(hours=1), customer
            )

    def test_staff_can_reschedule(self, admin, appointment, work_time_slot_maker):
        on_date = next_weekday_date("monday")
        appointment.start_at = at_local(on_date, 10)
        appointment.end_at = appointment.start_at + appointment.duration
        appointment.save()
        work_time_slot_maker(
            appointment.professional, "monday", time(8, 0), time(17, 0)
        )
        new_start = at_local(on_date, 11)
        AppointmentService.edit_appointment(appointment, new_start, admin)
        appointment.refresh_from_db()
        assert appointment.start_at == new_start


@pytest.mark.django_db
class TestAppointmentDatabaseConstraint:

    @pytest.mark.skipif(
        connection.vendor != "postgresql",
        reason="ExclusionConstraint only exists on PostgreSQL",
    )
    def test_confirmed_overlap_rejected_and_consecutive_cancelled_allowed(
        self, professional, customer, service, appointment_maker
    ):
        on_date = next_weekday_date("monday")
        start = at_local(on_date, 10)
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                appointment_maker(
                    professional, customer, service, start_at=start, price=1,
                    duration=timedelta(hours=1), end_at=start + timedelta(hours=1),
                )
                appointment_maker(
                    professional, customer, service,
                    start_at=start + timedelta(minutes=30), price=1,
                    duration=timedelta(hours=1),
                    end_at=start + timedelta(minutes=90),
                )
        assert Appointment.objects.count() == 0

        appointment_maker(
            professional, customer, service, start_at=start, price=1,
            duration=timedelta(hours=1), end_at=start + timedelta(hours=1),
        )
        appointment_maker(
            professional, customer, service,
            start_at=start + timedelta(hours=1), price=1,
            duration=timedelta(hours=1),
            end_at=start + timedelta(hours=2),
        )
        Appointment.objects.create(
            professional=professional,
            customer=customer,
            service=service,
            start_at=start,
            price=1,
            duration=timedelta(hours=1),
            end_at=start + timedelta(hours=1),
            status=Appointment.Status.CANCELLED,
        )
        assert Appointment.objects.count() == 3

@pytest.mark.django_db
class TestAdminPagesRender:

    def test_admin_pages_render_read_only_and_forms(
        self, django_admin_client, prepared_booking, work_time_slot_maker,
        appointment_maker, blocked_time_maker,
    ):
        data = prepared_booking
        appointment = appointment_maker(
            data["professional"], data["customer"], data["service"],
            start_at=data["start_at"], price=10,
            duration=timedelta(hours=1),
            end_at=data["start_at"] + timedelta(hours=1),
        )
        block = blocked_time_maker(
            data["professional"], data["on_date"], time(12, 0), time(13, 0)
        )
        urls = [
            reverse("admin:management_system_appointment_changelist"),
            reverse("admin:management_system_appointment_change", args=[appointment.pk]),
            reverse("admin:management_system_appointment_create"),
            reverse("admin:management_system_appointment_reschedule", args=[appointment.pk]),
            reverse("admin:management_system_worktimeslot_changelist"),
            reverse("admin:management_system_worktimeslot_edit_workdays", args=[data["professional"].pk]),
            reverse("admin:management_system_professionalblockedtime_changelist"),
            reverse("admin:management_system_professionalblockedtime_create"),
            reverse("admin:management_system_professionalblockedtime_update", args=[block.pk]),
            reverse("admin:management_system_professionalblockedtime_delete_block", args=[block.pk]),
        ]
        for url in urls:
            response = django_admin_client.get(url)
            assert response.status_code == 200, url
