# Arquitectura del Sistema - EFINTEL ERP

Este documento describe la arquitectura global, diseño estructural, patrones de integración y modelo de componentes del ERP EFINTEL, conforme al estándar C4 modelado en diagramas Mermaid.

---

## 1. Visión General y Principios de Diseño

El ERP EFINTEL es una plataforma empresarial integral diseñada para la gestión operativa, financiera, de abastecimiento, remuneraciones y talento especializado en proyectos de ingeniería, automatización e I+D+i.

### Principios Arquitecturales
1. **Patrón HDA (HTML-Driven Architecture)**: En lugar de una arquitectura desacoplada SPA (Single Page Application) que incrementa la complejidad operativa y duplica modelos de datos, se adopta el patrón HDA combinando **Django Templates + HTMX + Alpine.js**. Esto permite interactividad reactiva, actualizaciones asíncronas vía AJAX y WebSockets (`htmx-ws`), y gestión ligera de estado en el cliente con mínima sobrecarga.
2. **Contenedores Stateless**: La capa de aplicación (Django ASGI web workers y Celery workers) es completamente *stateless*. Toda persistencia de archivos se delega a Supabase S3 Storage y la persistencia relacional a Supabase PostgreSQL con connection pooler.
3. **Procesamiento Asíncrono Desacoplado**: Operaciones I/O intensivas (generación de informes masivos en Excel/PDF, importación masiva con validación tributaria, liquidaciones de sueldo) son transferidas a workers de Celery respaldados por Redis 7.
4. **Seguridad Integral y Trazabilidad (Tríada CIA)**:
   - **Confidencialidad**: Encriptación en tránsito con TLS 1.3 vía Traefik, cookies seguras (`SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`), defensas anti-fuerza bruta vía `django-axes`, y Fail-Fast en configuraciones críticas.
   - **Integridad**: Auditoría transaccional con `django-simple-history` en modelos financieros, conciliación estricta 3-Way Match con tolerancia 0% para Órdenes de Compra vs Factura DTE 33, y validaciones atómicas en base de datos.
   - **Disponibilidad**: Monitoreo con `HEALTHCHECK` en Docker, reinicio automático de contenedores (`restart: unless-stopped`), colas de reintento en Celery y balanceo de carga.

---

## 2. Modelo C4 - Diagramas de Arquitectura

El modelo C4 permite documentar la arquitectura a diferentes niveles de abstracción:

```
+--------------------------------------------------------------+
|                     C4 Level 1: Context                      |
| (Usuarios, ERP EFINTEL, Sistemas Externos Cloud/Tributarios) |
+--------------------------------------------------------------+
                               |
                               v
+--------------------------------------------------------------+
|                    C4 Level 2: Containers                    |
| (Traefik, ASGI Web, Celery, Redis, Tax-API, PostgreSQL, S3)  |
+--------------------------------------------------------------+
                               |
                               v
+--------------------------------------------------------------+
|                    C4 Level 3: Components                    |
|   (Módulos Django: Expenses, Talent, Procurement, Payroll)   |
+--------------------------------------------------------------+
```

---

### 2.1 C4 Nivel 1: Diagrama de Contexto del Sistema (System Context)

Muestra los usuarios que interactúan con el ERP EFINTEL y los sistemas externos con los que se integra.

```mermaid
flowchart TB
    subgraph Users[Usuarios del Sistema]
        U_Admin[Administrador General / Dirección]
        U_Fin[Administrador de Finanzas]
        U_PM[Director de Proyecto / PM]
        U_Rend[Colaborador / Rendidor en Terreno]
        U_Talent[Evaluador Técnico de Talento]
    end

    subgraph CoreSystem[Límite del Sistema: EFINTEL ERP]
        ERP[EFINTEL ERP\nPlataforma de Gestión I+D+i\nDjango 6.1 + ASGI + HDA]
    end

    subgraph ExternalSystems[Sistemas Externos y Cloud Services]
        SII[Servicio tributario interno\nValidación RUT y cálculos referenciales\nSin consulta oficial al SII]
        SUPA_DB[(Supabase PostgreSQL\nBase de Datos Relacional\nConnection Pooler)]
        SUPA_S3[Supabase S3 Storage\nAlmacenamiento de Evidencias\nPDF / Comprobantes JPG-PNG]
        PORTAINER[Portainer / Docker Engine\nOrquestación y Despliegue]
        TRAEFIK[Traefik Edge Router\nTerminación TLS Let's Encrypt]
    end

    U_Admin -->|Gobierno, Auditoría y Configuración| ERP
    U_Fin -->|Liberación Pagos, F29, CXP, Centralización 5101| ERP
    U_PM -->|Control Presupuestario, Hitos, OC y Requisiciones| ERP
    U_Rend -->|Rendiciones, Gastos, Bitácora Vehículo y Evidencias| ERP
    U_Talent -->|Evaluación 7D, Clasificación y Cartera Especialistas| ERP

    ERP -->|Cálculos tributarios internos| SII
    ERP -->|Persistencia Transaccional SQL| SUPA_DB
    ERP -->|Carga / Descarga de Evidencias Seguras| SUPA_S3
    TRAEFIK -->|Enrutamiento HTTPS / WSS Seguro| ERP
    PORTAINER -.->|Supervisión y Ciclo de Vida| ERP
```

