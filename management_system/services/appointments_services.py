import management_system
from management_system.models import Appointment
from management_system.models import Service, User, ProfessionalService, WorkDay
from management_system.domain.exceptions import (
    ProfessionalDoesNotOfferService,
    EntityNotFound,
    AppointmentConflict,
    InvalidRole
    )
from management_system.domain.commands import CreateAppointmentCommand
from management_system.domain.exceptions import WorkDayConflict
from datetime import timedelta, datetime
from django.db import transaction
from django.utils import timezone
from django.db import transaction


LATE_CANCELLED_TIME = timedelta(hours = 2)

class AppointmentService:
    
    @staticmethod
    def create_appointment(cmd: CreateAppointmentCommand):
        AppointmentService._ensure_professional_offers_service(service = cmd.service,professional = cmd.professional)  
        professional_service = ProfessionalService.objects.get(
            professional=cmd.professional, service=cmd.service
        )
        end_at = cmd.start_at + professional_service.duration

        with transaction.atomic():
            
            User.objects.select_for_update().get(id=cmd.professional.id)
            
            if Appointment.objects.filter(
                professional=cmd.professional,
                status=Appointment.Status.CONFIRMED,
                start_at__lt=end_at,
                end_at__gt=cmd.start_at,
            ).exists():
                raise AppointmentConflict()

            # Validacion de que la fecha este dentro de los dias de trabajo del profesional
            # Error TODO
            if cmd.start_at.weekday() not in WorkDay.objects.filter(professional=cmd.professional).values_list('day', flat=True):
                raise WorkDayConflict('The professional does not work on this day')
            
            # Validacion del horario del profesional con respecto a la cita
            day_of_work = WorkDay.objects.filter(professional = cmd.professional, day = cmd.start_at.strftime('%A').lower()).first()
            if cmd.start_at < day_of_work.start_time or end_at > day_of_work.end_time:
                raise WorkDayConflict('The appointment time is outside of the professional\'s working hours')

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
            appointment.end_at = new_start_at + appointment.duration
        AppointmentService._validate_recerved_date(appointment)
        appointment.save()


    
    @staticmethod
    @transaction.atomic
    def cancel_appointment(appointment: Appointment, now = None):     
        now = now or timezone.now()
        late_cancelled = appointment.start_at - now < LATE_CANCELLED_TIME
        print(late_cancelled)
        print(appointment.start_at)
        print(now)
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
    
    def _validate_customer_professional_role(user: User):
        if not user or user.role not in ['professional', 'customer']:
            raise InvalidRole('create appointment')
         
    def _ensure_professional_offers_service(service:Service, professional: User):
        if not professional.professional_services.filter(service = service).exists():
            raise ProfessionalDoesNotOfferService
        
    def _validate_recerved_date(appointment: Appointment):
        with transaction.atomic():
            User.objects.select_for_update().get(id=appointment.professional.id)
            if Appointment.objects.filter(
                professional=appointment.professional,
                status=Appointment.Status.CONFIRMED,
                start_at__lt=appointment.end_at,
                end_at__gt=appointment.start_at,
                ).exclude(id = appointment.id).exists():
                    raise AppointmentConflict()
                
        