import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta

import pytest
from django.db import connection
from django.utils import timezone

from management_system.domain.exceptions import EntityNotFound
from management_system.models import Appointment, WorkTimeSlot
from management_system.services.appointments_services import AppointmentService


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
class TestCancelAndEditConcurrency:

    @pytest.fixture(autouse=True)
    def require_postgres(self):
        if connection.vendor != "postgresql":
            pytest.skip("Concurrency guarantees require PostgreSQL")

    def _make_appointment(self, professional, customer, service, start_at):
        return Appointment.objects.create(
            professional=professional,
            customer=customer,
            service=service,
            start_at=start_at,
            end_at=start_at + timedelta(hours=1),
            duration=timedelta(hours=1),
            price=1,
            status=Appointment.Status.CONFIRMED,
        )

    def _monday_slot(self, professional):
        WorkTimeSlot.objects.create(
            professional=professional,
            day="monday",
            start_time=time(8, 0),
            end_time=time(17, 0),
        )

    def test_edit_after_cancel_does_not_reactivate_cancelled_appointment(
        self, professional, customer, service,
    ):
        self._monday_slot(professional)
        on_date = next_weekday_date("monday")
        tz = timezone.get_current_timezone()
        original_start = timezone.make_aware(
            datetime.combine(on_date, time(9, 0)), tz
        )
        original_end = original_start + timedelta(hours=1)
        new_start = timezone.make_aware(
            datetime.combine(on_date, time(11, 0)), tz
        )
        seed = self._make_appointment(
            professional, customer, service, original_start
        )
        edit_loaded = threading.Event()
        edit_go = threading.Event()

        def edit_worker():
            try:
                stale_appointment = Appointment.objects.get(pk=seed.pk)
                edit_loaded.set()
                edit_go.wait(timeout=30)
                AppointmentService.edit_appointment(
                    stale_appointment, new_start, customer
                )
                return "ok"
            except EntityNotFound:
                return "entity_not_found"
            finally:
                connection.close()

        def cancel_worker():
            try:
                appointment = Appointment.objects.get(pk=seed.pk)
                AppointmentService.cancel_appointment(appointment, customer)
                return "ok"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            edit_future = pool.submit(edit_worker)
            try:
                assert edit_loaded.wait(timeout=30)
                cancel_future = pool.submit(cancel_worker)
                assert cancel_future.result(timeout=30) == "ok"
            finally:
                edit_go.set()
            edit_result = edit_future.result(timeout=30)

        seed.refresh_from_db()
        assert edit_result == "entity_not_found"
        assert seed.status == Appointment.Status.CANCELLED
        assert seed.start_at == original_start
        assert seed.end_at == original_end

    def test_cancel_after_edit_uses_current_appointment_data(
        self, professional, customer, service,
    ):
        self._monday_slot(professional)
        on_date = next_weekday_date("monday")
        tz = timezone.get_current_timezone()
        original_start = timezone.now() + timedelta(hours=1)
        original_end = original_start + timedelta(hours=1)
        new_start = timezone.make_aware(
            datetime.combine(on_date, time(11, 0)), tz
        )
        new_end = new_start + timedelta(hours=1)
        seed = self._make_appointment(
            professional, customer, service, original_start
        )
        cancel_loaded = threading.Event()
        cancel_go = threading.Event()

        def cancel_worker():
            try:
                stale_appointment = Appointment.objects.get(pk=seed.pk)
                cancel_loaded.set()
                cancel_go.wait(timeout=30)
                AppointmentService.cancel_appointment(stale_appointment, customer)
                return "ok"
            finally:
                connection.close()

        def edit_worker():
            try:
                appointment = Appointment.objects.get(pk=seed.pk)
                AppointmentService.edit_appointment(
                    appointment, new_start, customer
                )
                return "ok"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            cancel_future = pool.submit(cancel_worker)
            try:
                assert cancel_loaded.wait(timeout=30)
                edit_future = pool.submit(edit_worker)
                assert edit_future.result(timeout=30) == "ok"
            finally:
                cancel_go.set()
            assert cancel_future.result(timeout=30) == "ok"

        seed.refresh_from_db()
        assert seed.start_at == new_start
        assert seed.end_at == new_end
        assert seed.status == Appointment.Status.CANCELLED

    def test_cancel_rejects_appointment_cancelled_by_another_connection(
        self, professional, customer, service,
    ):
        start_at = timezone.now() + timedelta(days=7)
        seed = self._make_appointment(
            professional, customer, service, start_at
        )
        stale_appointment = Appointment.objects.get(pk=seed.pk)
        AppointmentService.cancel_appointment(seed, customer)

        with pytest.raises(EntityNotFound):
            AppointmentService.cancel_appointment(stale_appointment, customer)

        seed.refresh_from_db()
        assert seed.status == Appointment.Status.CANCELLED

    def test_complete_and_cancel_only_one_succeeds(
        self, professional, customer, service,
    ):
        start_at = timezone.now() + timedelta(days=7)
        seed = self._make_appointment(
            professional, customer, service, start_at
        )
        complete_loaded = threading.Event()
        complete_go = threading.Event()

        def complete_worker():
            try:
                stale_appointment = Appointment.objects.get(pk=seed.pk)
                complete_loaded.set()
                complete_go.wait(timeout=30)
                AppointmentService.complete_appointment(stale_appointment)
                return "ok"
            except EntityNotFound:
                return "entity_not_found"
            finally:
                connection.close()

        def cancel_worker():
            try:
                appointment = Appointment.objects.get(pk=seed.pk)
                complete_go.wait(timeout=30)
                AppointmentService.cancel_appointment(appointment, customer)
                return "ok"
            except EntityNotFound:
                return "entity_not_found"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            complete_future = pool.submit(complete_worker)
            try:
                assert complete_loaded.wait(timeout=30)
                cancel_future = pool.submit(cancel_worker)
            finally:
                complete_go.set()
            complete_result = complete_future.result(timeout=30)
            cancel_result = cancel_future.result(timeout=30)

        results = [complete_result, cancel_result]
        assert results.count("ok") == 1
        assert results.count("entity_not_found") == 1

        seed.refresh_from_db()
        if complete_result == "ok":
            assert seed.status == Appointment.Status.COMPLETED
        else:
            assert seed.status == Appointment.Status.CANCELLED