---

### 2.2 C4 Nivel 2: Diagrama de Contenedores (Container Diagram)

Describe los subsistemas de ejecución, contenedores Docker, almacenamiento y protocolos de comunicación.

```mermaid
flowchart TB
    Browser[Navegador Cliente\nHTML5 + CSS + Alpine.js + HTMX + Lucide]

    subgraph CloudEdge[Zona de Entrada y Proxy Inverso]
        Traefik[Traefik Proxy Inverso\nPuertos :80 / :443\nSSL Auto Let's Encrypt\nRed: controlmc_proxy]
    end

    subgraph DockerHost[Host Docker / Portainer - Red Interna: internal]
        subgraph WebASGI[Contenedor erp-web]
            Gunicorn[Gunicorn Master Process]
            UvicornWorkers[3x Uvicorn Workers\nDjango 6.1 Core ASGI :8000]
            StaticFiles[WhiteNoise Static Storage]
            Gunicorn --> UvicornWorkers
        end

        subgraph WorkerQueue[Contenedor erp-celery]
            CeleryWorker[Celery Asynchronous Worker\nConcurrency: 2\nImport / Export / Payroll]
        end

        subgraph InMemService[Contenedor erp-redis]
            Redis[(Redis 7 Alpine\nPuerto :6379\nBroker Celery + Channels Layer + Cache)]
        end

        subgraph SidecarService[Contenedor tax-api]
            TaxAPI[Tax API Sidecar\nFastAPI :8000\nServicio tributario interno]
        end
    end

    subgraph ManagedCloud[Infraestructura Administrada Supabase]
        PostgreSQL[(PostgreSQL Supabase\nPuerto :5432 / 6543\nTransaction Connection Pooler)]
        S3Bucket[Supabase S3 Bucket\nStorage de Evidencias\n/evidences/...]
    end

    Browser -->|HTTPS / WSS| Traefik
    Traefik -->|HTTP Proxy Pass :8000| Gunicorn
    UvicornWorkers -->|Lectura de Estáticos| StaticFiles

    UvicornWorkers -->|Channels WebSocket & Cache| Redis
    UvicornWorkers -->|Encolar Tareas Pesadas| Redis
    Redis -->|Consumo de Mensajes / Jobs| CeleryWorker

    UvicornWorkers -->|Peticiones Internas HTTP| TaxAPI

    UvicornWorkers -->|ORM SQL / Transacciones| PostgreSQL
    CeleryWorker -->|Lectura / Escritura SQL| PostgreSQL

    UvicornWorkers -->|django-storages boto3| S3Bucket
```

---

### 2.3 C4 Nivel 3: Diagrama de Componentes (Component Diagram)

Detalla la estructura interna de la aplicación Django, módulos funcionales, servicios transversales y capas de presentación.

