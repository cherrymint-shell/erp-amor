import io
import os
from xml.sax.saxutils import escape

from django.conf import settings
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


EFINTEL_BLUE = colors.HexColor('#123B5D')
EFINTEL_TEAL = colors.HexColor('#00A6A6')
LIGHT_BLUE = colors.HexColor('#EAF2F7')


def _text(value, fallback='No informado'):
    return escape(str(value)) if value not in (None, '', [], {}) else fallback


def _money(value):
    if value in (None, ''):
        return 'No informada'
    return f"${value:,.0f} CLP".replace(',', '.')


def _footer(canvas, document):
    canvas.saveState()
    canvas.setStrokeColor(colors.HexColor('#D4DEE5'))
    canvas.line(18 * mm, 14 * mm, 192 * mm, 14 * mm)
    canvas.setFillColor(colors.HexColor('#566573'))
    canvas.setFont('Helvetica', 8)
    canvas.drawString(18 * mm, 9 * mm, 'EFINTEL · Documento interno')
    canvas.drawRightString(192 * mm, 9 * mm, f'Página {document.page}')
    canvas.restoreState()


def build_candidate_pdf(candidate, evaluations):
    output = io.BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=20 * mm,
        title=f'Ficha de especialista - {candidate.full_name}',
        author='EFINTEL ERP',
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name='EfintelTitle', parent=styles['Title'], textColor=EFINTEL_BLUE,
        fontSize=20, leading=24, alignment=TA_CENTER, spaceAfter=5 * mm,
    ))
    styles.add(ParagraphStyle(
        name='EfintelSection', parent=styles['Heading2'], textColor=EFINTEL_BLUE,
        fontSize=12, leading=15, spaceBefore=5 * mm, spaceAfter=2 * mm,
    ))
    styles.add(ParagraphStyle(name='EfintelSmall', parent=styles['BodyText'], fontSize=8, leading=10))

    story = []
    logo_path = os.path.join(settings.BASE_DIR, 'static', 'img', 'efintel_logo.png')
    if os.path.exists(logo_path):
        logo = Image(logo_path, width=42 * mm, height=14 * mm, kind='proportional')
        logo.hAlign = 'CENTER'
        story.extend([logo, Spacer(1, 3 * mm)])
    story.append(Paragraph('Ficha de Especialista', styles['EfintelTitle']))
    story.append(Paragraph(
        f"Generada el {timezone.localtime():%d/%m/%Y %H:%M} · Uso interno",
        styles['EfintelSmall'],
    ))

    def section(title, rows, widths=(48 * mm, 122 * mm)):
        story.append(Paragraph(title, styles['EfintelSection']))
        table = Table(
            [[Paragraph(f'<b>{escape(label)}</b>', styles['BodyText']), Paragraph(_text(value), styles['BodyText'])] for label, value in rows],
            colWidths=list(widths),
            repeatRows=0,
        )
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (0, -1), LIGHT_BLUE),
            ('TEXTCOLOR', (0, 0), (0, -1), EFINTEL_BLUE),
            ('GRID', (0, 0), (-1, -1), 0.35, colors.HexColor('#C7D4DD')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ]))
        story.append(table)

    section('Identificación y contacto', [
        ('Nombre', candidate.full_name), ('RUT', candidate.rut), ('Correo', candidate.email),
        ('Teléfono', candidate.phone), ('Región', candidate.region), ('Comuna / ciudad', candidate.city),
        ('LinkedIn', candidate.linkedin_url), ('Portafolio', candidate.portfolio_url), ('GitHub', candidate.github_url),
    ])
    section('Perfil técnico', [
        ('Categoría', candidate.get_category_code_display()), ('Subcategoría', candidate.subcategory_title),
        ('Especialidad', candidate.specialty_title), ('Seniority', candidate.get_seniority_display()),
        ('TRL', candidate.get_trl_level_display()), ('Resumen', candidate.summary),
    ])
    section('Condiciones y estado', [
        ('Disponibilidad', candidate.get_availability_display()),
        ('Tarifa por hora', _money(candidate.hourly_rate_clp)),
        ('Pretensión mensual', _money(candidate.monthly_salary_target_clp)),
        ('Estado en cartera', candidate.get_status_display()),
    ])

    evidence_rows = []
    for key, evidence in (candidate.audited_evidence or {}).items():
        if isinstance(evidence, dict) and evidence.get('checked'):
            evidence_rows.append((key.replace('_', ' ').title(), evidence.get('link') or 'Verificada sin enlace'))
    section('Evidencia técnica auditada', evidence_rows or [('Estado', 'Sin evidencia registrada')])

    skill_data = [['Herramienta', 'Nivel', 'Años', 'Tipo de requisito']]
    for skill in candidate.technical_skills_matrix or []:
        skill_data.append([
            _text(skill.get('tool'), ''), _text(skill.get('level'), ''),
            _text(skill.get('years'), ''), _text(skill.get('requirement_type'), ''),
        ])
    if len(skill_data) == 1:
        skill_data.append(['Sin registros', '', '', ''])
    skill_table = Table(skill_data, colWidths=[50 * mm, 20 * mm, 20 * mm, 80 * mm], repeatRows=1)
    skill_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), EFINTEL_BLUE), ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -1), 0.35, colors.HexColor('#C7D4DD')), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('FONTSIZE', (0, 0), (-1, -1), 8), ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, LIGHT_BLUE]),
    ]))
    story.append(KeepTogether([Paragraph('Matriz de dominio técnico', styles['EfintelSection']), skill_table]))

    evaluation_data = [['Fecha', 'Evaluador', 'Puntaje', 'Resultado', 'Vigencia']]
    for evaluation in evaluations:
        evaluation_data.append([
            evaluation.evaluation_date.strftime('%d/%m/%Y'),
            evaluation.evaluator.get_full_name() or evaluation.evaluator.username,
            f'{evaluation.total_weighted_score}/100', evaluation.get_result_status_display(),
            evaluation.valid_until.strftime('%d/%m/%Y') if evaluation.valid_until else 'No informada',
        ])
    if len(evaluation_data) == 1:
        evaluation_data.append(['Sin evaluaciones', '', '', '', ''])
    evaluation_table = Table(evaluation_data, colWidths=[28 * mm, 42 * mm, 24 * mm, 48 * mm, 28 * mm], repeatRows=1)
    evaluation_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), EFINTEL_TEAL), ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -1), 0.35, colors.HexColor('#C7D4DD')), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('FONTSIZE', (0, 0), (-1, -1), 8), ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, LIGHT_BLUE]),
    ]))
    story.append(KeepTogether([Paragraph('Historial de evaluaciones', styles['EfintelSection']), evaluation_table]))

    document.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return output.getvalue()
