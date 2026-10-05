from django import forms
from .models import SpecialistCandidate, EvaluationRubric7D, SpecialistCategoryEnum, AvailabilityEnum
from expenses.chile_regions import REGION_CHOICES, COMMUNE_CHOICES
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
from urllib.parse import urlsplit, urlunsplit


CURRENT_AVAILABILITY_CHOICES = [
    (AvailabilityEnum.INMEDIATA_FULL_TIME, AvailabilityEnum.INMEDIATA_FULL_TIME.label),
    (AvailabilityEnum.INMEDIATA_PART_TIME, AvailabilityEnum.INMEDIATA_PART_TIME.label),
    (AvailabilityEnum.QUINCE_DIAS, AvailabilityEnum.QUINCE_DIAS.label),
    (AvailabilityEnum.TREINTA_DIAS, AvailabilityEnum.TREINTA_DIAS.label),
    (AvailabilityEnum.POR_PROYECTO, AvailabilityEnum.POR_PROYECTO.label),
]


def _parse_clp(value, label, maximum):
    if value in (None, ''):
        return None
    raw = str(value).strip().replace('\u00a0', '').replace(' ', '').replace('$', '')
    raw = re.sub(r'(?i)CLP', '', raw)
    if not re.fullmatch(r'[0-9][0-9.,]*', raw):
        raise forms.ValidationError(f'{label}: ingresa un importe válido.')
    if '.' in raw and ',' in raw:
        decimal_sep = '.' if raw.rfind('.') > raw.rfind(',') else ','
    elif '.' in raw or ',' in raw:
        separator = '.' if '.' in raw else ','
        pieces = raw.split(separator)
        decimal_sep = separator if len(pieces) == 2 and len(pieces[-1]) in (1, 2) else None
        if decimal_sep is None and not all(len(piece) == 3 for piece in pieces[1:]):
            raise forms.ValidationError(f'{label}: el formato del importe es ambiguo.')
    else:
        decimal_sep = None
    if decimal_sep:
        integer_part, decimal_part = raw.rsplit(decimal_sep, 1)
        normalized = f"{integer_part.replace('.', '').replace(',', '')}.{decimal_part}"
    else:
        normalized = raw.replace('.', '').replace(',', '')
    try:
        amount = Decimal(normalized).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise forms.ValidationError(f'{label}: ingresa un importe válido.') from exc
    if amount <= 0:
        raise forms.ValidationError(f'{label}: el importe debe ser mayor que cero.')
    if amount > maximum:
        raise forms.ValidationError(f'{label}: el importe supera el máximo permitido.')
    return amount

