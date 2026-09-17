"""
Jerarquía Completa de Especialidades Técnicas (Lista Oficial EFINTEL)
Taxonomía estructurada en 9 Partidas principales, Subcategorías y Especialidades específicas.
"""

SPECIALTY_TAXONOMY = {
    "1": {
        "name": "1. Electricidad de Potencia e Infraestructura",
        "subcategories": {
            "1.1 Alta y Media Tensión": [
                "Especialista en Protecciones Eléctricas y Coordinación de Aislamiento",
                "Ingeniero de Subestaciones y Líneas de Distribución",
                "Técnico Montajista / Liniero de Media Tensión"
            ],
            "1.2 Baja Tensión e Instalaciones Interiores": [
                "Ingeniero Proyectista Eléctrico SEC (Clase A / B / C / Tramitación TE1)",
                "Técnico Electricista Instalador y Tablerista Industrial",
                "Auditor de Calidad de Energía y Análisis de Redes Eléctricas"
            ],
            "1.3 Energías Renovables, Respaldo y Almacenamiento": [
                "Especialista en Sistemas Fotovoltaicos (On-Grid / Off-Grid)",
                "Especialista en Bancos de Baterías (BESS / Litio / Plomo Ácido)",
                "Técnico de Sistemas de Respaldo Crítico (UPS y Grupos Electrógenos)"
            ]
        }
    },
    "2": {
        "name": "2. Automatización y Control Industrial",
        "subcategories": {
            "2.1 Programación de Controladores (PLC / PAC / DCS)": [
                "Programador PLC Senior (Siemens TIA Portal, Rockwell RSLogix, Schneider)",
                "Ingeniero de Control de Procesos y Bucles PID",
                "Especialista en Sistemas de Parada de Emergencia y Seguridad Funcional (SIL/SIS)"
            ],
            "2.2 Sistemas SCADA, HMI e Interfaces Operacionales": [
                "Desarrollador SCADA Industrial (Ignition, Wonderware, WinCC)",
                "Diseñador de Interfaces HMI de Planta"
            ],
            "2.3 Instrumentación de Campo y Redes Industriales OT": [
                "Técnico Instrumentista de Calibración y Metrología (4-20mA, HART, Sensores)",
                "Especialista en Redes OT (Profibus, Modbus, PROFINET, EtherNet/IP)"
            ],
            "2.4 Accionamientos y Control de Movimiento": [
                "Especialista en Variadores de Frecuencia (VFD) y Partidores Suaves",
                "Ingeniero de Motion Control (Servomotores, Robótica Industrial)"
            ]
        }
    },
    "3": {
        "name": "3. Domótica e Inmótica (BMS & Climatización)",
        "subcategories": {
            "3.1 Gestión y Automatización de Edificios (BMS)": [
                "Integrador de Sistemas BMS (Honeywell, Johnson Controls, KNX, BACnet)",
                "Ingeniero de Eficiencia y Monitoreo de Consumos (Smart Buildings)"
            ],
            "3.2 Climatización y Eficiencia Energética (HVAC)": [
                "Especialista en Climatización HVAC y Termostatos Inteligentes",
                "Consultor de Eficiencia Energética en Edificación"
            ],
            "3.3 Seguridad Electrónica y Corrientes Débiles": [
                "Especialista en CCTV, Analítica de Video y Cámaras IP",
                "Especialista en Control de Acceso y Detección de Incendio",
                "Técnico de Cableado Estructurado y Fibra Óptica Inmótica"
            ]
        }
    },
    "4": {
        "name": "4. Electrónica y Hardware (PCB / Firmware)",
        "subcategories": {
            "4.1 Diseño Esquemático y PCB Multicapa": [
                "Ingeniero de Diseño Hardware / PCB (Altium Designer, KiCad, Eagle)",
                "Especialista en Integridad de Señal y Compatibilidad Electromagnética (EMC/EMI)",
                "Técnico de Ensamble y Soldadura SMD de Precisión"
            ],
            "4.2 Firmware y Sistemas Embebidos": [
                "Desarrollador Firmware C/C++ (STM32, ESP32, ARM Cortex, Microchip)",
                "Ingeniero de Sistemas Operativos en Tiempo Real (RTOS / FreeRTOS)"
            ],
            "4.3 Electrónica de Potencia y Fuentes Conmutadas": [
                "Diseñador de Fuentes Conmutadas (SMPS), Inversores y Convertidores DC-DC",
                "Especialista en Gestión Térmica de Circuitos"
            ],
            "4.4 Prototipado Rápido y Telecomunicaciones IoT / RF": [
                "Diseñador de Dispositivos IoT de Bajo Consumo (LoRaWAN, Zigbee, BLE)",
                "Especialista en Prototipado 3D Técnico y Enclosures Mecatrónicos"
            ]
        }
    },
    "5": {
        "name": "5. Redes, Conectividad e Informática (TI & Ciberseguridad)",
        "subcategories": {
            "5.1 Infraestructura de Redes y Telecomunicaciones": [
                "Ingeniero de Redes y Telecomunicaciones (Cisco CCNA/CCNP, Huawei, Aruba)",
                "Especialista en Enlaces Inalámbricos y Fibra Óptica Industrial"
            ],
            "5.2 Servidores, Sistemas Operativos y SysAdmin": [
                "Administrador de Sistemas Linux / Windows Server (SysAdmin)",
                "Especialista en Soporte TI de Nivel 2/3 e Infraestructura On-Premise"
            ],
            "5.3 Ciberseguridad Industrial e Interoperabilidad IT/OT": [
                "Especialista en Ciberseguridad OT (ISA/IEC 62443, Firewalls Fortinet/Palo Alto)",
                "Arquitecto de Convergencia e Interoperabilidad IT/OT (DMZ Industrial, Segmentación)"
            ]
        }
    },
    "6": {
        "name": "6. Tecnologías Inmersivas y Gemelos Digitales (VR/AR/LiDAR)",
        "subcategories": {
            "6.1 Gemelos Digitales (Digital Twins) y Modelado 3D": [
                "Arquitecto de Gemelos Digitales e Integración de Datos IoT en Vivo",
                "Desarrollador 3D Web / Gráficos en Tiempo Real (WebGL, Three.js, Babylon.js)",
                "Modelador 3D Paramétrico Industrial (SolidWorks, Blender, CAD)"
            ],
            "6.2 Realidad Virtual (VR) y Realidad Aumentada (AR)": [
                "Desarrollador AR / VR Industrial (Unity 3D, Unreal Engine, Meta Quest, HoloLens)",
                "Diseñador de Simuladores de Capacitación y Entornos Inmersivos"
            ],
            "6.3 Captura de Realidad, Escaneo Láser 3D y LiDAR": [
                "Especialista en Escaneo Láser 3D / LiDAR y Nubes de Puntos",
                "Fotogrametrista y Procesador de Datos Geoespaciales"
            ]
        }
    },
    "7": {
        "name": "7. Software, Datos, IA y Cloud",
        "subcategories": {
            "7.1 Desarrollo de Software & Aplicaciones": [
                "Desarrollador Frontend (React, Vue, Next.js, TypeScript)",
                "Desarrollador Backend (Python, Node.js, FastAPI, WebSockets, Go)",
                "Desarrollador Fullstack & Arquitecto de Software"
            ],
            "7.2 Arquitectura Cloud, Infraestructura & DevOps": [
                "Arquitecto Cloud (AWS, Azure, GCP)",
                "Ingeniero DevOps / SRE (Docker, Kubernetes, CI/CD, Terraform)"
            ],
            "7.3 Ingeniería de Datos, Analítica e Inteligencia Artificial": [
                "Ingeniero de Datos (Data Engineer / Pipelines de Telemetría)",
                "Especialista en Machine Learning, IA y Visión Artificial",
                "Ingeniero MLOps (Despliegue de Modelos Predictivos)"
            ]
        }
    },
    "8": {
        "name": "8. Gestión de Proyectos y Dirección Técnica (PMO)",
        "subcategories": {
            "8.1 Planificación, Control de Hitos y Cronogramas": [
                "Project Manager / Coordinador de Proyectos Tecnológicos (PMP, Scrum Master)",
                "Planificador y Controller de Proyectos (Gantt, Curvas S, Control de Plazos)"
            ],
            "8.2 Supervisión Técnica, Inspección de Obra y Calidad": [
                "Director Técnico / Jefe de Área I+D+i",
                "Inspector Técnico de Obras y Faenas (ITO Eléctrico / Tecnológico)",
                "Especialista en Aseguramiento y Control de Calidad Técnica (QA/QC)"
            ],
            "8.3 Gestión de Riesgos, Recursos y Adquisiciones Técnicas": [
                "Especialista en Gestión de Riesgos Técnicos y Operativos",
                "Comprador Técnico y Gestor de Suministros Críticos de Ingeniería"
            ]
        }
    },
    "9": {
        "name": "9. Administración, Finanzas y Gestión Comercial",
        "subcategories": {
            "9.1 Gestión Comercial, Cotizaciones y Propuestas Técnicas": [
                "Encargado de Desarrollo Comercial y Financiamiento I+D",
                "Ingeniero de Propuestas Técnicas, Cotizaciones y Licitaciones",
                "Ejecutivo de Cuentas Técnicas / Key Account Manager B2B"
            ],
            "9.2 Administración, Finanzas y Control de Presupuesto": [
                "Administrador de Finanzas y Control Presupuestario",
                "Contador / Analista de Costos y Facturación"
            ],
            "9.3 Legal, Contratos y Propiedad Intelectual": [
                "Encargada de Contratos, Cumplimiento y Gestión Documental PMI",
                "Asesor Legal en Propiedad Intelectual (PI), Patentes y Acuerdos de Confidencialidad (NDAs)"
            ],
            "9.4 Gestión del Talento y Personas": [
                "Reclutador Técnico / Talent Acquisition de Ingeniería",
                "Encargado de Personas, Onboarding y Formación Técnica"
            ]
        }
    }
}
