# Diccionario de Datos y Modelo Entidad-Relación (ERD) - EFINTEL ERP

Este documento contiene la especificación integral del modelo de datos relacional de la plataforma EFINTEL ERP, implementado sobre PostgreSQL (Supabase). Incluye el diagrama global Entidad-Relación (ERD) en sintaxis Mermaid y el diccionario de datos exhaustivo para todos los modelos del ecosistema.

---

## 1. Diagrama Entidad-Relación Global (Mermaid ERD)

```mermaid
erDiagram
    %% Core & Auth
    USER {
        int id PK
        string username UK
        string email
        string first_name
        string last_name
        boolean is_active
        boolean is_staff
        datetime date_joined
    }

    USER_PROFILE {
        int id PK
        int user_id FK,UK
        string rut
        string job_title
        text description
        datetime created_at
        datetime updated_at
    }

    %% Expenses & Projects
    PROJECT {
        int id PK
        string code UK
        string name
        text description
        int manager_id FK
        int parent_id FK
        decimal assigned_budget_clp
        decimal assigned_budget_usd
        decimal actual_cost_clp
        decimal total_income_clp
        string payment_method
        string type
        string status
        int category_id FK
        int created_by_id FK
        datetime created_at
        datetime updated_at
    }

    PROJECT_PHASE {
        int id PK
        int project_id FK
        int phase_number
        string name
        text description
        decimal planned_amount_clp
        decimal income_amount_clp
        decimal expense_amount_clp
        date due_date
        boolean is_completed
        datetime created_at
        datetime updated_at
    }

    CATEGORY {
        int id PK
        string code UK
        string name
        text description
        int parent_id FK
        datetime created_at
        datetime updated_at
    }

    VENDOR {
        int id PK
        string rut UK
        string name
        string provider_type
        string business_line
        string bank
        string account_type
        string account_number
        string email
        int payment_terms
        datetime created_at
        datetime updated_at
    }

    EXPENSE_REPORT {
        int id PK
        string report_code UK
        string title
        int user_id FK
        int project_id FK
        date start_date
        date end_date
        text purpose
        string status
        int approved_by_id FK
        datetime approved_at
        text notes
        datetime created_at
        datetime updated_at
    }

    EXPENSE {
        int id PK
        string expense_code UK
        int report_id FK
        int project_id FK
        int category_id FK
        int vendor_id FK
        string document_number
        decimal amount_clp
        string tax_type
        decimal tax_amount_clp
        decimal total_amount_clp
        decimal specific_tax_clp
        decimal amount_usd
        string currency
        decimal exchange_rate
        text description
        date date
        string region
        string comuna
        string vehicle_ownership
        boolean is_reimbursement
        string approval_status
        int user_id FK
        int responsible_person_id FK
        int elevated_by_id FK
        int paid_by_id FK
        datetime paid_at
        text rejection_reason
        datetime created_at
        datetime updated_at
    }

    DOCUMENT {
        int id PK
        int expense_id FK
        string file
        string file_type
        string title
        datetime uploaded_at
        int uploaded_by_id FK
    }

    VEHICLE_LOG {
        int id PK
        int expense_id FK,UK
        int project_id FK
        string license_plate
        string driver_name
        string driver_rut
        decimal odometer_start
        decimal odometer_end
        decimal km_traveled
        string fuel_type
        decimal fuel_liters
        string route_origin
        string route_destination
        date log_date
        text notes
        datetime created_at
    }

    %% Talent App
    SPECIALIST_CANDIDATE {
        int id PK
        string rut UK
        string first_name
        string last_name
        string email
        string phone
        string region
        string city
        string category_code
        string subcategory_title
        string specialty_title
        string seniority
        int trl_level
        string portfolio_url
        string github_url
        string linkedin_url
        decimal hourly_rate_clp
        decimal monthly_salary_target_clp
        string availability
        json audited_evidence
        json technical_skills_matrix
        string status
        text summary
        datetime created_at
        datetime updated_at
    }

    EVALUATION_RUBRIC_7D {
        int id PK
        int candidate_id FK
        int evaluator_id FK
        date evaluation_date
        decimal dim_case_study
        decimal dim_portfolio
        decimal dim_tech_specific
        decimal dim_cardinal_skills
        decimal dim_experience
        decimal dim_principles_safety
        decimal dim_innovation_rndi
        boolean is_knockout
        decimal total_weighted_score
        string result_status
        date valid_until
        text feedback
        datetime created_at
    }

    %% Procurement App
    ITEM_CATALOG {
        int id PK
        string code UK
        string name
        int category_id FK
        string unit
        decimal reference_price_clp
        decimal reference_price_usd
        int sla_days
        int preferred_vendor_id FK
        text specifications
        boolean is_active
    }

    PURCHASE_REQUISITION {
        int id PK
        string code UK
        int requester_id FK
        int project_id FK
        text purpose
        string priority
        string status
        date required_date
        int approved_by_id FK
        datetime approved_at
        text rejection_reason
        decimal total_estimated_clp
        datetime created_at
        datetime updated_at
    }

    REQUISITION_ITEM {
        int id PK
        int requisition_id FK
        int catalog_item_id FK
        string description
        decimal quantity
        decimal unit_price
        decimal subtotal
    }

    PURCHASE_ORDER {
        int id PK
        string code UK
        int requisition_id FK
        int vendor_id FK
        int project_id FK
        int issuer_id FK
        date issue_date
        date expected_delivery_date
        string payment_terms
        string delivery_address
        decimal net_amount_clp
        decimal tax_rate
        decimal tax_amount_clp
        decimal total_amount_clp
        string status
        text terms_and_conditions
        text notes
        datetime created_at
        datetime updated_at
    }

    PURCHASE_ORDER_ITEM {
        int id PK
        int purchase_order_id FK
        int catalog_item_id FK
        string description
        decimal quantity
        decimal unit_price_net
        decimal subtotal_net
    }

    GOODS_RECEIPT {
        int id PK
        string code UK
        int purchase_order_id FK
        string dispatch_guide_number
        date receipt_date
        int received_by_id FK
        boolean technical_conformity
        text notes
        datetime created_at
    }

    THREE_WAY_MATCH {
        int id PK
        int purchase_order_id FK,UK
        int goods_receipt_id FK
        string dte_invoice_number
        string dte_invoice_rut
        date dte_invoice_date
        decimal dte_net_amount
        decimal dte_tax_amount
        decimal dte_total_amount
        decimal price_difference_clp
        decimal quantity_difference
        string match_status
        int matched_by_id FK
        datetime matched_at
        text resolution_notes
        datetime created_at
        datetime updated_at
    }

    %% Payroll App
    EMPLOYEE_PROFILE {
        int id PK
        int user_id FK,UK
        string rut UK
        string first_name
        string last_name
        string email
        string phone
        string position
        string department
        string contract_type
        string work_schedule
        date hire_date
        string afp
        decimal afp_rate
        string health_system
        string health_institution
        decimal health_plan_uf
        decimal health_rate
        boolean has_afc
        decimal base_salary_clp
        decimal colacion_clp
        decimal movilizacion_clp
        string bank_name
        string account_type
        string account_number
        boolean is_active
        datetime created_at
        datetime updated_at
    }

    SALARY_SLIP {
        int id PK
        uuid slip_uuid UK
        int employee_id FK
        int month
        int year
        date issue_date
        int days_worked
        decimal base_salary
        decimal overtime_hours_50
        decimal overtime_amount_50
        decimal legal_gratification
        decimal rd_bonus
        decimal other_taxable
        decimal total_taxable_income
        decimal allowance_lunch
        decimal allowance_commute
        decimal expense_reimbursements
        decimal total_non_taxable_income
        decimal total_gross_income
        decimal afp_deduction
        decimal health_deduction
        decimal afc_deduction
        decimal second_category_tax
        decimal other_deductions
        decimal total_deductions
        decimal net_salary
        decimal employer_sis
        decimal employer_mutual
        decimal employer_afc
        decimal total_company_cost
        string status
        string digital_signature_hash
        datetime signed_at
        text notes
        datetime created_at
        datetime updated_at
    }

    PAYROLL_CENTRALIZATION {
        int id PK
        int month
        int year
        date entry_date
        string glosa
        string account_code
        string account_name
        decimal total_taxable
        decimal total_non_taxable
        decimal total_employer_charges
        decimal total_net_payable
        decimal total_previred_payable
        decimal total_sii_payable
        decimal total_debit
        decimal total_credit
        boolean is_balanced
        string status
        datetime created_at
    }

    %% Relationships
    USER ||--o| USER_PROFILE : "has profile"
    USER ||--o{ PROJECT : "manages"
    USER ||--o{ EXPENSE : "registers"
    USER ||--o{ EXPENSE : "responsible for"
    USER ||--o{ EXPENSE_REPORT : "files"
    USER ||--o{ DOCUMENT : "uploads"
    USER ||--o{ EVALUATION_RUBRIC_7D : "evaluates"
    USER ||--o{ PURCHASE_REQUISITION : "requests"
    USER ||--o{ PURCHASE_ORDER : "issues"
    USER ||--o{ GOODS_RECEIPT : "receives"
    USER ||--o| EMPLOYEE_PROFILE : "associated with"

    PROJECT ||--o{ PROJECT_PHASE : "contains milestones"
    PROJECT ||--o{ PROJECT : "subprojects"
    PROJECT ||--o{ EXPENSE : "imputes"
    PROJECT ||--o{ EXPENSE_REPORT : "funds"
    PROJECT ||--o{ VEHICLE_LOG : "allocates"
    PROJECT ||--o{ PURCHASE_REQUISITION : "costs"
    PROJECT ||--o{ PURCHASE_ORDER : "charges"

    CATEGORY ||--o{ CATEGORY : "parent-child"
    CATEGORY ||--o{ PROJECT : "tags"
    CATEGORY ||--o{ EXPENSE : "classifies"
    CATEGORY ||--o{ ITEM_CATALOG : "groups"

    VENDOR ||--o{ EXPENSE : "issues invoices"
    VENDOR ||--o{ ITEM_CATALOG : "supplies"
    VENDOR ||--o{ PURCHASE_ORDER : "fulfills"

    EXPENSE_REPORT ||--o{ EXPENSE : "groups"

    EXPENSE ||--o{ DOCUMENT : "has evidences"
    EXPENSE ||--o| VEHICLE_LOG : "logs route"

    SPECIALIST_CANDIDATE ||--o{ EVALUATION_RUBRIC_7D : "evaluated by"

    PURCHASE_REQUISITION ||--o{ REQUISITION_ITEM : "contains items"
    PURCHASE_REQUISITION ||--o| PURCHASE_ORDER : "originates"

    ITEM_CATALOG ||--o{ REQUISITION_ITEM : "references"
    ITEM_CATALOG ||--o{ PURCHASE_ORDER_ITEM : "references"

    PURCHASE_ORDER ||--o{ PURCHASE_ORDER_ITEM : "contains items"
    PURCHASE_ORDER ||--o{ GOODS_RECEIPT : "received by"
    PURCHASE_ORDER ||--o| THREE_WAY_MATCH : "matched with"

    GOODS_RECEIPT ||--o{ THREE_WAY_MATCH : "verified in"

    EMPLOYEE_PROFILE ||--o{ SALARY_SLIP : "receives slip"
```

