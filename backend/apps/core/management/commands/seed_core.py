"""
Management command to seed core data (feature flags and rules).
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.core.models import FeatureFlag, Rule
from apps.core.seed_data import get_feature_flags, get_rules


class Command(BaseCommand):
    """Seed feature flags and rules into the database."""
    
    help = 'Seed feature flags and rules into the database'
    
    def add_arguments(self, parser):
        parser.add_argument(
            '--feature-flags',
            action='store_true',
            help='Seed only feature flags',
        )
        parser.add_argument(
            '--rules',
            action='store_true',
            help='Seed only rules',
        )
        parser.add_argument(
            '--all',
            action='store_true',
            help='Seed all data',
        )
    
    @transaction.atomic
    def handle(self, *args, **options):
        seed_feature_flags = options.get('feature_flags') or options.get('all')
        seed_rules = options.get('rules') or options.get('all')
        
        if seed_feature_flags:
            self.seed_feature_flags()
        
        if seed_rules:
            self.seed_rules()
        
        if not (seed_feature_flags or seed_rules):
            self.seed_feature_flags()
            self.seed_rules()
    
    def seed_feature_flags(self):
        """Seed feature flags."""
        self.stdout.write('Seeding feature flags...')
        
        feature_flags = get_feature_flags()
        created_count = 0
        updated_count = 0
        
        for flag_data in feature_flags:
            # get_or_create: an existing row (an admin may have switched it) is never touched.
            flag, created = FeatureFlag.objects.get_or_create(
                key=flag_data['key'],
                defaults={k: v for k, v in flag_data.items() if k != 'key'},
            )
            if created:
                created_count += 1
                self.stdout.write(f'  Created: {flag.label}')
            else:
                updated_count += 1
                self.stdout.write(f'  Exists, left as is: {flag.label}')
        
        self.stdout.write(
            self.style.SUCCESS(
                f'Feature flags: {created_count} created, {updated_count} updated'
            )
        )
    
    def seed_rules(self):
        """Seed rules."""
        self.stdout.write('Seeding rules...')
        
        rules = get_rules()
        created_count = 0
        updated_count = 0
        
        for rule_data in rules:
            # Rule.name is not unique, so look it up first rather than risk a MultipleObjectsReturned.
            if Rule.objects.filter(name=rule_data['name']).exists():
                updated_count += 1
                self.stdout.write(f"  Exists, left as is: {rule_data['name']}")
            else:
                Rule.objects.create(**rule_data)
                created_count += 1
                self.stdout.write(f"  Created: {rule_data['name']}")
        
        self.stdout.write(
            self.style.SUCCESS(
                f'Rules: {created_count} created, {updated_count} updated'
            )
        )