```mermaid
flowchart TB
    subgraph HDA_Presentation[Capa de Presentación HDA]
        DTL[Django Template Engine\nLayouts base, gestion, candidate_list]
        HTMX_Layer[HTMX Engine\nPeticiones AJAX, Lazy Loading, htmx-ws]
        Alpine_Layer[Alpine.js Components\nModal Lightbox, Filtros Dinámicos, Acordeones]
        Lucide_Icons[Lucide SVG Icons]
    end

    subgraph Django_Apps[Módulos Funcionales Django ERP]
        subgraph App_Expenses[App: expenses]
            Exp_Models[Modelos: Expense, Document, Project,\nCategory, Vendor, ExpenseReport, VehicleLog]
            Exp_Views[Vistas: expense_list, expense_create,\nexpense_update, delete_document, gestion_view]
            Exp_Forms[Formularios: ExpenseForm, ExpenseReportForm,\nValidaciones Limpieza Evidencias]
            Exp_API[Django Ninja API Router:\nEndpoints REST /api/v1/expenses]
        end

        subgraph App_Talent[App: talent]
            Tal_Models[Modelos: SpecialistCandidate, EvaluationRubric7D]
            Tal_Views[Vistas: candidate_list, candidate_create,\ntaxonomy_dictionary, candidate_detail]
            Tal_Taxonomy[Estructura de Datos: SPECIALTY_TAXONOMY\n9 Partidas Oficiales, Subcategorías y Especialidades]
        end

        subgraph App_Procurement[App: procurement]
            Proc_Models[Modelos: ItemCatalog, PurchaseRequisition,\nPurchaseOrder, GoodsReceipt, ThreeWayMatch]
            Proc_Views[Vistas: catalog_view, requisition_flow,\npurchase_order_detail, match_reconciliation]
        end

        subgraph App_Payroll[App: payroll]
            Pay_Models[Modelos: EmployeeProfile, SalarySlip,\nPayrollCentralizationEntry]
            Pay_Views[Vistas: employee_directory, slip_generation,\ncentralization_entry_5101]
            Pay_Engine[Motor de Cálculo Previsional:\nLey 40h, AFP, FONASA/Isapre, Impuesto Único SII]
        end
    end

    subgraph CrossCutting_Services[Servicios Transversales y Middleware]
        Excel_Service[excel_service.py\nImportador/Exportador pandas & openpyxl\nErogaciones y Especialistas]
        SII_Service[sii.py / tax_api\nValidación RUT y simulación F29\ncon origen explícito]
        Audit_Middleware[Middleware: RequestLoggingMiddleware,\nAxesMiddleware, HistoryRequestMiddleware]
        Storages_Service[Storage Backend: boto3 S3Boto3Storage\nNormalización Nombres Evidencias]
    end

    HDA_Presentation --> Django_Apps
    App_Expenses --> CrossCutting_Services
    App_Talent --> CrossCutting_Services
    App_Procurement --> CrossCutting_Services
    App_Payroll --> CrossCutting_Services

    App_Expenses -.->|Imputación a Proyectos y Centros| App_Procurement
    App_Expenses -.->|Asignación Responsable| App_Talent
    App_Payroll -.->|Centralización Contable Gastos Personal| App_Expenses
```

---

## 3. Diagramas de Secuencia e Interacciones Clave

### 3.1 Flujo de Registro de Erogación con Múltiples Evidencias y Visor Interactivo (Lightbox)

```mermaid
sequenceDiagram
    autonumber
    actor Colaborador as Colaborador / Usuario
    participant Browser as Navegador (Alpine.js / HTMX)
    participant Django as Servidor Django (expenses.views)
    participant Storage as Supabase S3 / Local Media
    participant DB as PostgreSQL Supabase

    Colaborador->>Browser: Selecciona archivos (PDF, JPG, PNG) en formulario de gasto
    Colaborador->>Browser: Envía formulario (POST multipart/form-data)
    Browser->>Django: POST /gastos/nuevo/ con datos + archivos adjuntos
    Django->>Django: ExpenseForm.clean(): valida neto + impuestos + formato archivos
    Django->>DB: INSERT Expense (estado: EN_REVISION_DOCUMENTAL)
    loop Por cada archivo adjunto
        Django->>Django: Normaliza nombre: {project_code}_{category}_{uuid}.{ext}
        Django->>Storage: Guarda archivo físico
        Django->>DB: INSERT Document(expense, file, title, file_type)
    end
    Django-->>Browser: HTTP 302 Redirección a /gestion/
    Browser->>Django: GET /gestion/
    Django-->>Browser: Renderiza tabla con miniaturas de evidencias y data-attributes
    Colaborador->>Browser: Clic en botón "Ver Evidencia"
    Browser->>Browser: Alpine.js previewDocument(url, type, title): abre Modal
    Browser->>Storage: Carga contenido en <img> o <object type="application/pdf">
    Colaborador->>Browser: Visualiza evidencia sin descargas ni pestañas vacías
```