---

## 2. Diccionario de Datos Relacional

A continuación se detalla cada entidad con sus campos, tipos de datos físicos en PostgreSQL, restricciones de integridad, nulabilidad y reglas de negocio.

---

### 2.1 Módulo Gastos y Proyectos (`expenses`)

#### Modelo: `Project` (Tabla: `expenses_project`)
Representa los Centros de Costo y Proyectos de Ingeniería / I+D+i. Soporta jerarquía padre-hijo (Portafolio vs Proyecto).

| Campo | Tipo PostgreSQL | Clave / Restricción | Nulo | Default | Descripción de Negocio |
|---|---|---|---|---|---|
| `id` | `BIGINT` | PK, AUTO_INCREMENT | No | - | Identificador único del proyecto. |
| `code` | `VARCHAR(50)` | UNIQUE, NOT NULL | No | - | Código identificador (ej. `PRJ-2026-001`, `IDI-001`). |
| `name` | `VARCHAR(200)` | NOT NULL | No | - | Nombre descriptivo del proyecto o centro de costo. |
| `description` | `TEXT` | - | Sí | `''` | Alcance y descripción técnica de los entregables. |
| `manager_id` | `INTEGER` | FK -> `auth_user.id` | Sí | `NULL` | Director de proyecto o encargado responsable. |
| `parent_id` | `BIGINT` | FK -> `expenses_project.id` | Sí | `NULL` | Proyecto padre / portafolio superior jerárquico. |
| `assigned_budget_clp` | `NUMERIC(15,2)` | CHECK (>= 0) | No | `0.00` | Presupuesto total asignado en Pesos Chilenos. |
| `assigned_budget_usd` | `NUMERIC(15,2)` | CHECK (>= 0) | No | `0.00` | Presupuesto asignado en Dólares USD. |
| `actual_cost_clp` | `NUMERIC(15,2)` | - | No | `0.00` | Costo real acumulado devengado. |
| `total_income_clp` | `NUMERIC(15,2)` | - | No | `0.00` | Ingresos cobrados o facturados por el proyecto. |
| `payment_method` | `VARCHAR(150)` | - | No | `'Contrato por Fases'` | Modalidad de cobro y términos contractuales. |
| `type` | `VARCHAR(50)` | Choices: `COSTO_DIRECTO`, `GASTO_OPERACIONAL` | No | `'COSTO_DIRECTO'` | Tipo de imputación económica. |
| `status` | `VARCHAR(50)` | Choices: `BORRADOR`, `ACTIVO`, `PAUSADA`, `TERMINADO` | No | `'ACTIVO'` | Estado operacional del proyecto. |
| `category_id` | `BIGINT` | FK -> `expenses_category.id` | Sí | `NULL` | Categoría principal asociada. |
| `created_by_id` | `INTEGER` | FK -> `auth_user.id` | Sí | `NULL` | Usuario que registró el proyecto. |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | No | `NOW()` | Fecha y hora de creación. |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | No | `NOW()` | Fecha y hora de última modificación. |

