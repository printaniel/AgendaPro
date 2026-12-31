import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta

import pytest
from django.db import IntegrityError, connection
from django.utils import timezone

from management_system.domain.commands import CreateAppointmentCommand
from management_system.domain.exceptions import WorkDayConflict
from management_system.models import Appointment, WorkTimeSlot
from management_system.services.appointments_services import AppointmentService
from management_system.services.work_days_services import WorkTimeSlotService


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


def work_day(day, start_time, end_time):
    return {"day": day, "start_time": start_time, "end_time": end_time}


@pytest.mark.django_db
class TestWorkDayReplacement:

    def test_failed_interval_creation_keeps_previous_work_days(
        self, professional, work_time_slot_maker,
    ):
        work_time_slot_maker(professional, "monday", time(9, 0), time(12, 0))
        previous = list(
            WorkTimeSlot.objects.filter(professional=professional)
            .order_by("id")
            .values_list("day", "start_time", "end_time")
        )

        with pytest.raises(IntegrityError):
            WorkTimeSlotService.replace_work_days(
                professional,
                [
                    work_day("tuesday", time(9, 0), time(12, 0)),
                    work_day("wednesday", time(12, 0), time(11, 0)),
                ],
            )

        current = list(
            WorkTimeSlot.objects.filter(professional=professional)
            .order_by("id")
            .values_list("day", "start_time", "end_time")
        )
        assert current == previous


@pytest.mark.concurrency
@pytest.mark.django_db(transaction=True)
class TestWorkDayConcurrency:

    @pytest.fixture(autouse=True)
    def require_postgres(self):
        if connection.vendor != "postgresql":
            pytest.skip("Concurrency guarantees require PostgreSQL")

    def test_simultaneous_appointment_and_work_day_change_are_consistent(
        self, professional, customer, service, professionalservice_maker,
        work_time_slot_maker,
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        on_date = next_weekday_date("monday")
        start_at = timezone.make_aware(
            datetime.combine(on_date, time(10, 0)),
            timezone.get_current_timezone(),
        )
        end_at = start_at + timedelta(hours=1)
        new_work_days = [work_day("tuesday", time(9, 0), time(17, 0))]
        barrier = threading.Barrier(2, timeout=30)

        def create_appointment():
            try:
                barrier.wait()
                command = CreateAppointmentCommand(
                    customer=customer,
                    professional=professional,
                    service=service,
                    start_at=start_at,
                    created_by=customer,
                )
                AppointmentService.create_appointment(command)
                return "appointment_ok"
            except WorkDayConflict:
                return "appointment_lost_schedule"
            finally:
                connection.close()

        def change_work_days():
            try:
                barrier.wait()
                WorkTimeSlotService.replace_work_days(
                    professional, new_work_days
                )
                return "schedule_ok"
            except WorkDayConflict:
                return "schedule_lost_appointment"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            appointment_future = pool.submit(create_appointment)
            schedule_future = pool.submit(change_work_days)
            appointment_result = appointment_future.result(timeout=30)
            schedule_result = schedule_future.result(timeout=30)

        results = [appointment_result, schedule_result]
        assert sum(result.endswith("_ok") for result in results) == 1, results

        appointment_exists = Appointment.objects.filter(
            professional=professional,
            status=Appointment.Status.CONFIRMED,
            start_at=start_at,
            end_at=end_at,
        ).exists()
        monday_exists = WorkTimeSlot.objects.filter(
            professional=professional, day="monday"
        ).exists()
        tuesday_exists = WorkTimeSlot.objects.filter(
            professional=professional, day="tuesday"
        ).exists()

        assert (appointment_result == "appointment_ok") == appointment_exists
        assert (schedule_result == "schedule_ok") == tuesday_exists
        assert not (appointment_exists and tuesday_exists)
        if appointment_exists:
            assert schedule_result == "schedule_lost_appointment"
            assert monday_exists
            assert not tuesday_exists
        else:
            assert appointment_result == "appointment_lost_schedule"
            assert not monday_exists
            assert tuesday_exists
