import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.template.loader import get_template
from django.test import SimpleTestCase, TestCase
from django.urls import reverse


TEMPLATES_ROOT = Path(settings.BASE_DIR) / "templates"
CSS_ROOT = Path(settings.BASE_DIR) / "static" / "css"
TAG_PATTERN = re.compile(r"<(input|select|textarea)\b[^>]*>", re.I | re.S)


class VisualSourceQualityTests(SimpleTestCase):
    """Fast checks that keep the shared visual system enforceable in CI."""

    @classmethod
    def template_sources(cls):
        for path in sorted(TEMPLATES_ROOT.rglob("*.html")):
            yield path, path.read_text(encoding="utf-8")

    def test_all_templates_compile(self):
        for path, _source in self.template_sources():
            with self.subTest(template=path.relative_to(TEMPLATES_ROOT)):
                get_template(str(path.relative_to(TEMPLATES_ROOT)))

    def test_templates_do_not_contain_inline_styles(self):
        inline_style = re.compile(r"(?<!:)\bstyle\s*=|:style\s*=|<style\b", re.I)
        failures = []
        for path, source in self.template_sources():
            if inline_style.search(source):
                failures.append(str(path.relative_to(TEMPLATES_ROOT)))
        self.assertEqual(failures, [], f"Estilos embebidos encontrados en: {failures}")

    def test_literal_form_controls_have_accessible_names(self):
        failures = []
        for path, source in self.template_sources():
            for match in TAG_PATTERN.finditer(source):
                tag = match.group(0)
                if re.search(r'type\s*=\s*["\']hidden["\']', tag, re.I):
                    continue
                if not re.search(r"\b(id|aria-label|aria-labelledby)\s*=", tag, re.I):
                    line = source.count("\n", 0, match.start()) + 1
                    failures.append(f"{path.relative_to(TEMPLATES_ROOT)}:{line}")
        self.assertEqual(failures, [], f"Controles sin nombre accesible: {failures}")

    def test_images_have_alternative_text(self):
        missing_alt = re.compile(r"<img\b(?![^>]*\balt\s*=)[^>]*>", re.I | re.S)
        failures = []
        for path, source in self.template_sources():
            for match in missing_alt.finditer(source):
                line = source.count("\n", 0, match.start()) + 1
                failures.append(f"{path.relative_to(TEMPLATES_ROOT)}:{line}")
        self.assertEqual(failures, [], f"Imágenes sin texto alternativo: {failures}")

    def test_icon_only_buttons_have_accessible_names(self):
        button_pattern = re.compile(r"<button\b([^>]*)>(.*?)</button>", re.I | re.S)
        failures = []
        for path, source in self.template_sources():
            for match in button_pattern.finditer(source):
                attrs, body = match.groups()
                visible_text = re.sub(r"<[^>]+>|{%.*?%}|{{.*?}}|&times;|&#x2715;|✕", "", body, flags=re.S).strip()
                named = re.search(r"\b(aria-label|aria-labelledby|title)\s*=", attrs, re.I)
                if not visible_text and not named:
                    line = source.count("\n", 0, match.start()) + 1
                    failures.append(f"{path.relative_to(TEMPLATES_ROOT)}:{line}")
        self.assertEqual(failures, [], f"Botones sin nombre accesible: {failures}")

    def test_shared_layout_includes_accessibility_and_responsive_contracts(self):
        base = (TEMPLATES_ROOT / "base.html").read_text(encoding="utf-8")
        css = "\n".join(path.read_text(encoding="utf-8") for path in CSS_ROOT.glob("*.css"))
        for marker in ('class="skip-link"', 'id="main-content"', 'tabindex="-1"', 'aria-current="page"'):
            with self.subTest(marker=marker):
                self.assertIn(marker, base)
        for marker in ("focus-visible", "prefers-reduced-motion", "max-width:800px", "max-width:480px", ".table-scroll"):
            with self.subTest(marker=marker):
                self.assertIn(marker, css.replace(" ", ""))


class RepresentativeScreenRenderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser(
            username="visual-admin",
            email="visual-admin@efintel.test",
            password="test-password",
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_main_screens_render_with_shared_workspace(self):
        routes = (
            "dashboard",
            "expense_list",
            "project_list",
            "work_inbox",
            "talent:candidate_list",
            "payroll:employee_list",
        )
        for route in routes:
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'class="erp-workspace"')
                self.assertContains(response, 'id="main-content"')
                self.assertContains(response, "Saltar al contenido")

    def test_anonymous_user_is_redirected_from_financial_screen(self):
        self.client.logout()
        response = self.client.get(reverse("expense_list"))
        self.assertEqual(response.status_code, 302)