---

#### Modelo: `ProjectPhase` (Tabla: `expenses_projectphase`)
Hitos de avance y fases de facturación/entregables de un proyecto.

| Campo | Tipo PostgreSQL | Clave / Restricción | Nulo | Default | Descripción de Negocio |
|---|---|---|---|---|---|
| `id` | `BIGINT` | PK, AUTO_INCREMENT | No | - | Identificador de la fase. |
| `project_id` | `BIGINT` | FK -> `expenses_project.id` | No | - | Proyecto al que pertenece la fase. |
| `phase_number` | `INTEGER` | NOT NULL | No | `1` | Número secuencial del hito (1, 2, 3...). |
| `name` | `VARCHAR(150)` | NOT NULL | No | - | Nombre del entregable / hito contractual. |
| `description` | `TEXT` | - | Sí | `''` | Descripción detallada de criterios de aceptación. |
| `planned_amount_clp` | `NUMERIC(15,2)` | NOT NULL | No | `0.00` | Monto presupuestado para el hito. |
| `income_amount_clp` | `NUMERIC(15,2)` | NOT NULL | No | `0.00` | Monto efectivamente cobrado al cliente. |
| `expense_amount_clp` | `NUMERIC(15,2)` | NOT NULL | No | `0.00` | Monto total gastado en la ejecución del hito. |
| `due_date` | `DATE` | - | Sí | `NULL` | Fecha estimada o contractual de finalización. |
| `is_completed` | `BOOLEAN` | NOT NULL | No | `False` | Indica si el hito fue cerrado con aprobación. |

---

#### Modelo: `Category` (Tabla: `expenses_category`)
Taxonomía contable CBS (Cost Breakdown Structure) con jerarquía padre-hijo.

| Campo | Tipo PostgreSQL | Clave / Restricción | Nulo | Default | Descripción de Negocio |
|---|---|---|---|---|---|
| `id` | `BIGINT` | PK, AUTO_INCREMENT | No | - | Identificador de categoría. |
| `code` | `VARCHAR(50)` | UNIQUE, NOT NULL | No | - | Código contable (ej. `3101` para Combustibles). |
| `name` | `VARCHAR(200)` | NOT NULL | No | - | Nombre de la categoría contable. |
| `description` | `TEXT` | - | Sí | `''` | Glosa explicativa de los gastos imputables. |
| `parent_id` | `BIGINT` | FK -> `expenses_category.id` | Sí | `NULL` | Categoría padre para agrupación contable. |

---

#### Modelo: `Vendor` (Tabla: `expenses_vendor`)
Directorio corporativo de proveedores homologados y prestadores de servicios.

| Campo | Tipo PostgreSQL | Clave / Restricción | Nulo | Default | Descripción de Negocio |
|---|---|---|---|---|---|
| `id` | `BIGINT` | PK, AUTO_INCREMENT | No | - | Identificador de proveedor. |
| `rut` | `VARCHAR(15)` | UNIQUE, NOT NULL | No | - | RUT tributario chileno (formato: `XX.XXX.XXX-X`). |
| `name` | `VARCHAR(200)` | NOT NULL | No | - | Razón social o nombre de fantasía. |
| `provider_type` | `VARCHAR(20)` | Choices: `BIENES`, `SERVICIOS`, `AMBOS` | No | `'BIENES'` | Clasificación económica del proveedor. |
| `business_line` | `VARCHAR(200)` | - | Sí | `NULL` | Giro comercial registrado ante el SII. |
| `bank` | `VARCHAR(100)` | - | Sí | `NULL` | Entidad bancaria para transferencias. |
| `account_type` | `VARCHAR(50)` | - | Sí | `NULL` | Tipo de cuenta (Corriente, Vista). |
| `account_number` | `VARCHAR(50)` | - | Sí | `NULL` | Número de cuenta para pagos masivos. |
| `email` | `VARCHAR(254)` | EmailField | Sí | `NULL` | Correo electrónico de facturación / cobranza. |
| `payment_terms` | `INTEGER` | NOT NULL | No | `30` | Días de crédito pactados para pago de facturas. |

---

#### Modelo: `ExpenseReport` (Tabla: `expenses_expensereport`)
Agrupador de rendiciones de gastos para comisiones de servicio o viajes a faena.