class SpecialistCandidateForm(forms.ModelForm):
    linkedin_url = forms.CharField(
        label='URL Perfil LinkedIn',
        required=False,
        widget=forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'linkedin.com/in/perfil'}),
    )
    hourly_rate_clp = forms.CharField(
        label='Tarifa por Hora Pactada (CLP)',
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'inputmode': 'decimal', 'placeholder': 'Ej: 35.000'}),
    )
    region = forms.ChoiceField(
        choices=[('', '--- Seleccione Región ---')] + REGION_CHOICES,
        label="Región",
        required=False,
        widget=forms.Select(attrs={'class': 'form-control', 'id': 'id_region'})
    )
    city = forms.CharField(
        label="Comuna / Ciudad",
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'id': 'id_city', 'placeholder': 'Ej: Santiago, Las Condes...'})
    )
    category_code = forms.ChoiceField(
        choices=[('', '--- Seleccione Partida Principal (1 a 9) ---')] + SpecialistCategoryEnum.choices,
        label="Partida / Categoría Principal (1 a 9)",
        required=True,
        widget=forms.Select(attrs={'class': 'form-control', 'id': 'id_category_code'})
    )
    subcategory_title = forms.CharField(
        label="Subcategoría Técnica",
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'id': 'id_subcategory_title', 'placeholder': 'Seleccione o escriba la subcategoría'})
    )
    specialty_title = forms.CharField(
        label="Especialidad Técnica Específica",
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-control', 'id': 'id_specialty_title', 'placeholder': 'Seleccione o escriba la especialidad técnica'})
    )
    monthly_salary_target_clp = forms.CharField(
        label="Pretensión de Renta Mensual (CLP)",
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'inputmode': 'decimal', 'placeholder': 'Ej: 1.200.000'})
    )
    availability = forms.ChoiceField(
        label='Disponibilidad',
        choices=CURRENT_AVAILABILITY_CHOICES,
        widget=forms.Select(attrs={'class': 'form-control', 'required': True}),
    )
    audited_evidence_json = forms.CharField(
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'id_audited_evidence_json'})
    )
    technical_skills_matrix_json = forms.CharField(
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'id_technical_skills_matrix_json'})
    )

    class Meta:
        model = SpecialistCandidate
        fields = [
            'rut', 'first_name', 'last_name', 'email', 'phone', 'region', 'city',
            'category_code', 'subcategory_title', 'specialty_title', 'seniority', 'trl_level',
            'portfolio_url', 'github_url', 'linkedin_url',
            'hourly_rate_clp', 'monthly_salary_target_clp', 'availability',
            'summary'
        ]
        widgets = {
            'rut': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: 15.678.910-2', 'pattern': r'^\d{1,2}\.\d{3}\.\d{3}-[\dkK]$', 'title': 'Formato válido: XX.XXX.XXX-X', 'required': True}),
            'first_name': forms.TextInput(attrs={'class': 'form-control', 'required': True}),
            'last_name': forms.TextInput(attrs={'class': 'form-control', 'required': True}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'required': True}),
            'phone': forms.TextInput(attrs={'class': 'form-control', 'pattern': r'^\+?[0-9]{8,15}$', 'title': 'Número de teléfono válido (ej: +56912345678)'}),
            'seniority': forms.Select(attrs={'class': 'form-control', 'required': True}),
            'trl_level': forms.Select(attrs={'class': 'form-control', 'required': True}),
            'portfolio_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://...'}),
            'github_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://github.com/...'}),
            'summary': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Perfil técnico, certificaciones y experiencia en proyectos I+D+i...'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            if self.instance.audited_evidence:
                self.fields['audited_evidence_json'].initial = json.dumps(self.instance.audited_evidence)
            if self.instance.technical_skills_matrix:
                self.fields['technical_skills_matrix_json'].initial = json.dumps(self.instance.technical_skills_matrix)

    def clean_linkedin_url(self):
        value = (self.cleaned_data.get('linkedin_url') or '').strip()
        if not value:
            return ''
        candidate = value if re.match(r'^https?://', value, re.I) else f'https://{value}'
        parsed = urlsplit(candidate)
        hostname = (parsed.hostname or '').lower().rstrip('.')
        if parsed.scheme.lower() not in ('http', 'https') or parsed.username or parsed.password:
            raise forms.ValidationError('Ingresa una URL pública de LinkedIn válida.')
        if hostname != 'linkedin.com' and not hostname.endswith('.linkedin.com'):
            raise forms.ValidationError('La URL debe pertenecer al dominio linkedin.com.')
        path = re.sub(r'/+', '/', parsed.path).rstrip('/')
        if not re.fullmatch(r'/in/[^/]+', path, re.I):
            raise forms.ValidationError('Ingresa la URL de un perfil personal de LinkedIn (/in/perfil).')
        return urlunsplit(('https', 'www.linkedin.com', path, '', ''))

    def clean_hourly_rate_clp(self):
        return _parse_clp(
            self.cleaned_data.get('hourly_rate_clp'),
            'Tarifa por hora',
            Decimal('99999999.99'),
        )

    def clean_monthly_salary_target_clp(self):
        return _parse_clp(
            self.cleaned_data.get('monthly_salary_target_clp'),
            'Pretensión mensual',
            Decimal('9999999999.99'),
        )

    def save(self, commit=True):
        candidate = super().save(commit=False)
        ev_raw = self.cleaned_data.get('audited_evidence_json')
        if ev_raw:
            try:
                candidate.audited_evidence = json.loads(ev_raw)
            except Exception:
                pass
        matrix_raw = self.cleaned_data.get('technical_skills_matrix_json')
        if matrix_raw:
            try:
                candidate.technical_skills_matrix = json.loads(matrix_raw)
            except Exception:
                pass
        if commit:
            candidate.save()
        return candidate


class EvaluationRubric7DForm(forms.ModelForm):
    class Meta:
        model = EvaluationRubric7D
        fields = [
            'candidate', 'evaluation_date',
            'dim_case_study', 'dim_portfolio', 'dim_tech_specific', 'dim_cardinal_skills',
            'dim_experience', 'dim_principles_safety', 'dim_innovation_rndi',
            'feedback'
        ]
        widgets = {
            'candidate': forms.Select(attrs={'class': 'form-control', 'id': 'id_candidate', 'required': True}),
            'evaluation_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control', 'required': True}),
            'dim_case_study': forms.NumberInput(attrs={'class': 'form-control rubro-slider-input', 'min': '0', 'max': '100', 'step': '1', 'id': 'dim_1', 'required': True}),
            'dim_portfolio': forms.NumberInput(attrs={'class': 'form-control rubro-slider-input', 'min': '0', 'max': '100', 'step': '1', 'id': 'dim_2', 'required': True}),
            'dim_tech_specific': forms.NumberInput(attrs={'class': 'form-control rubro-slider-input', 'min': '0', 'max': '100', 'step': '1', 'id': 'dim_3', 'required': True}),
            'dim_cardinal_skills': forms.NumberInput(attrs={'class': 'form-control rubro-slider-input', 'min': '0', 'max': '100', 'step': '1', 'id': 'dim_4', 'required': True}),
            'dim_experience': forms.NumberInput(attrs={'class': 'form-control rubro-slider-input', 'min': '0', 'max': '100', 'step': '1', 'id': 'dim_5', 'required': True}),
            'dim_principles_safety': forms.NumberInput(attrs={'class': 'form-control rubro-slider-input', 'min': '0', 'max': '100', 'step': '1', 'id': 'dim_6', 'required': True}),
            'dim_innovation_rndi': forms.NumberInput(attrs={'class': 'form-control rubro-slider-input', 'min': '0', 'max': '100', 'step': '1', 'id': 'dim_7', 'required': True}),
            'feedback': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Comentarios detallados de la evaluación...'}),
        }


    def clean(self):
        cleaned = super().clean()
        for name, value in cleaned.items():
            if name.startswith('dim_') and value is not None and not Decimal('0') <= value <= Decimal('100'):
                self.add_error(name, 'La puntuación debe estar entre 0 y 100.')
        return cleaned
