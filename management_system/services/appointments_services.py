import management_system
from management_system.models import Appointment
from management_system.models import Service, User, ProfessionalService
from management_system.services.blocked_times_services import BlockedTimeService
from management_system.services.work_days_services import WorkTimeSlotService
from management_system.services.email_services import send_appointment_confirmation
from management_system.domain.exceptions import (
    AppointmentAlreadyStarted,
    AppointmentConflict,
    AppointmentLimitReached,
    AppointmentPastDate,
    EntityNotFound,
    InvalidRole,
    ProfessionalDoesNotOfferService,
    )
from management_system.domain.commands import CreateAppointmentCommand
from datetime import timedelta, datetime
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone


LATE_CANCELLED_TIME = timedelta(hours = 2)

class AppointmentService:
    
    @staticmethod
    def create_appointment(cmd: CreateAppointmentCommand):
        AppointmentService._validate_appointment_not_in_past(cmd.start_at)
        AppointmentService._ensure_professional_offers_service(service = cmd.service,professional = cmd.professional)  
        professional_service = ProfessionalService.objects.get(
            professional=cmd.professional, service=cmd.service
        )
        end_at = cmd.start_at + professional_service.duration

        with transaction.atomic():
            
            User.objects.select_for_update().get(id=cmd.professional.id)

            if cmd.created_by.role == User.Role.CUSTOMER and not cmd.created_by.is_staff:
                limit = settings.MAX_PENDING_APPOINTMENTS_PER_PROFESSIONAL
                pending_count = Appointment.objects.filter(
                    customer=cmd.customer,
                    professional=cmd.professional,
                    status=Appointment.Status.CONFIRMED,
                    start_at__gt=timezone.now(),
                ).count()
                if pending_count >= limit:
                    raise AppointmentLimitReached(limit)
            
            if Appointment.objects.filter(
                professional=cmd.professional,
                status=Appointment.Status.CONFIRMED,
                start_at__lt=end_at,
                end_at__gt=cmd.start_at,
            ).exists():
                raise AppointmentConflict()

            WorkTimeSlotService.validate_appointment_schedule(
                cmd.professional,
                cmd.start_at,
                end_at,
            )

            BlockedTimeService.ensure_appointment_not_blocked(
                cmd.professional,
                cmd.start_at,
                end_at,
            )

            try:
                with transaction.atomic():
                    appointment = Appointment.objects.create(
                        customer=cmd.customer,
                        professional=cmd.professional,
                        service=cmd.service,
                        start_at=cmd.start_at,
                        end_at=end_at,
                        duration=professional_service.duration,
                        price=professional_service.price,
                        status=Appointment.Status.CONFIRMED,
                    )
            except IntegrityError:
                raise AppointmentConflict()
            transaction.on_commit(
                lambda: send_appointment_confirmation(appointment)
            )
            return appointment
    
    
    @staticmethod 
    @transaction.atomic
    def edit_appointment(appointment: Appointment, new_start_at: datetime, user: User):
        AppointmentService._validate_customer_professional_role(user)
        if new_start_at is not None:
            AppointmentService._validate_appointment_not_in_past(new_start_at)
        User.objects.select_for_update().get(id=appointment.professional.id)
        appointment.refresh_from_db()
        if appointment.status != Appointment.Status.CONFIRMED:
            raise EntityNotFound('not cancelled appointment', appointment.id)
        AppointmentService._ensure_customer_cannot_modify_started_appointment(appointment, user)
        if new_start_at:
            appointment.start_at = new_start_at
            appointment.end_at = new_start_at + appointment.duration
        WorkTimeSlotService.validate_appointment_schedule(
            appointment.professional,
            appointment.start_at,
            appointment.end_at,
        )
        BlockedTimeService.ensure_appointment_not_blocked(
            appointment.professional,
            appointment.start_at,
            appointment.end_at,
        )
        AppointmentService._validate_recerved_date(appointment)
        try:
            with transaction.atomic():
                appointment.save()
        except IntegrityError:
            raise AppointmentConflict()


    
    @staticmethod
    @transaction.atomic
    def complete_appointment(appointment: Appointment):
        User.objects.select_for_update().get(id=appointment.professional_id)
        appointment.refresh_from_db()
        if appointment.status != Appointment.Status.CONFIRMED:
            raise EntityNotFound('not cancelled appointment', appointment.id)
        appointment.transaction_to(Appointment.Status.COMPLETED)

    @staticmethod
    @transaction.atomic
    def cancel_appointment(appointment: Appointment, user: User, now = None):     
        User.objects.select_for_update().get(id=appointment.professional_id)
        appointment.refresh_from_db()
        if appointment.status != Appointment.Status.CONFIRMED:
            raise EntityNotFound('not cancelled appointment', appointment.id)
        AppointmentService._ensure_customer_cannot_modify_started_appointment(appointment, user)
        now = now or timezone.now()
        late_cancelled = appointment.start_at - now < LATE_CANCELLED_TIME
        if late_cancelled: 
            appointment.transaction_to(appointment.Status.LATE_CANCELLED)
        else:
            appointment.transaction_to(appointment.Status.CANCELLED)
        appointment.cancelled_at = now
        appointment.save(update_fields=["status", "cancelled_at"])

    @staticmethod
    def get_not_cancelled_appointment(appointment_id: int):
        appointment = Appointment.objects.filter(id = appointment_id, status = 'confirmed').first()
        if not appointment:
            raise EntityNotFound('not cancelled appointment', appointment_id)
        return appointment
    
    def _ensure_customer_cannot_modify_started_appointment(appointment: Appointment, user: User):
        if (
            user is not None
            and user.role == User.Role.CUSTOMER
            and not getattr(user, 'is_staff', False)
            and appointment.start_at <= timezone.now()
        ):
            raise AppointmentAlreadyStarted()

    def _validate_customer_professional_role(user: User):
        if not user or (not getattr(user, 'is_staff', False) and user.role not in ['professional', 'customer']):
            raise InvalidRole('edit appointment')

    def _validate_appointment_not_in_past(start_at: datetime):
        if start_at < timezone.now():
            raise AppointmentPastDate()
         
    def _ensure_professional_offers_service(service:Service, professional: User):
        if not professional.professional_services.filter(service = service).exists():
            raise ProfessionalDoesNotOfferService
        
    def _validate_recerved_date(appointment: Appointment):
        if Appointment.objects.filter(
            professional=appointment.professional,
            status=Appointment.Status.CONFIRMED,
            start_at__lt=appointment.end_at,
            end_at__gt=appointment.start_at,
            ).exclude(id = appointment.id).exists():
                raise AppointmentConflict()
                
        