| Campo | Tipo PostgreSQL | Clave / Restricción | Nulo | Default | Descripción de Negocio |
|---|---|---|---|---|---|
| `id` | `BIGINT` | PK, AUTO_INCREMENT | No | - | Identificador de la rendición. |
| `report_code` | `VARCHAR(50)` | UNIQUE, NOT NULL | No | `'EXP-REP-001'` | Folio correlativo de la rendición. |
| `title` | `VARCHAR(250)` | NOT NULL | No | - | Título resumen de la comisión o faena. |
| `user_id` | `INTEGER` | FK -> `auth_user.id` | No | - | Colaborador responsable que rinde los fondos. |
| `project_id` | `BIGINT` | FK -> `expenses_project.id` | No | - | Proyecto o centro de costo al que se imputa. |
| `start_date` | `DATE` | NOT NULL | No | - | Fecha de inicio de la comisión. |
| `end_date` | `DATE` | NOT NULL | No | - | Fecha de término de la comisión. |
| `purpose` | `TEXT` | NOT NULL | No | - | Justificación operativa y objetivos cumplidos. |
| `status` | `VARCHAR(30)` | Choices: `BORRADOR`, `ENVIADO`, `APROBADO`, `REEMBOLSADO`, `OBSERVADO` | No | `'BORRADOR'` | Estado del ciclo de vida de la rendición. |
| `approved_by_id` | `INTEGER` | FK -> `auth_user.id` | Sí | `NULL` | Usuario administrador que autorizó el reembolso. |
| `approved_at` | `TIMESTAMPTZ` | - | Sí | `NULL` | Timestamp de aprobación. |

---

#### Modelo: `Expense` (Tabla: `expenses_expense`)
Entidad central de transacciones financieras y erogaciones. Posee auditoría inmutable vía `HistoricalRecords`.

| Campo | Tipo PostgreSQL | Clave / Restricción | Nulo | Default | Descripción de Negocio |
|---|---|---|---|---|---|
| `id` | `BIGINT` | PK, AUTO_INCREMENT | No | - | Identificador interno del gasto. |
| `expense_code` | `VARCHAR(50)` | UNIQUE, NOT NULL | No | `uuid4` | Código único de transacción financiera. |
| `report_id` | `BIGINT` | FK -> `expenses_expensereport.id` | Sí | `NULL` | Rendición agrupada a la que se asocia (opcional). |
| `project_id` | `BIGINT` | FK -> `expenses_project.id` | No | - | Proyecto o Centro de Costo imputado. |
| `category_id` | `BIGINT` | FK -> `expenses_category.id` | Sí | `NULL` | Clasificación contable del gasto. |
| `vendor_id` | `BIGINT` | FK -> `expenses_vendor.id` | Sí | `NULL` | Proveedor o emisor del documento tributario. |
| `document_number` | `VARCHAR(50)` | - | Sí | `NULL` | Número de folio de la boleta o factura. |
| `amount_clp` | `NUMERIC(15,2)` | CHECK (>= 0) | No | - | Monto neto en Pesos Chilenos. |
| `tax_type` | `VARCHAR(20)` | Choices: `EXENTO`, `IVA_19`, `HONORARIOS_13_75` | No | `'IVA_19'` | Régimen impositivo del documento. |
| `tax_amount_clp` | `NUMERIC(15,2)` | NOT NULL | No | `0.00` | Monto calculado de IVA o retención de honorarios. |
| `specific_tax_clp`| `NUMERIC(12,2)` | NOT NULL | No | `0.00` | Impuesto específico aplicable a combustibles. |
| `total_amount_clp`| `NUMERIC(15,2)` | NOT NULL | No | `0.00` | Monto total facturado (`neto + impuestos`). |
| `amount_usd` | `NUMERIC(15,2)` | NOT NULL | No | `0.00` | Equivalente en USD según tipo de cambio. |
| `currency` | `VARCHAR(10)` | Choices: `CLP`, `USD` | No | `'CLP'` | Moneda de emisión del documento. |
| `exchange_rate` | `NUMERIC(10,2)` | NOT NULL | No | `950.00` | Tasa de cambio aplicada para conversión. |
| `description` | `TEXT` | NOT NULL | No | - | Glosa detallada del gasto. |
| `date` | `DATE` | NOT NULL | No | - | Fecha de emisión del comprobante. |
| `region` | `VARCHAR(100)` | - | Sí | `NULL` | Región político-administrativa de Chile. |
| `comuna` | `VARCHAR(100)` | - | Sí | `NULL` | Comuna donde se realizó el gasto. |
| `vehicle_ownership`| `VARCHAR(50)`| Choices: `PROPIO`, `ARRENDADO`, `BUS`, `UBER_TAXI` | Sí | `NULL` | Modalidad de transporte / vehículo utilizado. |
| `is_reimbursement`| `BOOLEAN` | NOT NULL | No | `False` | Flag indicador de gasto por rendición de cuentas. |
| `approval_status` | `VARCHAR(50)` | Choices: `EN_REVISION_DOCUMENTAL`, `SOLICITADO_FINANZAS`, `LIBERADO_PAGADO`, `OBSERVADO_RECHAZADO` | No | `'EN_REVISION'` | Estado en el flujo de aprobación en 3 pasos. |
| `user_id` | `INTEGER` | FK -> `auth_user.id` | No | - | Usuario operador que digitó el gasto. |
| `responsible_person_id`| `INTEGER` | FK -> `auth_user.id` | Sí | `NULL` | Colaborador responsable de la rendición. |
| `elevated_by_id` | `INTEGER` | FK -> `auth_user.id` | Sí | `NULL` | Aprobador técnico que elevó a finanzas (Paso 2). |
| `paid_by_id` | `INTEGER` | FK -> `auth_user.id` | Sí | `NULL` | Pagador de tesorería que liberó el pago (Paso 3). |
| `paid_at` | `TIMESTAMPTZ` | - | Sí | `NULL` | Fecha y hora efectiva del pago. |
| `rejection_reason`| `TEXT` | - | Sí | `NULL` | Motivo de rechazo u observación de auditoría. |

---

#### Modelo: `Document` (Tabla: `expenses_document`)
Almacena las evidencias documentales digitales (PDFs, imágenes de facturas, recibos) asociadas a una erogación.

