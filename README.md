# Agenda Pro

**API REST para la gestión de agendas profesionales y reservas de citas.**

Agenda Pro es un proyecto personal en desarrollo que busca automatizar la programación de citas entre profesionales y sus clientes.

Permite que los profesionales configuren sus horarios de trabajo y los servicios que ofrecen, mientras que los clientes pueden consultar la disponibilidad y reservar citas sin necesidad de coordinar manualmente cada reserva.

## Características principales

### Gestión de profesionales
- Configuración de horarios de trabajo semanales, con disponibilidad independiente para cada día.
- Administración de los servicios ofrecidos.
- Consulta de citas propias y de los clientes asociados a ellas.

### Gestión de citas
- Consulta de disponibilidad de los profesionales.
- Creación y cancelación de citas.
- Validación de horarios laborales.
- Prevención de citas solapadas.
- Cancelaciones tardías identificadas cuando se producen con menos de 48 horas de antelación.

### Seguridad y control de acceso
- Autenticación mediante JSON Web Token (JWT).
- Sistema de permisos personalizados con Django REST Framework.
- Control de acceso basado en roles y propiedad de los recursos
