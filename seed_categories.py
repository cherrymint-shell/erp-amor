import os
import django
import sys

# Set up Django environment
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from expenses.models import Category

def run_seed():
    print("Seeding professional CBS categories and Chart of Accounts...")

    # Define the complete EFINTEL CBS structure
    cbs_structure = {
        "1000": {
            "name": "Recursos Humanos y Especialidades I+D+i",
            "children": {
                "1100": "Personal Staff Core (Fijo / Sueldos Base)",
                "1201": "Electricidad de Potencia e Infraestructura",
                "1202": "Automatización y Control Industrial",
                "1203": "Domótica e Inmótica (BMS & Climatización)",
                "1204": "Electrónica y Sistemas de Hardware (PCB / Firmware)",
                "1205": "Redes, Conectividad e Informática (TI & Ciberseguridad)",
                "1206": "Tecnologías Inmersivas y Gemelos Digitales (VR/AR/LiDAR)",
                "1207": "Gestión Administrativa, Dir. de Proyectos (PMP/Agile)"
            }
        },
        "2000": {
            "name": "Materiales, Insumos e Infraestructura de Trabajo",
            "children": {
                "2100": "Componentes Electrónicos Prototipado",
                "2200": "Equipamiento Industrial de Campo",
                "2300": "Materiales Eléctricos y de Montaje",
                "2301": "Arriendo de Oficinas y Espacios de Trabajo",
                "2400": "Insumos de Oficina, Aseo, Cafetería y Papelería"
            }
        },
        "3000": {
            "name": "Logística y Desplazamiento Terreno",
            "children": {
                "3101": "Combustibles / Bencina",
                "3102": "Arriendo Vehículos 4x4",
                "3103": "Pasajes de Bus Interurbano",
                "3104": "Pasajes de Micro / Urbano",
                "3105": "Pasajes de Colectivos / Taxis",
                "3106": "Uber / Cabify / Didi",
                "3107": "Peajes & Tag Nacionales",
                "3108": "Reembolso Kilometraje Particular",
                "3200": "Viáticos Alimentación y Alojamiento Terreno"
            }
        },
        "4000": {
            "name": "Software, Herramientas Digitales y Formación",
            "children": {
                "4100": "Licencias de Ingeniería & Diseño (Altium/Unity/Unreal)",
                "4200": "Infraestructura y Servidores Cloud Tradicionales",
                "4201": "Cursos, Capacitación y Certificaciones Técnicas para Especialistas",
                "4300": "Herramientas de Gestión de Proyectos / Software General"
            }
        },
        "7000": {
            "name": "Software, Datos, Inteligencia Artificial y Cloud",
            "children": {
                "7100": "Licencias IA y Modelos Propietarios",
                "7200": "Cloud & Computación GPU de Alto Rendimiento",
                "7300": "Consumo de APIs LLM (OpenAI, Anthropic, Gemini)",
                "7400": "MLOps, Pipelines de Datos y Despliegue de Modelos"
            }
        }
    }

    # Create Parents and Children
    for p_code, p_data in cbs_structure.items():
        parent_cat, _ = Category.objects.get_or_create(
            code=p_code,
            defaults={'name': p_data['name'], 'description': 'Partida Principal (Macro-categoría)'}
        )
        if parent_cat.name != p_data['name']:
            parent_cat.name = p_data['name']
            parent_cat.save()
        print(f"Parent: {parent_cat.code} - {parent_cat.name}")

        for c_code, c_name in p_data['children'].items():
            child_cat, _ = Category.objects.get_or_create(
                code=c_code,
                defaults={'name': c_name, 'parent': parent_cat}
            )
            if child_cat.name != c_name or child_cat.parent != parent_cat:
                child_cat.name = c_name
                child_cat.parent = parent_cat
                child_cat.save()
            print(f"  Child: {child_cat.code} - {child_cat.name}")

    print("✅ CBS Seeding completed successfully.")

if __name__ == "__main__":
    run_seed()