| Campo | Tipo PostgreSQL | Clave / Restricción | Nulo | Default | Descripción de Negocio |
|---|---|---|---|---|---|
| `id` | `BIGINT` | PK, AUTO_INCREMENT | No | - | Identificador de evidencia. |
| `expense_id` | `BIGINT` | FK -> `expenses_expense.id` (ON DELETE CASCADE) | No | - | Gasto financiero asociado. |
| `file` | `VARCHAR(100)` | NOT NULL | No | - | Ruta de almacenamiento (`evidences/{code}/{uuid}.ext`). |
| `file_type` | `VARCHAR(50)` | - | Sí | `''` | MIME Type (ej. `application/pdf`, `image/png`). |
| `title` | `VARCHAR(200)` | - | Sí | `''` | Título legible de la evidencia para el visor modal. |
| `uploaded_at` | `TIMESTAMPTZ` | NOT NULL | No | `NOW()` | Fecha y hora de carga. |
| `uploaded_by_id` | `INTEGER` | FK -> `auth_user.id` | Sí | `NULL` | Usuario que adjuntó el documento. |

---

#### Modelo: `VehicleLog` (Tabla: `expenses_vehiclelog`)
Bitácora de trayectos, odómetros y consumos de combustible asociados a erogaciones de faena.

| Campo | Tipo PostgreSQL | Clave / Restricción | Nulo | Default | Descripción de Negocio |
|---|---|---|---|---|---|
| `id` | `BIGINT` | PK, AUTO_INCREMENT | No | - | Identificador de la bitácora. |
| `expense_id` | `BIGINT` | FK, UNIQUE -> `expenses_expense.id` | Sí | `NULL` | Gasto de combustible asociado (1 a 1). |
| `project_id` | `BIGINT` | FK -> `expenses_project.id` | No | - | Proyecto imputado para el control de kilometraje. |
| `license_plate` | `VARCHAR(20)` | NOT NULL | No | - | Patente del vehículo (formato chileno `XXXX-00`). |
| `driver_name` | `VARCHAR(150)` | NOT NULL | No | - | Nombre completo del chofer o conductor asignado. |
| `driver_rut` | `VARCHAR(20)` | - | Sí | `''` | RUT del conductor para control de faena. |
| `odometer_start` | `NUMERIC(10,1)` | NOT NULL | No | `0.0` | Kilometraje inicial del odómetro. |
| `odometer_end` | `NUMERIC(10,1)` | NOT NULL | No | `0.0` | Kilometraje final del odómetro. |
| `km_traveled` | `NUMERIC(10,1)` | NOT NULL | No | `0.0` | Kilómetros recorridos (`end - start`). |
| `fuel_type` | `VARCHAR(50)` | - | Sí | `'Diésel'` | Tipo de combustible (Diésel, 93, 95, 97). |
| `fuel_liters` | `NUMERIC(8,2)` | - | Sí | `0.00` | Cantidad de litros cargados en la estación. |
| `route_origin` | `VARCHAR(150)` | NOT NULL | No | `'Oficina / Base'` | Lugar de origen del trayecto. |
| `route_destination`| `VARCHAR(150)` | NOT NULL | No | - | Lugar de destino del trayecto. |
| `log_date` | `DATE` | NOT NULL | No | - | Fecha de realización del viaje. |
| `notes` | `TEXT` | - | Sí | `''` | Novedades en ruta o faena. |

---

### 2.2 Módulo Talento y Cartera de Especialistas (`talent`)

#### Modelo: `SpecialistCandidate` (Tabla: `talent_specialistcandidate`)
Ficha curricular y técnica de los especialistas activos calificados para proyectos I+D+i.

| Campo | Tipo PostgreSQL | Clave / Restricción | Nulo | Default | Descripción de Negocio |
|---|---|---|---|---|---|
| `id` | `BIGINT` | PK, AUTO_INCREMENT | No | - | Identificador del especialista. |
| `rut` | `VARCHAR(20)` | UNIQUE, NOT NULL | No | - | RUT único con guión y dígito verificador. |
| `first_name` | `VARCHAR(100)` | NOT NULL | No | - | Nombres del profesional. |
| `last_name` | `VARCHAR(100)` | NOT NULL | No | - | Apellidos del profesional. |
| `email` | `VARCHAR(254)` | EmailField, NOT NULL | No | - | Correo electrónico de contacto. |
| `phone` | `VARCHAR(30)` | - | Sí | `''` | Teléfono / WhatsApp. |
| `region` | `VARCHAR(100)` | - | Sí | `NULL` | Región de residencia en Chile. |
| `city` | `VARCHAR(100)` | - | Sí | `'Santiago'` | Comuna o ciudad de residencia. |
| `category_code` | `VARCHAR(10)` | Choices: `'1'` a `'9'` | No | - | Partida oficial de la taxonomía técnica (1 a 9). |
| `subcategory_title`| `VARCHAR(150)` | - | Sí | `NULL` | Subcategoría de especialización. |
| `specialty_title` | `VARCHAR(200)` | NOT NULL | No | - | Título exacto de la especialidad técnica. |
| `seniority` | `VARCHAR(30)` | Choices: `JUNIOR`, `SEMI_SENIOR`, `SENIOR`, `LEAD_SPECIALIST` | No | `'SEMI_SENIOR'` | Nivel de experiencia profesional. |
| `trl_level` | `INTEGER` | Choices: `1` a `9` | No | `6` | Nivel de madurez tecnológica dominado (TRL 1-9). |
| `portfolio_url` | `VARCHAR(200)` | URLField | Sí | `''` | Enlace a sitio web o portafolio personal. |
| `github_url` | `VARCHAR(200)` | URLField | Sí | `''` | Repositorio GitHub de proyectos técnicos. |
| `linkedin_url` | `VARCHAR(200)` | URLField | Sí | `''` | Perfil público de LinkedIn. |
| `hourly_rate_clp`| `NUMERIC(10,2)` | - | Sí | `NULL` | Tarifa por hora pactada en CLP. |
| `monthly_salary_target_clp`| `NUMERIC(12,2)` | - | Sí | `NULL` | Pretensión salarial mensual líquida. |
| `availability` | `VARCHAR(30)` | Choices: Inmediata, 15 días, Por Proyecto | No | `'INMEDIATA_FULL_TIME'` | Disponibilidad para inicio de faenas. |
| `audited_evidence`| `JSONB` | NOT NULL | No | `{}` | Metadatos y hashes de certificaciones auditadas. |
| `technical_skills_matrix`| `JSONB` | NOT NULL | No | `[]` | Lista de tecnologías y herramientas dominadas. |
| `status` | `VARCHAR(30)` | Choices: `POSTULANTE`, `EN_EVALUACION`, `APROBADO_CARTERA`, `EN_RESERVA`, `DESCARTADO` | No | `'POSTULANTE'` | Estado en el flujo de reclutamiento y cartera. |
| `summary` | `TEXT` | - | Sí | `''` | Resumen ejecutivo del perfil. |

