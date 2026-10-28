from management_system.models import Appointment
from management_system.models import Service, User, ProfessionalService, BookingLock
from management_system.domain.exceptions import (
    ProfessionalDoesNotOfferService,
    EntityNotFound,
    AppointmentConflict,
    InvalidRole
    )
from management_system.domain.commands import CreateAppointmentCommand
from datetime import timedelta, datetime
from django.db import transaction
from django.utils import timezone
from django.db import transaction


LATE_CANCELLED_TIME = timedelta(days = 2)

class AppointmentService:
    
    @staticmethod
    def create_appointment(cmd: CreateAppointmentCommand):
        AppointmentService._ensure_professional_offers_service(service = cmd.service,professional = cmd.professional)  
        professional_service = ProfessionalService.objects.get(
            professional=cmd.professional, service=cmd.service
        )
        end_at = cmd.start_at + professional_service.duration

        with transaction.atomic():
            """forzar el lock de escritura 
            Un UPDATE real (aunque sea trivial) obliga a SQLite a
            tomar el write lock. Sin esto, el SELECT posterior
            podría leer un estado que otro hilo va a modificar
            antes de nuestro INSERT."""
            BookingLock.objects.filter(professional = cmd.professional).update(
                last_booking_lock_at=timezone.now()
            )

            if Appointment.objects.filter(
                professional=cmd.professional,
                status=Appointment.Status.CONFIRMED,
                start_at__lt=end_at,
                end_at__gt=cmd.start_at,
            ).exists():
                raise AppointmentConflict()

            return Appointment.objects.create(
                customer=cmd.customer,
                professional=cmd.professional,
                service=cmd.service,
                start_at=cmd.start_at,
                end_at=end_at,
                duration=professional_service.duration,
                price=professional_service.price,
                status=Appointment.Status.CONFIRMED,
            )
    
    
    @staticmethod 
    @transaction.atomic
    def edit_appointment(appointment: Appointment, new_start_at: datetime, user: User):
        AppointmentService._validate_customer_professional_role(user)
        if new_start_at:
            appointment.start_at = new_start_at
        AppointmentService._validate_recerved_date(appointment)
        appointment.save()


    
    @staticmethod
    @transaction.atomic
    def cancel_appointment(appointment: Appointment, now = None):     
        now = now or timezone.now()
        late_cancelled = appointment.start_at - now < LATE_CANCELLED_TIME
        if late_cancelled: 
            appointment.status = appointment.Status.LATE_CANCELLED
        else:
            appointment.status = appointment.Status.CANCELLED
        appointment.cancelled_at = now
        appointment.save(update_fields=["status", "cancelled_at"])

    @staticmethod
    def get_not_cancelled_appointment(appointment_id: int):
        appointment = Appointment.objects.filter(id = appointment_id, status = 'confirmed').first()
        if not appointment:
            raise EntityNotFound('not cancelled appointment', appointment_id)
        return appointment
    
    def _validate_customer_professional_role(user: User):
        if not user or user.role not in ['professional', 'customer']:
            raise InvalidRole('create appointment')
         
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