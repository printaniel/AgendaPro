import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta

import pytest
from django.db import connection
from django.utils import timezone

from management_system.domain.commands import CreateAppointmentCommand
from management_system.domain.exceptions import (
    AppointmentConflict,
    BlockedTimeConflict,
    BlockedTimeOverlap,
)
from management_system.models import Appointment, ProfessionalBlockedTime
from management_system.services.appointments_services import AppointmentService
from management_system.services.blocked_times_services import BlockedTimeService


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


@pytest.mark.concurrency
@pytest.mark.django_db(transaction=True)
class TestBlockedTimeConcurrency:

    @pytest.fixture(autouse=True)
    def require_postgres(self):
        if connection.vendor != "postgresql":
            pytest.skip("Concurrency guarantees require PostgreSQL")

    def test_two_simultaneous_blocks_same_professional_complete_safely(
        self, professional, work_time_slot_maker,
    ):
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        on_date = next_weekday_date("monday")
        barrier = threading.Barrier(2, timeout=30)

        def create(start_time, end_time):
            try:
                barrier.wait()
                BlockedTimeService.create_blocked_time(
                    professional, on_date, start_time, end_time
                )
                return "ok"
            except BlockedTimeOverlap:
                return "overlap"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(
                pool.map(
                    lambda times: create(*times),
                    [(time(9, 0), time(10, 0)), (time(11, 0), time(12, 0))],
                )
            )

        assert results.count("ok") == 2
        assert ProfessionalBlockedTime.objects.filter(
            professional=professional, date=on_date
        ).count() == 2

    def test_two_simultaneous_overlapping_blocks_only_one_persists(
        self, professional, work_time_slot_maker,
    ):
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        on_date = next_weekday_date("monday")
        barrier = threading.Barrier(2, timeout=30)

        def create(start_time, end_time):
            try:
                barrier.wait()
                BlockedTimeService.create_blocked_time(
                    professional, on_date, start_time, end_time
                )
                return "ok"
            except BlockedTimeOverlap:
                return "overlap"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(
                pool.map(
                    lambda times: create(*times),
                    [(time(10, 0), time(11, 0)), (time(10, 30), time(11, 30))],
                )
            )

        assert results.count("ok") == 1
        assert results.count("overlap") == 1
        assert ProfessionalBlockedTime.objects.filter(
            professional=professional, date=on_date
        ).count() == 1

    def test_simultaneous_block_and_confirmed_appointment_are_consistent(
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
        barrier = threading.Barrier(2, timeout=30)

        def create_block():
            try:
                barrier.wait()
                BlockedTimeService.create_blocked_time(
                    professional, on_date, time(10, 0), time(11, 0)
                )
                return "block_ok"
            except AppointmentConflict:
                return "block_lost_appointment"
            except BlockedTimeOverlap:
                return "block_lost_overlap"
            finally:
                connection.close()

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
            except BlockedTimeConflict:
                return "appointment_lost_block"
            except AppointmentConflict:
                return "appointment_lost_appointment"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            block_future = pool.submit(create_block)
            appointment_future = pool.submit(create_appointment)
            block_result = block_future.result()
            appointment_result = appointment_future.result()

        results = [block_result, appointment_result]
        assert sum(result.endswith("_ok") for result in results) == 1, results

        block_exists = ProfessionalBlockedTime.objects.filter(
            professional=professional,
            date=on_date,
            start_time__lt=time(11, 0),
            end_time__gt=time(10, 0),
        ).exists()
        appointment_exists = Appointment.objects.filter(
            professional=professional,
            status=Appointment.Status.CONFIRMED,
            start_at__lt=end_at,
            end_at__gt=start_at,
        ).exists()

        assert not (block_exists and appointment_exists)
        assert block_exists or appointment_exists
        assert (block_result == "block_ok") == block_exists
        assert (appointment_result == "appointment_ok") == appointment_exists

    def test_simultaneous_edit_appointment_and_create_block_are_consistent(
        self, professional, customer, service, professionalservice_maker,
        work_time_slot_maker,
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        on_date = next_weekday_date("monday")
        tz = timezone.get_current_timezone()
        seed_start = timezone.make_aware(
            datetime.combine(on_date, time(9, 0)), tz
        )
        new_start = timezone.make_aware(
            datetime.combine(on_date, time(11, 0)), tz
        )
        new_end = new_start + timedelta(hours=1)
        seed = Appointment.objects.create(
            professional=professional,
            customer=customer,
            service=service,
            start_at=seed_start,
            end_at=seed_start + timedelta(hours=1),
            duration=timedelta(hours=1),
            price=1,
            status=Appointment.Status.CONFIRMED,
        )
        barrier = threading.Barrier(2, timeout=30)

        def edit_appointment():
            try:
                appointment = Appointment.objects.get(pk=seed.pk)
                barrier.wait()
                AppointmentService.edit_appointment(
                    appointment, new_start, customer
                )
                return "edit_ok"
            except BlockedTimeConflict:
                return "edit_lost_block"
            except AppointmentConflict:
                return "edit_lost_appointment"
            finally:
                connection.close()

        def create_block():
            try:
                barrier.wait()
                BlockedTimeService.create_blocked_time(
                    professional, on_date, time(11, 0), time(12, 0)
                )
                return "block_ok"
            except AppointmentConflict:
                return "block_lost_appointment"
            except BlockedTimeOverlap:
                return "block_lost_overlap"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            edit_future = pool.submit(edit_appointment)
            block_future = pool.submit(create_block)
            edit_result = edit_future.result()
            block_result = block_future.result()

        results = [edit_result, block_result]
        assert sum(result.endswith("_ok") for result in results) == 1, results

        seed.refresh_from_db()
        appointment_at_new_time = (
            seed.start_at == new_start and seed.end_at == new_end
        )
        block_exists = ProfessionalBlockedTime.objects.filter(
            professional=professional,
            date=on_date,
            start_time__lt=time(12, 0),
            end_time__gt=time(11, 0),
        ).exists()

        assert not (appointment_at_new_time and block_exists)
        assert appointment_at_new_time or block_exists
        assert (edit_result == "edit_ok") == appointment_at_new_time
        assert (block_result == "block_ok") == block_exists
        if edit_result == "edit_ok":
            assert block_result == "block_lost_appointment"
        else:
            assert edit_result == "edit_lost_block"
            assert block_result == "block_ok"

    def test_simultaneous_edit_appointment_and_update_block_are_consistent(
        self, professional, customer, service, professionalservice_maker,
        work_time_slot_maker,
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        on_date = next_weekday_date("monday")
        tz = timezone.get_current_timezone()
        seed_start = timezone.make_aware(
            datetime.combine(on_date, time(9, 0)), tz
        )
        new_start = timezone.make_aware(
            datetime.combine(on_date, time(11, 0)), tz
        )
        new_end = new_start + timedelta(hours=1)
        seed = Appointment.objects.create(
            professional=professional,
            customer=customer,
            service=service,
            start_at=seed_start,
            end_at=seed_start + timedelta(hours=1),
            duration=timedelta(hours=1),
            price=1,
            status=Appointment.Status.CONFIRMED,
        )
        block = ProfessionalBlockedTime.objects.create(
            professional=professional,
            date=on_date,
            start_time=time(13, 0),
            end_time=time(14, 0),
        )
        barrier = threading.Barrier(2, timeout=30)

        def edit_appointment():
            try:
                appointment = Appointment.objects.get(pk=seed.pk)
                barrier.wait()
                AppointmentService.edit_appointment(
                    appointment, new_start, customer
                )
                return "edit_ok"
            except BlockedTimeConflict:
                return "edit_lost_block"
            except AppointmentConflict:
                return "edit_lost_appointment"
            finally:
                connection.close()

        def update_block():
            try:
                barrier.wait()
                BlockedTimeService.update_blocked_time(
                    blocked_time_id=block.pk,
                    actor=professional,
                    start_time=time(11, 0),
                    end_time=time(12, 0),
                )
                return "update_ok"
            except AppointmentConflict:
                return "update_lost_appointment"
            except BlockedTimeOverlap:
                return "update_lost_overlap"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            edit_future = pool.submit(edit_appointment)
            update_future = pool.submit(update_block)
            edit_result = edit_future.result()
            update_result = update_future.result()

        results = [edit_result, update_result]
        assert sum(result.endswith("_ok") for result in results) == 1, results

        seed.refresh_from_db()
        block.refresh_from_db()
        appointment_at_new_time = (
            seed.start_at == new_start and seed.end_at == new_end
        )
        block_moved_to_new_time = (
            block.start_time == time(11, 0)
            and block.end_time == time(12, 0)
        )
        block_stayed_at_original_time = (
            block.start_time == time(13, 0)
            and block.end_time == time(14, 0)
        )

        assert not (appointment_at_new_time and block_moved_to_new_time)
        assert appointment_at_new_time or block_moved_to_new_time
        assert (edit_result == "edit_ok") == appointment_at_new_time
        assert (update_result == "update_ok") == block_moved_to_new_time
        if edit_result == "edit_ok":
            assert update_result == "update_lost_appointment"
            assert block_stayed_at_original_time
        else:
            assert edit_result == "edit_lost_block"
            assert update_result == "update_ok"