---

#### Modelo: `EvaluationRubric7D` (Tabla: `talent_evaluationrubric7d`)
Evaluación multidimensional de especialistas con criterio Knockout y vigencia temporal.

| Campo | Tipo PostgreSQL | Clave / Restricción | Nulo | Default | Ponderación / Regla de Negocio |
|---|---|---|---|---|---|
| `id` | `BIGINT` | PK, AUTO_INCREMENT | No | - | Identificador de la evaluación. |
| `candidate_id` | `BIGINT` | FK -> `talent_specialistcandidate.id` | No | - | Especialista evaluado. |
| `evaluator_id` | `INTEGER` | FK -> `auth_user.id` | Sí | `NULL` | Evaluador líder que emite el informe. |
| `evaluation_date` | `DATE` | NOT NULL | No | `CURRENT_DATE`| Fecha de rendición de la evaluación. |
| `dim_case_study` | `NUMERIC(5,2)` | CHECK (0 - 100) | No | - | **25%** - Caso Práctico (**Knockout si < 70 puntos**). |
| `dim_portfolio` | `NUMERIC(5,2)` | CHECK (0 - 100) | No | - | **15%** - Portafolio y proyectos verificables. |
| `dim_tech_specific`| `NUMERIC(5,2)` | CHECK (0 - 100) | No | - | **15%** - Competencias técnicas específicas del área. |
| `dim_cardinal_skills`| `NUMERIC(5,2)` | CHECK (0 - 100) | No | - | **15%** - Habilidades cardinales y trabajo en equipo. |
| `dim_experience` | `NUMERIC(5,2)` | CHECK (0 - 100) | No | - | **10%** - Experiencia en faena e industria real. |
| `dim_principles_safety`| `NUMERIC(5,2)` | CHECK (0 - 100) | No | - | **10%** - Alineación con normativas y seguridad EFINTEL. |
| `dim_innovation_rndi`| `NUMERIC(5,2)` | CHECK (0 - 100) | No | - | **10%** - Capacidad demostrada de innovación e I+D+i. |
| `is_knockout` | `BOOLEAN` | NOT NULL | No | `False` | `True` si la prueba técnica no alcanzó los 70 pts. |
| `total_weighted_score`| `NUMERIC(5,2)`| CHECK (0 - 100) | No | - | Puntaje final ponderado sobre 100. |
| `result_status` | `VARCHAR(30)` | Choices: `CandidateStatusEnum` | No | - | Dictamen (`APROBADO_CARTERA`, `DESCARTADO`). |
| `valid_until` | `DATE` | NOT NULL | No | - | Vigencia de la calificación (12 meses continuos). |
| `feedback` | `TEXT` | - | Sí | `''` | Retroalimentación técnica y oportunidades de mejora. |

---

### 2.3 Módulo Abastecimiento y Compras (`procurement`)

#### Modelo: `ItemCatalog` (Tabla: `procurement_itemcatalog`)
Catálogo maestro de bienes, servicios e insumos recurrentes.

| Campo | Tipo PostgreSQL | Clave / Restricción | Nulo | Default | Descripción de Negocio |
|---|---|---|---|---|---|
| `id` | `BIGINT` | PK, AUTO_INCREMENT | No | - | Identificador de ítem. |
| `code` | `VARCHAR(50)` | UNIQUE, NOT NULL | No | - | Código estandarizado (ej. `CAT-VEH-01`, `CAT-SFT-09`). |
| `name` | `VARCHAR(200)` | NOT NULL | No | - | Denominación del bien o servicio. |
| `category_id` | `BIGINT` | FK -> `expenses_category.id` | Sí | `NULL` | Clasificación contable presupuestaria. |
| `unit` | `VARCHAR(20)` | Choices: `UN`, `MES`, `DIA`, `HORA`, `LITRO`, `GLB`, `LIC` | No | `'UN'` | Unidad de medida para requisiciones y OC. |
| `reference_price_clp`| `NUMERIC(12,2)` | NOT NULL | No | - | Precio referencial neto sin IVA en CLP. |
| `reference_price_usd`| `NUMERIC(10,2)` | NOT NULL | No | `0.00` | Precio referencial en USD. |
| `sla_days` | `INTEGER` | NOT NULL | No | `3` | Días promedio de entrega comprometidos por proveedor. |
| `preferred_vendor_id`| `BIGINT` | FK -> `expenses_vendor.id` | Sí | `NULL` | Proveedor homologado por defecto. |
| `specifications` | `TEXT` | - | Sí | `''` | Ficha técnica y requisitos mínimos de calidad. |
| `is_active` | `BOOLEAN` | NOT NULL | No | `True` | Disponibilidad del ítem para nuevas compras. |

---

#### Modelo: `PurchaseRequisition` (Tabla: `procurement_purchaserequisition`)
Requisición interna de adquisición emitida por jefes de faena o directores de proyecto.

| Campo | Tipo PostgreSQL | Clave / Restricción | Nulo | Default | Descripción de Negocio |
|---|---|---|---|---|---|
| `id` | `BIGINT` | PK, AUTO_INCREMENT | No | - | Identificador de la requisición. |
| `code` | `VARCHAR(50)` | UNIQUE, NOT NULL | No | `'REQ-2026-0001'` | Folio correlativo de la requisición. |
| `requester_id` | `INTEGER` | FK -> `auth_user.id` | No | - | Colaborador que formula la solicitud. |
| `project_id` | `BIGINT` | FK -> `expenses_project.id` | No | - | Proyecto o Centro de Costo que financia. |
| `purpose` | `TEXT` | NOT NULL | No | - | Justificación de compra y destino en faena. |
| `priority` | `VARCHAR(30)` | Choices: `BAJA`, `MEDIA`, `ALTA`, `CRITICA` | No | `'MEDIA'` | Nivel de urgencia operacional. |
| `status` | `VARCHAR(30)` | Choices: `BORRADOR`, `SOLICITADA`, `APROBADA_TECNICA`, `APROBADA_FINANZAS`, `RECHAZADA`, `CONVERTIDA_OC` | No | `'BORRADOR'` | Estado en el flujo de aprobación. |
| `required_date` | `DATE` | NOT NULL | No | - | Fecha requerida de disponibilidad en terreno. |
| `approved_by_id` | `INTEGER` | FK -> `auth_user.id` | Sí | `NULL` | Administrador que aprueba técnicamente. |
| `total_estimated_clp`| `NUMERIC(15,2)` | NOT NULL | No | `0.00` | Presupuesto total estimado neto. |