### 3.2 Flujo de Conciliación 3-Way Match con Tolerancia 0%

```mermaid
sequenceDiagram
    autonumber
    actor Finanzas as Auditor de Finanzas
    participant Web as ERP Procurement Views
    participant Matcher as ThreeWayMatch Engine
    participant DB as PostgreSQL Supabase

    Finanzas->>Web: Solicita Conciliación de Orden de Compra (OC)
    Web->>DB: Obtiene PurchaseOrder (Monto Neto OC, Ítems pactados)
    Web->>DB: Obtiene GoodsReceipt (Cantidades recibidas conformes en terreno)
    Web->>DB: Obtiene Factura Electrónica DTE 33 (Monto Facturado, RUT)
    Web->>Matcher: Ejecuta validación comparativa
    Matcher->>Matcher: Calcula diferencia_monto = |OC.neto - DTE.neto|
    Matcher->>Matcher: Calcula diferencia_cantidades = |OC.cant - Goods.cant|
    alt diferencia_monto == 0 Y diferencia_cantidades == 0
        Matcher->>DB: UPDATE ThreeWayMatch: status = 'MATCH_PERFECTO'
        Matcher->>DB: UPDATE PurchaseOrder: status = 'CONCILIADA_MATCH'
        Web-->>Finanzas: Notificación: Conciliación Exitosa (Tolerancia 0% OK)
    else Discrepancia Detectada
        Matcher->>DB: UPDATE ThreeWayMatch: status = 'DISCREPANCIA_PRECIO' / 'DISCREPANCIA_CANTIDAD'
        Web-->>Finanzas: Alerta de Auditoría: Bloqueo de Pago Automático
    end
```

---

## 4. Arquitectura de Seguridad (Tríada CIA)

### Confidencialidad
- **RBAC (Role-Based Access Control)**: Grupos de usuarios segregados (`Administrador General`, `Administrador Finanzas`, `Director de Proyecto`, `Colaborador`).
- **Políticas HTTP Seguras**:
  - `SECURE_SSL_REDIRECT = True` en producción.
  - `SESSION_COOKIE_SECURE = True`, `CSRF_COOKIE_SECURE = True`.
  - `SECURE_HSTS_SECONDS = 31536000` con `includeSubDomains` y `preload`.
  - `X_FRAME_OPTIONS = 'DENY'` (defensa contra Clickjacking).
- **Control de Acceso Anti-Brute-Force**: Integración de `django-axes` bloqueando IPs tras 5 intentos fallidos con un enfriamiento de 1 hora.

### Integridad
- **Trazabilidad**: `HistoricalRecords` mantiene versiones de `Project`, `Expense`, `PurchaseOrder`, `PurchaseRequisition` y `SalarySlip`; `AuditLog` registra actor, transición, estado previo/nuevo y motivo para aprobaciones y firmas.
- **Importación Excel**: La vista previa no persiste gastos; la confirmación encola Celery, revalida y guarda todas las filas en una transacción. Los trabajos y errores se guardan por usuario; las exportaciones sobre 500 filas también usan Celery.
- **Presupuesto de proyecto**: El gasto real suma pagos netos en CLP; el comprometido corresponde al saldo neto de órdenes no canceladas, descontando gastos pagados vinculados a la OC. La exposición combina ambos importes; nómina queda excluida sin asignación a proyecto.
- **Validación Estricta de Balances**:
  - En `Expense.clean()`: comprobación de consistencia matemática entre montos netos, IVA, impuesto específico y total.
  - En `PayrollCentralizationEntry`: verificación automática de `total_debit == total_credit`.
- **Almacenamiento Descriptivo y Sanitizado**: Almacenamiento de archivos con UUID y nombres sanitizados, previniendo sobreescrituras accidentales e inyecciones de ruta (*Path Traversal*).

### Disponibilidad
- **Arquitectura de Contenedores con Autorrecuperación**: Configuración de `restart: unless-stopped` en todos los servicios de Docker Compose.
- **Health Checks Activos**: `/health/ready/` verifica DB y Redis sin exponer errores internos; Docker comprueba ese endpoint y Redis tiene un healthcheck propio. Celery mantiene su comprobación de worker.
- **Aislamiento de Cargas**: Los procesos pesados de cómputo y reportería no consumen recursos del servidor web ASGI, ya que se ejecutan en el contenedor independiente `erp-celery`.
