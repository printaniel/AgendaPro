from management_system.domain.commands import CreateAppointmentCommand
from management_system.domain.exceptions import InvalidRole
from management_system.models import User


def build_create_appointment_command(actor: User, validated_data: dict) -> CreateAppointmentCommand:
    
    if actor.role == 'customer':
        customer, professional = actor, validated_data['professional']
    elif actor.role == 'professional':
        customer, professional = validated_data['customer'], actor
    else:
        raise InvalidRole()
    
    return CreateAppointmentCommand(
        customer = customer,
        professional = professional, 
        service = validated_data['service'],
        start_at = validated_data['start_at'],
        created_by = actor,
    )