---

#### Modelo: `PurchaseOrder` (Tabla: `procurement_purchaseorder`)
Orden de Compra mercantil oficial emitida a proveedores. Auditoría vía `HistoricalRecords`.

| Campo | Tipo PostgreSQL | Clave / Restricción | Nulo | Default | Descripción de Negocio |
|---|---|---|---|---|---|
| `id` | `BIGINT` | PK, AUTO_INCREMENT | No | - | Identificador de la Orden de Compra. |
| `code` | `VARCHAR(50)` | UNIQUE, NOT NULL | No | `'OC-2026-0001'` | Correlativo tributario de la OC. |
| `requisition_id` | `BIGINT` | FK -> `procurement_purchaserequisition.id` | Sí | `NULL` | Requisición de origen que motivó la OC. |
| `vendor_id` | `BIGINT` | FK -> `expenses_vendor.id` | No | - | Proveedor contratado. |
| `project_id` | `BIGINT` | FK -> `expenses_project.id` | No | - | Proyecto que asume el costo financiero. |
| `issuer_id` | `INTEGER` | FK -> `auth_user.id` | No | - | Usuario de adquisiciones que emitió la orden. |
| `issue_date` | `DATE` | NOT NULL | No | - | Fecha de formalización de la OC. |
| `expected_delivery_date`| `DATE` | - | Sí | `NULL` | Fecha prometida de recepción en faena. |
| `payment_terms` | `VARCHAR(100)` | NOT NULL | No | `'30 Días'` | Condiciones de crédito acordadas. |
| `delivery_address`| `VARCHAR(255)` | NOT NULL | No | - | Dirección física o faena de entrega. |
| `net_amount_clp` | `NUMERIC(15,2)` | NOT NULL | No | `0.00` | Sumatoria neta de las líneas de compra. |
| `tax_rate` | `NUMERIC(5,2)` | NOT NULL | No | `19.00` | Tasa de IVA legal (19%). |
| `tax_amount_clp` | `NUMERIC(15,2)` | NOT NULL | No | `0.00` | Impuesto al valor agregado calculado. |
| `total_amount_clp`| `NUMERIC(15,2)`| NOT NULL | No | `0.00` | Monto bruto final exigible (`Neto + IVA`). |
| `status` | `VARCHAR(30)` | Choices: `EMITIDA`, `ENVIADA_PROVEEDOR`, `RECEPCION_PARCIAL`, `RECEPCION_TOTAL`, `CONCILIADA_MATCH`, `CANCELADA` | No | `'EMITIDA'` | Estado de ejecución y despacho de la OC. |

---

#### Modelo: `ThreeWayMatch` (Tabla: `procurement_threewaymatch`)
Auditoría y conciliación de tolerancia 0% entre Orden de Compra, Guía de Despacho y Factura DTE 33.

| Campo | Tipo PostgreSQL | Clave / Restricción | Nulo | Default | Regla de Negocio / Tolerancia |
|---|---|---|---|---|---|
| `id` | `BIGINT` | PK, AUTO_INCREMENT | No | - | Identificador de conciliación. |
| `purchase_order_id`| `BIGINT` | FK, UNIQUE -> `procurement_purchaseorder.id` | No | - | Orden de compra que se audita (1 a 1). |
| `goods_receipt_id` | `BIGINT` | FK -> `procurement_goodsreceipt.id` | Sí | `NULL` | Acta física de recepción conforme. |
| `dte_invoice_number`| `VARCHAR(50)`| NOT NULL | No | - | Folio de la Factura Electrónica DTE 33. |
| `dte_invoice_rut` | `VARCHAR(20)` | NOT NULL | No | - | RUT emisor registrado en el SII. |
| `dte_net_amount` | `NUMERIC(15,2)`| NOT NULL | No | - | Monto neto consignado en la factura. |
| `dte_total_amount`| `NUMERIC(15,2)`| NOT NULL | No | - | Monto total facturado. |
| `price_difference_clp`| `NUMERIC(12,2)`| NOT NULL | No | `0.00` | Discrepancia neta (`|OC - Factura|`). **Tolerancia: 0%**. |
| `quantity_difference`| `NUMERIC(10,2)`| NOT NULL | No | `0.00` | Discrepancia física (`|OC - Guía|`). **Tolerancia: 0%**. |
| `match_status` | `VARCHAR(30)` | Choices: `MATCH_PERFECTO`, `DISCREPANCIA_PRECIO`, `DISCREPANCIA_CANTIDAD`, `PENDIENTE_RECEPCION`, `RECHAZADO` | No | `'PENDIENTE'` | Veredicto: solo `MATCH_PERFECTO` autoriza el pago. |
| `matched_by_id` | `INTEGER` | FK -> `auth_user.id` | Sí | `NULL` | Auditor de control de gestión responsable. |
| `matched_at` | `TIMESTAMPTZ` | - | Sí | `NULL` | Timestamp exacto de conciliación. |

---

### 2.4 Módulo Remuneraciones y Nómina (`payroll`)

#### Modelo: `EmployeeProfile` (Tabla: `payroll_employeeprofile`)
Ficha del trabajador ajustada a la legislación chilena (Ley 21.561 de 40 horas).

