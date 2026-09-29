import os
import django
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User, Group
from expenses.models import UserProfile

class Command(BaseCommand):
    help = 'Sets up initial roles and users'

    def add_arguments(self, parser):
        parser.add_argument('--admin-pass', type=str, default=None, help='Password for admin user')
        parser.add_argument('--finanzas-pass', type=str, default=None, help='Password for finanzas user')
        parser.add_argument('--miguel-pass', type=str, default=None, help='Password for miguel user')
        parser.add_argument('--ginevra-pass', type=str, default=None, help='Password for ginevra user')

    def handle(self, *args, **options):
        # Roles: Administrador, Administrador Finanzas, Director de Proyecto
        admin_group, _ = Group.objects.get_or_create(name='Administrador')
        finanzas_group, _ = Group.objects.get_or_create(name='Administrador Finanzas')
        director_group, _ = Group.objects.get_or_create(name='Director de Proyecto')

        # Create test users
        users_to_create = [
            ('admin', options['admin_pass'], admin_group, True),
            ('finanzas', options['finanzas_pass'], finanzas_group, False),
            ('miguel_contreras', options['miguel_pass'], director_group, False),
            ('ginevra_ortega', options['ginevra_pass'], admin_group, True),
        ]

        for username, password, group, is_staff in users_to_create:
            user, created = User.objects.get_or_create(username=username)
            if not created:
                self.stdout.write(f"Usuario existente conservado: {username}")
                continue
            user.is_staff = is_staff
            user.is_superuser = is_staff
            if password:
                user.set_password(password)
            else:
                user.set_unusable_password()
            user.save()
            
            user.groups.clear()
            user.groups.add(group)
            
            if created:
                self.stdout.write(self.style.SUCCESS(f"Created user: {username} with role {group.name}"))
            else:
                self.stdout.write(self.style.SUCCESS(f"Updated user: {username} with role {group.name}"))
            
            UserProfile.objects.get_or_create(user=user, defaults={
                'description': f'Perfil corporativo de {username} ({group.name})',
                'job_title': group.name
            })

        self.stdout.write(self.style.SUCCESS("Roles y usuarios EFINTEL creados exitosamente."))