| Campo | Tipo PostgreSQL | Clave / Restricción | Nulo | Default | Descripción de Negocio |
|---|---|---|---|---|---|
| `id` | `BIGINT` | PK, AUTO_INCREMENT | No | - | Identificador de colaborador. |
| `user_id` | `INTEGER` | FK, UNIQUE -> `auth_user.id` | Sí | `NULL` | Usuario para acceso a portal de autoservicio. |
| `rut` | `VARCHAR(20)` | UNIQUE, NOT NULL | No | - | RUT de identidad del trabajador. |
| `first_name` | `VARCHAR(100)` | NOT NULL | No | - | Nombres legales del colaborador. |
| `last_name` | `VARCHAR(100)` | NOT NULL | No | - | Apellidos legales del colaborador. |
| `email` | `VARCHAR(254)` | EmailField | No | - | Correo electrónico personal/corporativo. |
| `position` | `VARCHAR(150)` | NOT NULL | No | `'Ingeniero'` | Cargo en el organigrama. |
| `department` | `VARCHAR(100)` | NOT NULL | No | `'I+D+i'` | Área o departamento funcional. |
| `work_schedule` | `VARCHAR(50)` | Choices: `40H_LEY_21561`, `44H`, `45H`, `PART_TIME`, `ART_22` | No | `'40H_LEY_21561'` | Régimen de jornada semanal legal. |
| `afp` | `VARCHAR(50)` | Choices: `HABITAT`, `CUPRUM`, `MODELO`, `PLANVITAL`, `PROVIDA`, `CAPITAL`, `UNO` | No | `'MODELO'` | Administradora de Fondos de Pensiones. |
| `afp_rate` | `NUMERIC(5,2)` | NOT NULL | No | `10.58` | Tasa de cotización previsional vigente. |
| `health_system` | `VARCHAR(50)` | Choices: `FONASA`, `ISAPRE` | No | `'FONASA'` | Régimen previsional de salud. |
| `health_plan_uf` | `NUMERIC(6,4)` | - | No | `0.0000` | Cotización adicional pactada en UF (Isapre). |
| `base_salary_clp`| `NUMERIC(12,2)` | NOT NULL | No | `1500000.00`| Sueldo base pactado en contrato de trabajo. |
| `colacion_clp` | `NUMERIC(10,2)` | NOT NULL | No | `65000.00` | Asignación de colación (no imponible). |
| `movilizacion_clp`| `NUMERIC(10,2)`| NOT NULL | No | `65000.00` | Asignación de locomoción (no imponible). |

---

#### Modelo: `SalarySlip` (Tabla: `payroll_salaryslip`)
Liquidación mensual analítica de haberes y descuentos con firma digital (SHA-256).

| Campo | Tipo PostgreSQL | Clave / Restricción | Nulo | Default | Fórmula / Regla Contable |
|---|---|---|---|---|---|
| `id` | `BIGINT` | PK, AUTO_INCREMENT | No | - | Identificador de la liquidación. |
| `slip_uuid` | `UUID` | UNIQUE, NOT NULL | No | `uuid4` | Token criptográfico de verificación pública. |
| `employee_id` | `BIGINT` | FK -> `payroll_employeeprofile.id` | No | - | Colaborador al que se le liquida el sueldo. |
| `month` | `INTEGER` | CHECK (1-12) | No | - | Mes del período liquidado. |
| `year` | `INTEGER` | NOT NULL | No | - | Año contable (ej. 2026). |
| `days_worked` | `INTEGER` | NOT NULL | No | `30` | Días base trabajados en el mes. |
| `total_taxable_income`| `NUMERIC(12,2)`| NOT NULL | No | - | Sueldo Base + Horas Extras + Gratificación Art. 50 + Bonos. |
| `total_non_taxable_income`| `NUMERIC(10,2)`| NOT NULL | No | - | Colación + Movilización + Reembolsos Terreno. |
| `total_gross_income`| `NUMERIC(12,2)`| NOT NULL | No | - | Total Bruto (`Imponible + No Imponible`). |
| `afp_deduction` | `NUMERIC(10,2)`| NOT NULL | No | - | Cotización AFP (`Imponible * afp_rate%`). |
| `health_deduction`| `NUMERIC(10,2)`| NOT NULL | No | - | Cotización Salud (FONASA 7% o Plan Isapre). |
| `afc_deduction` | `NUMERIC(10,2)`| NOT NULL | No | `0.00` | Seguro Cesantía Trabajador (0.6% Indefinido). |
| `second_category_tax`| `NUMERIC(10,2)`| NOT NULL | No | `0.00` | Impuesto Único de 2da Categoría (Escala Progresiva SII). |
| `total_deductions`| `NUMERIC(12,2)`| NOT NULL | No | - | Suma de retenciones legales previsionales y fiscales. |
| `net_salary` | `NUMERIC(12,2)`| NOT NULL | No | - | **Sueldo Líquido a Transferir** (`Bruto - Descuentos`). |
| `employer_sis` | `NUMERIC(10,2)`| NOT NULL | No | `0.00` | Aporte Patronal SIS (1.49% cargo empleador). |
| `employer_mutual` | `NUMERIC(10,2)`| NOT NULL | No | `0.00` | Aporte Mutualidad de Seguridad / ACHS (0.93%). |
| `employer_afc` | `NUMERIC(10,2)`| NOT NULL | No | `0.00` | Aporte Seguro Cesantía Patronal (2.4% Indefinido). |
| `total_company_cost`| `NUMERIC(12,2)`| NOT NULL | No | - | **Costo Total Empresa** (`Bruto + Aportes Patronales`). |
| `digital_signature_hash`| `VARCHAR(128)`| - | Sí | `''` | Hash SHA-256 de firma electrónica del trabajador. |

---

#### Modelo: `PayrollCentralizationEntry` (Tabla: `payroll_payrollcentralizationentry`)
Asiento contable consolidado mensual para imputación al Libro Diario (Cuenta 5101).

| Campo | Tipo PostgreSQL | Clave / Restricción | Nulo | Default | Regla Contable |
|---|---|---|---|---|---|
| `id` | `BIGINT` | PK, AUTO_INCREMENT | No | - | Identificador del asiento. |
| `month` | `INTEGER` | NOT NULL | No | - | Mes del ejercicio contable. |
| `year` | `INTEGER` | NOT NULL | No | - | Año del ejercicio contable. |
| `account_code` | `VARCHAR(50)` | NOT NULL | No | `'5101'` | Cuenta contable Débito: Remuneraciones y Cargas I+D+i. |
| `total_debit` | `NUMERIC(15,2)`| NOT NULL | No | `0.00` | Total Debe: Total Haberes + Aportes Patronales. |
| `total_credit` | `NUMERIC(15,2)`| NOT NULL | No | `0.00` | Total Haber: Líquidos + Previred + Retenciones SII. |
| `is_balanced` | `BOOLEAN` | CHECK (True) | No | `True` | **Validación Crítica**: `total_debit == total_credit`. |
| `status` | `VARCHAR(30)` | Choices: `CONTABILIZADO` | No | `'CONTABILIZADO'` | Estado del asiento en el sistema contable general. |
