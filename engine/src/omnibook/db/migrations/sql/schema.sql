-- Apply through Alembic with the schema-owner connection.

SET LOCAL ROLE omnibook_owner;

CREATE SCHEMA omnibook AUTHORIZATION omnibook_owner;

REVOKE ALL ON SCHEMA omnibook FROM PUBLIC;

CREATE SEQUENCE omnibook.appointmentlogs_id_seq;

CREATE SEQUENCE omnibook.appointments_id_seq;

CREATE SEQUENCE omnibook.bookingresources_id_seq;

CREATE SEQUENCE omnibook.customeraddresses_id_seq;

CREATE SEQUENCE omnibook.customerphones_id_seq;

CREATE SEQUENCE omnibook.customers_id_seq;

CREATE SEQUENCE omnibook.fieldpolicies_id_seq;

CREATE SEQUENCE omnibook.formschemas_id_seq;

CREATE SEQUENCE omnibook.providerphones_id_seq;

CREATE SEQUENCE omnibook.resourceservices_id_seq;

CREATE SEQUENCE omnibook.roles_id_seq;

CREATE SEQUENCE omnibook.schedulebreaks_id_seq;

CREATE SEQUENCE omnibook.scheduleexceptions_id_seq;

CREATE SEQUENCE omnibook.servicecategories_id_seq;

CREATE SEQUENCE omnibook.services_id_seq;

CREATE SEQUENCE omnibook.tenantmemberships_id_seq;

CREATE SEQUENCE omnibook.tenants_id_seq;

CREATE SEQUENCE omnibook.users_id_seq;

CREATE SEQUENCE omnibook.weeklyschedules_id_seq;

CREATE TABLE omnibook."AppointmentLogs" (
	tenant_id BIGINT NOT NULL,
	id BIGINT DEFAULT nextval('omnibook.appointmentlogs_id_seq') NOT NULL,
	appointment_id BIGINT NOT NULL,
	sequence_no BIGINT NOT NULL,
	changed_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	from_status TEXT,
	to_status TEXT NOT NULL,
	actor_kind TEXT NOT NULL,
	actor_user_id BIGINT,
	reason TEXT,
	PRIMARY KEY (tenant_id, id),
	CONSTRAINT uq_appointmentlogs_1 UNIQUE (tenant_id, appointment_id, sequence_no),
	CONSTRAINT ck_appointmentlogs_1 CHECK (actor_kind IN ('HUMAN', 'SYSTEM')),
	CONSTRAINT ck_appointmentlogs_2 CHECK ((actor_kind = 'HUMAN' AND actor_user_id IS NOT NULL) OR (actor_kind = 'SYSTEM' AND actor_user_id IS NULL)),
	CONSTRAINT ck_appointmentlogs_3 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_appointmentlogs_4 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_appointmentlogs_5 CHECK (appointment_id IS NULL OR appointment_id > 0),
	CONSTRAINT ck_appointmentlogs_6 CHECK (actor_user_id IS NULL OR actor_user_id > 0),
	CONSTRAINT ck_appointmentlogs_7 CHECK (to_status IN ('PENDING', 'CONFIRMED', 'COMPLETED', 'NO_SHOW', 'CANCELLED_BY_CUSTOMER', 'CANCELLED_BY_PROVIDER')),
	CONSTRAINT ck_appointmentlogs_8 CHECK (from_status IS NULL OR from_status IN ('PENDING', 'CONFIRMED', 'COMPLETED', 'NO_SHOW', 'CANCELLED_BY_CUSTOMER', 'CANCELLED_BY_PROVIDER')),
	CONSTRAINT ck_appointmentlogs_9 CHECK (sequence_no > 0),
	CONSTRAINT ck_appointmentlogs_10 CHECK (isfinite(changed_at)),
	CONSTRAINT ck_appointmentlogs_11 CHECK (from_status IS NULL OR (length(btrim(from_status)) > 0 AND length(from_status) <= 2048)),
	CONSTRAINT ck_appointmentlogs_12 CHECK (to_status IS NULL OR (length(btrim(to_status)) > 0 AND length(to_status) <= 2048)),
	CONSTRAINT ck_appointmentlogs_13 CHECK (actor_kind IS NULL OR (length(btrim(actor_kind)) > 0 AND length(actor_kind) <= 2048)),
	CONSTRAINT ck_appointmentlogs_14 CHECK (reason IS NULL OR (length(btrim(reason)) > 0 AND length(reason) <= 2048))
);

CREATE TABLE omnibook."Appointments" (
	tenant_id BIGINT NOT NULL,
	id BIGINT DEFAULT nextval('omnibook.appointments_id_seq') NOT NULL,
	tracking_code TEXT NOT NULL,
	customer_id BIGINT NOT NULL,
	resource_service_id BIGINT NOT NULL,
	start_at TIMESTAMP WITH TIME ZONE NOT NULL,
	duration_at_booking BIGINT NOT NULL,
	buffer_at_booking BIGINT NOT NULL,
	amount_at_booking NUMERIC(18, 2) NOT NULL,
	currency TEXT NOT NULL,
	status TEXT DEFAULT 'PENDING' NOT NULL,
	form_schema_id BIGINT,
	custom_intake_data JSONB DEFAULT '{}'::jsonb NOT NULL,
	replaces_appointment_id BIGINT,
	PRIMARY KEY (tenant_id, id),
	CONSTRAINT uq_appointments_1 UNIQUE (tenant_id, tracking_code),
	CONSTRAINT uq_appointments_2 UNIQUE (tenant_id, replaces_appointment_id),
	CONSTRAINT ck_appointments_1 CHECK (duration_at_booking > 0),
	CONSTRAINT ck_appointments_2 CHECK (buffer_at_booking >= 0),
	CONSTRAINT ck_appointments_3 CHECK (amount_at_booking >= 0),
	CONSTRAINT ck_appointments_4 CHECK (status IN ('PENDING', 'CONFIRMED', 'COMPLETED', 'NO_SHOW', 'CANCELLED_BY_CUSTOMER', 'CANCELLED_BY_PROVIDER')),
	CONSTRAINT ck_appointments_5 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_appointments_6 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_appointments_7 CHECK (customer_id IS NULL OR customer_id > 0),
	CONSTRAINT ck_appointments_8 CHECK (resource_service_id IS NULL OR resource_service_id > 0),
	CONSTRAINT ck_appointments_9 CHECK (form_schema_id IS NULL OR form_schema_id > 0),
	CONSTRAINT ck_appointments_10 CHECK (replaces_appointment_id IS NULL OR replaces_appointment_id != id),
	CONSTRAINT ck_appointments_11 CHECK (amount_at_booking NOT IN ('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)),
	CONSTRAINT ck_appointments_12 CHECK (currency ~ '^[A-Z]{3}$'),
	CONSTRAINT ck_appointments_13 CHECK (tracking_code IS NULL OR (length(btrim(tracking_code)) > 0 AND length(tracking_code) <= 2048)),
	CONSTRAINT ck_appointments_14 CHECK (isfinite(start_at)),
	CONSTRAINT ck_appointments_15 CHECK (currency IS NULL OR (length(btrim(currency)) > 0 AND length(currency) <= 2048)),
	CONSTRAINT ck_appointments_16 CHECK (status IS NULL OR (length(btrim(status)) > 0 AND length(status) <= 2048)),
	CONSTRAINT ck_appointments_17 CHECK (jsonb_typeof(custom_intake_data) = 'object' AND octet_length(custom_intake_data::text) <= 262144),
	CONSTRAINT ck_appointments_18 CHECK (duration_at_booking + buffer_at_booking <= 10080)
);

CREATE TABLE omnibook."BookingResources" (
	tenant_id BIGINT NOT NULL,
	id BIGINT DEFAULT nextval('omnibook.bookingresources_id_seq') NOT NULL,
	name TEXT NOT NULL,
	kind TEXT NOT NULL,
	status TEXT DEFAULT 'ACTIVE' NOT NULL,
	PRIMARY KEY (tenant_id, id),
	CONSTRAINT ck_bookingresources_1 CHECK (kind IN ('STAFF', 'BUSINESS_CALENDAR')),
	CONSTRAINT ck_bookingresources_2 CHECK (status IN ('ACTIVE', 'INACTIVE')),
	CONSTRAINT ck_bookingresources_3 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_bookingresources_4 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_bookingresources_5 CHECK (name IS NULL OR (length(btrim(name)) > 0 AND length(name) <= 2048)),
	CONSTRAINT ck_bookingresources_6 CHECK (kind IS NULL OR (length(btrim(kind)) > 0 AND length(kind) <= 2048)),
	CONSTRAINT ck_bookingresources_7 CHECK (status IS NULL OR (length(btrim(status)) > 0 AND length(status) <= 2048))
);

CREATE TABLE omnibook."CustomerAddresses" (
	tenant_id BIGINT NOT NULL,
	id BIGINT DEFAULT nextval('omnibook.customeraddresses_id_seq') NOT NULL,
	customer_id BIGINT NOT NULL,
	province TEXT,
	city TEXT,
	street TEXT,
	building_number TEXT,
	postal_code TEXT,
	PRIMARY KEY (tenant_id, id),
	CONSTRAINT ck_customeraddresses_1 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_customeraddresses_2 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_customeraddresses_3 CHECK (customer_id IS NULL OR customer_id > 0),
	CONSTRAINT ck_customeraddresses_4 CHECK (province IS NULL OR (length(btrim(province)) > 0 AND length(province) <= 2048)),
	CONSTRAINT ck_customeraddresses_5 CHECK (city IS NULL OR (length(btrim(city)) > 0 AND length(city) <= 2048)),
	CONSTRAINT ck_customeraddresses_6 CHECK (street IS NULL OR (length(btrim(street)) > 0 AND length(street) <= 2048)),
	CONSTRAINT ck_customeraddresses_7 CHECK (building_number IS NULL OR (length(btrim(building_number)) > 0 AND length(building_number) <= 2048)),
	CONSTRAINT ck_customeraddresses_8 CHECK (postal_code IS NULL OR (length(btrim(postal_code)) > 0 AND length(postal_code) <= 2048))
);

CREATE TABLE omnibook."CustomerPhones" (
	tenant_id BIGINT NOT NULL,
	id BIGINT DEFAULT nextval('omnibook.customerphones_id_seq') NOT NULL,
	customer_id BIGINT NOT NULL,
	phone_number TEXT NOT NULL,
	label TEXT,
	PRIMARY KEY (tenant_id, id),
	CONSTRAINT uq_customerphones_1 UNIQUE (tenant_id, customer_id, phone_number),
	CONSTRAINT ck_customerphones_1 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_customerphones_2 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_customerphones_3 CHECK (customer_id IS NULL OR customer_id > 0),
	CONSTRAINT ck_customerphones_4 CHECK (phone_number IS NULL OR (length(btrim(phone_number)) > 0 AND length(phone_number) <= 2048)),
	CONSTRAINT ck_customerphones_5 CHECK (label IS NULL OR (length(btrim(label)) > 0 AND length(label) <= 2048))
);

CREATE TABLE omnibook."Customers" (
	tenant_id BIGINT NOT NULL,
	id BIGINT DEFAULT nextval('omnibook.customers_id_seq') NOT NULL,
	membership_code TEXT NOT NULL,
	registered_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	membership_id BIGINT,
	first_name TEXT,
	last_name TEXT,
	national_id TEXT,
	birth_date DATE,
	form_schema_id BIGINT,
	custom_data JSONB DEFAULT '{}'::jsonb NOT NULL,
	PRIMARY KEY (tenant_id, id),
	CONSTRAINT uq_customers_1 UNIQUE (tenant_id, membership_code),
	CONSTRAINT uq_customers_2 UNIQUE (tenant_id, membership_id),
	CONSTRAINT uq_customers_3 UNIQUE (tenant_id, national_id),
	CONSTRAINT ck_customers_1 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_customers_2 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_customers_3 CHECK (membership_id IS NULL OR membership_id > 0),
	CONSTRAINT ck_customers_4 CHECK (form_schema_id IS NULL OR form_schema_id > 0),
	CONSTRAINT ck_customers_5 CHECK (membership_code IS NULL OR (length(btrim(membership_code)) > 0 AND length(membership_code) <= 2048)),
	CONSTRAINT ck_customers_6 CHECK (isfinite(registered_at)),
	CONSTRAINT ck_customers_7 CHECK (first_name IS NULL OR (length(btrim(first_name)) > 0 AND length(first_name) <= 2048)),
	CONSTRAINT ck_customers_8 CHECK (last_name IS NULL OR (length(btrim(last_name)) > 0 AND length(last_name) <= 2048)),
	CONSTRAINT ck_customers_9 CHECK (national_id IS NULL OR (length(btrim(national_id)) > 0 AND length(national_id) <= 2048)),
	CONSTRAINT ck_customers_10 CHECK (jsonb_typeof(custom_data) = 'object' AND octet_length(custom_data::text) <= 262144),
	CONSTRAINT ck_customers_finite_clock CHECK (isfinite(birth_date))
);

CREATE TABLE omnibook."FieldPolicies" (
	tenant_id BIGINT NOT NULL,
	id BIGINT DEFAULT nextval('omnibook.fieldpolicies_id_seq') NOT NULL,
	target_scope TEXT NOT NULL,
	field_key TEXT NOT NULL,
	mode TEXT NOT NULL,
	validation_rules JSONB DEFAULT '{}'::jsonb NOT NULL,
	PRIMARY KEY (tenant_id, id),
	CONSTRAINT uq_fieldpolicies_1 UNIQUE (tenant_id, target_scope, field_key),
	CONSTRAINT ck_fieldpolicies_1 CHECK (mode IN ('DISABLED', 'OPTIONAL', 'REQUIRED')),
	CONSTRAINT ck_fieldpolicies_2 CHECK (target_scope IN ('CUSTOMER', 'PROVIDER', 'SERVICE', 'APPOINTMENT')),
	CONSTRAINT ck_fieldpolicies_3 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_fieldpolicies_4 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_fieldpolicies_5 CHECK (target_scope IS NULL OR (length(btrim(target_scope)) > 0 AND length(target_scope) <= 2048)),
	CONSTRAINT ck_fieldpolicies_6 CHECK (field_key IS NULL OR (length(btrim(field_key)) > 0 AND length(field_key) <= 2048)),
	CONSTRAINT ck_fieldpolicies_7 CHECK (mode IS NULL OR (length(btrim(mode)) > 0 AND length(mode) <= 2048)),
	CONSTRAINT ck_fieldpolicies_8 CHECK (jsonb_typeof(validation_rules) = 'object' AND octet_length(validation_rules::text) <= 262144)
);

CREATE TABLE omnibook."FormDefinitions" (
	tenant_id BIGINT NOT NULL,
	schema_key TEXT NOT NULL,
	target_scope TEXT NOT NULL,
	service_id BIGINT,
	PRIMARY KEY (tenant_id, schema_key),
	CONSTRAINT ck_formdefinitions_1 CHECK (target_scope IN ('CUSTOMER', 'PROVIDER', 'APPOINTMENT')),
	CONSTRAINT ck_formdefinitions_2 CHECK (service_id IS NULL OR target_scope = 'APPOINTMENT'),
	CONSTRAINT ck_formdefinitions_3 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_formdefinitions_4 CHECK (service_id IS NULL OR service_id > 0),
	CONSTRAINT ck_formdefinitions_5 CHECK (schema_key IS NULL OR (length(btrim(schema_key)) > 0 AND length(schema_key) <= 2048)),
	CONSTRAINT ck_formdefinitions_6 CHECK (target_scope IS NULL OR (length(btrim(target_scope)) > 0 AND length(target_scope) <= 2048))
);

CREATE TABLE omnibook."FormSchemas" (
	tenant_id BIGINT NOT NULL,
	id BIGINT DEFAULT nextval('omnibook.formschemas_id_seq') NOT NULL,
	schema_key TEXT NOT NULL,
	version BIGINT NOT NULL,
	definition JSONB DEFAULT '{}'::jsonb NOT NULL,
	status TEXT DEFAULT 'DRAFT' NOT NULL,
	PRIMARY KEY (tenant_id, id),
	CONSTRAINT uq_formschemas_1 UNIQUE (tenant_id, schema_key, version),
	CONSTRAINT ck_formschemas_1 CHECK (version > 0),
	CONSTRAINT ck_formschemas_2 CHECK (status IN ('DRAFT', 'PUBLISHED', 'RETIRED')),
	CONSTRAINT ck_formschemas_3 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_formschemas_4 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_formschemas_5 CHECK (schema_key IS NULL OR (length(btrim(schema_key)) > 0 AND length(schema_key) <= 2048)),
	CONSTRAINT ck_formschemas_6 CHECK (jsonb_typeof(definition) = 'object' AND octet_length(definition::text) <= 262144),
	CONSTRAINT ck_formschemas_7 CHECK (status IS NULL OR (length(btrim(status)) > 0 AND length(status) <= 2048))
);

CREATE TABLE omnibook."MembershipRoles" (
	tenant_id BIGINT NOT NULL,
	membership_id BIGINT NOT NULL,
	role_id BIGINT NOT NULL,
	PRIMARY KEY (tenant_id, membership_id, role_id),
	CONSTRAINT ck_membershiproles_1 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_membershiproles_2 CHECK (membership_id IS NULL OR membership_id > 0),
	CONSTRAINT ck_membershiproles_3 CHECK (role_id IS NULL OR role_id > 0)
);

CREATE TABLE omnibook."ProviderPhones" (
	tenant_id BIGINT NOT NULL,
	id BIGINT DEFAULT nextval('omnibook.providerphones_id_seq') NOT NULL,
	provider_id BIGINT NOT NULL,
	phone_number TEXT NOT NULL,
	label TEXT,
	PRIMARY KEY (tenant_id, id),
	CONSTRAINT uq_providerphones_1 UNIQUE (tenant_id, provider_id, phone_number),
	CONSTRAINT ck_providerphones_1 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_providerphones_2 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_providerphones_3 CHECK (provider_id IS NULL OR provider_id > 0),
	CONSTRAINT ck_providerphones_4 CHECK (phone_number IS NULL OR (length(btrim(phone_number)) > 0 AND length(phone_number) <= 2048)),
	CONSTRAINT ck_providerphones_5 CHECK (label IS NULL OR (length(btrim(label)) > 0 AND length(label) <= 2048))
);

CREATE TABLE omnibook."Providers" (
	tenant_id BIGINT NOT NULL,
	id BIGINT NOT NULL,
	personnel_code TEXT NOT NULL,
	membership_id BIGINT,
	first_name TEXT,
	last_name TEXT,
	national_id TEXT,
	birth_date DATE,
	job_title TEXT,
	calendar_color TEXT,
	form_schema_id BIGINT,
	custom_data JSONB DEFAULT '{}'::jsonb NOT NULL,
	PRIMARY KEY (tenant_id, id),
	CONSTRAINT uq_providers_1 UNIQUE (tenant_id, personnel_code),
	CONSTRAINT uq_providers_2 UNIQUE (tenant_id, membership_id),
	CONSTRAINT uq_providers_3 UNIQUE (tenant_id, national_id),
	CONSTRAINT ck_providers_1 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_providers_2 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_providers_3 CHECK (membership_id IS NULL OR membership_id > 0),
	CONSTRAINT ck_providers_4 CHECK (form_schema_id IS NULL OR form_schema_id > 0),
	CONSTRAINT ck_providers_5 CHECK (personnel_code IS NULL OR (length(btrim(personnel_code)) > 0 AND length(personnel_code) <= 2048)),
	CONSTRAINT ck_providers_6 CHECK (first_name IS NULL OR (length(btrim(first_name)) > 0 AND length(first_name) <= 2048)),
	CONSTRAINT ck_providers_7 CHECK (last_name IS NULL OR (length(btrim(last_name)) > 0 AND length(last_name) <= 2048)),
	CONSTRAINT ck_providers_8 CHECK (national_id IS NULL OR (length(btrim(national_id)) > 0 AND length(national_id) <= 2048)),
	CONSTRAINT ck_providers_9 CHECK (job_title IS NULL OR (length(btrim(job_title)) > 0 AND length(job_title) <= 2048)),
	CONSTRAINT ck_providers_10 CHECK (calendar_color IS NULL OR (length(btrim(calendar_color)) > 0 AND length(calendar_color) <= 2048)),
	CONSTRAINT ck_providers_11 CHECK (jsonb_typeof(custom_data) = 'object' AND octet_length(custom_data::text) <= 262144),
	CONSTRAINT ck_providers_finite_clock CHECK (isfinite(birth_date))
);

CREATE TABLE omnibook."ResourceServices" (
	tenant_id BIGINT NOT NULL,
	id BIGINT DEFAULT nextval('omnibook.resourceservices_id_seq') NOT NULL,
	resource_id BIGINT NOT NULL,
	service_id BIGINT NOT NULL,
	status TEXT DEFAULT 'ACTIVE' NOT NULL,
	PRIMARY KEY (tenant_id, id),
	CONSTRAINT uq_resourceservices_1 UNIQUE (tenant_id, resource_id, service_id),
	CONSTRAINT ck_resourceservices_1 CHECK (status IN ('ACTIVE', 'INACTIVE')),
	CONSTRAINT ck_resourceservices_2 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_resourceservices_3 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_resourceservices_4 CHECK (resource_id IS NULL OR resource_id > 0),
	CONSTRAINT ck_resourceservices_5 CHECK (service_id IS NULL OR service_id > 0),
	CONSTRAINT ck_resourceservices_6 CHECK (status IS NULL OR (length(btrim(status)) > 0 AND length(status) <= 2048))
);

CREATE TABLE omnibook."Roles" (
	id BIGINT DEFAULT nextval('omnibook.roles_id_seq') NOT NULL,
	code TEXT NOT NULL,
	name TEXT NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_roles_1 UNIQUE (code),
	CONSTRAINT ck_roles_1 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_roles_2 CHECK (code IS NULL OR (length(btrim(code)) > 0 AND length(code) <= 2048)),
	CONSTRAINT ck_roles_3 CHECK (name IS NULL OR (length(btrim(name)) > 0 AND length(name) <= 2048))
);

CREATE TABLE omnibook."ScheduleBreaks" (
	tenant_id BIGINT NOT NULL,
	id BIGINT DEFAULT nextval('omnibook.schedulebreaks_id_seq') NOT NULL,
	schedule_id BIGINT NOT NULL,
	start_time TIME WITHOUT TIME ZONE NOT NULL,
	end_time TIME WITHOUT TIME ZONE NOT NULL,
	PRIMARY KEY (tenant_id, id),
	CONSTRAINT ck_schedulebreaks_1 CHECK (start_time != end_time),
	CONSTRAINT ck_schedulebreaks_2 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_schedulebreaks_3 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_schedulebreaks_4 CHECK (schedule_id IS NULL OR schedule_id > 0),
	CONSTRAINT ck_schedulebreaks_finite_clock CHECK (start_time < time '24:00' AND end_time < time '24:00')
);

CREATE TABLE omnibook."ScheduleExceptions" (
	tenant_id BIGINT NOT NULL,
	id BIGINT DEFAULT nextval('omnibook.scheduleexceptions_id_seq') NOT NULL,
	resource_id BIGINT,
	start_at TIMESTAMP WITH TIME ZONE NOT NULL,
	end_at TIMESTAMP WITH TIME ZONE NOT NULL,
	reason TEXT,
	PRIMARY KEY (tenant_id, id),
	CONSTRAINT ck_scheduleexceptions_1 CHECK (start_at < end_at),
	CONSTRAINT ck_scheduleexceptions_2 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_scheduleexceptions_3 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_scheduleexceptions_4 CHECK (resource_id IS NULL OR resource_id > 0),
	CONSTRAINT ck_scheduleexceptions_5 CHECK (isfinite(start_at)),
	CONSTRAINT ck_scheduleexceptions_6 CHECK (isfinite(end_at)),
	CONSTRAINT ck_scheduleexceptions_7 CHECK (reason IS NULL OR (length(btrim(reason)) > 0 AND length(reason) <= 2048))
);

CREATE TABLE omnibook."ServiceCategories" (
	tenant_id BIGINT NOT NULL,
	id BIGINT DEFAULT nextval('omnibook.servicecategories_id_seq') NOT NULL,
	name TEXT NOT NULL,
	PRIMARY KEY (tenant_id, id),
	CONSTRAINT ck_servicecategories_1 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_servicecategories_2 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_servicecategories_3 CHECK (name IS NULL OR (length(btrim(name)) > 0 AND length(name) <= 2048))
);

CREATE TABLE omnibook."Services" (
	tenant_id BIGINT NOT NULL,
	id BIGINT DEFAULT nextval('omnibook.services_id_seq') NOT NULL,
	category_id BIGINT,
	title TEXT NOT NULL,
	description TEXT,
	duration_minutes BIGINT NOT NULL,
	buffer_time_minutes BIGINT NOT NULL,
	base_price NUMERIC(18, 2) NOT NULL,
	currency TEXT NOT NULL,
	status TEXT DEFAULT 'ACTIVE' NOT NULL,
	PRIMARY KEY (tenant_id, id),
	CONSTRAINT ck_services_1 CHECK (duration_minutes > 0),
	CONSTRAINT ck_services_2 CHECK (buffer_time_minutes >= 0),
	CONSTRAINT ck_services_3 CHECK (base_price >= 0),
	CONSTRAINT ck_services_4 CHECK (status IN ('ACTIVE', 'INACTIVE')),
	CONSTRAINT ck_services_5 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_services_6 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_services_7 CHECK (category_id IS NULL OR category_id > 0),
	CONSTRAINT ck_services_8 CHECK (base_price NOT IN ('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)),
	CONSTRAINT ck_services_9 CHECK (currency ~ '^[A-Z]{3}$'),
	CONSTRAINT ck_services_10 CHECK (title IS NULL OR (length(btrim(title)) > 0 AND length(title) <= 2048)),
	CONSTRAINT ck_services_11 CHECK (description IS NULL OR (length(btrim(description)) > 0 AND length(description) <= 8192)),
	CONSTRAINT ck_services_12 CHECK (currency IS NULL OR (length(btrim(currency)) > 0 AND length(currency) <= 2048)),
	CONSTRAINT ck_services_13 CHECK (status IS NULL OR (length(btrim(status)) > 0 AND length(status) <= 2048)),
	CONSTRAINT ck_services_14 CHECK (duration_minutes + buffer_time_minutes <= 10080)
);

CREATE TABLE omnibook."TenantConfig" (
	id BIGINT NOT NULL,
	industry_key TEXT NOT NULL,
	enabled_modules JSONB DEFAULT '{}'::jsonb NOT NULL,
	branding JSONB DEFAULT '{}'::jsonb NOT NULL,
	terminology JSONB DEFAULT '{}'::jsonb NOT NULL,
	booking_policy JSONB DEFAULT '{}'::jsonb NOT NULL,
	form_selection JSONB DEFAULT '{}'::jsonb NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT ck_tenantconfig_1 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_tenantconfig_2 CHECK (industry_key IS NULL OR (length(btrim(industry_key)) > 0 AND length(industry_key) <= 2048)),
	CONSTRAINT ck_tenantconfig_3 CHECK (jsonb_typeof(enabled_modules) = 'object' AND octet_length(enabled_modules::text) <= 262144),
	CONSTRAINT ck_tenantconfig_4 CHECK (jsonb_typeof(branding) = 'object' AND octet_length(branding::text) <= 262144),
	CONSTRAINT ck_tenantconfig_5 CHECK (jsonb_typeof(terminology) = 'object' AND octet_length(terminology::text) <= 262144),
	CONSTRAINT ck_tenantconfig_6 CHECK (jsonb_typeof(booking_policy) = 'object' AND octet_length(booking_policy::text) <= 262144),
	CONSTRAINT ck_tenantconfig_7 CHECK (jsonb_typeof(form_selection) = 'object' AND octet_length(form_selection::text) <= 262144)
);

CREATE TABLE omnibook."TenantMemberships" (
	tenant_id BIGINT NOT NULL,
	id BIGINT DEFAULT nextval('omnibook.tenantmemberships_id_seq') NOT NULL,
	user_id BIGINT NOT NULL,
	supervisor_membership_id BIGINT,
	status TEXT DEFAULT 'ACTIVE' NOT NULL,
	PRIMARY KEY (tenant_id, id),
	CONSTRAINT uq_tenantmemberships_1 UNIQUE (tenant_id, user_id),
	CONSTRAINT ck_tenantmemberships_1 CHECK (supervisor_membership_id IS NULL OR supervisor_membership_id != id),
	CONSTRAINT ck_tenantmemberships_2 CHECK (status IN ('ACTIVE', 'INACTIVE')),
	CONSTRAINT ck_tenantmemberships_3 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_tenantmemberships_4 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_tenantmemberships_5 CHECK (user_id IS NULL OR user_id > 0),
	CONSTRAINT ck_tenantmemberships_6 CHECK (supervisor_membership_id IS NULL OR supervisor_membership_id > 0),
	CONSTRAINT ck_tenantmemberships_7 CHECK (status IS NULL OR (length(btrim(status)) > 0 AND length(status) <= 2048))
);

CREATE TABLE omnibook."Tenants" (
	id BIGINT DEFAULT nextval('omnibook.tenants_id_seq') NOT NULL,
	name TEXT NOT NULL,
	timezone TEXT NOT NULL,
	status TEXT DEFAULT 'ACTIVE' NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT ck_tenants_1 CHECK (status IN ('ACTIVE', 'INACTIVE')),
	CONSTRAINT ck_tenants_2 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_tenants_3 CHECK (name IS NULL OR (length(btrim(name)) > 0 AND length(name) <= 2048)),
	CONSTRAINT ck_tenants_4 CHECK (timezone IS NULL OR (length(btrim(timezone)) > 0 AND length(timezone) <= 2048)),
	CONSTRAINT ck_tenants_5 CHECK (status IS NULL OR (length(btrim(status)) > 0 AND length(status) <= 2048))
);

CREATE TABLE omnibook."Users" (
	id BIGINT DEFAULT nextval('omnibook.users_id_seq') NOT NULL,
	username TEXT NOT NULL,
	password_hash TEXT NOT NULL,
	status TEXT DEFAULT 'ACTIVE' NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_users_1 UNIQUE (username),
	CONSTRAINT ck_users_1 CHECK (status IN ('ACTIVE', 'INACTIVE')),
	CONSTRAINT ck_users_2 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_users_3 CHECK (username IS NULL OR (length(btrim(username)) > 0 AND length(username) <= 2048)),
	CONSTRAINT ck_users_4 CHECK (password_hash IS NULL OR (length(btrim(password_hash)) > 0 AND length(password_hash) <= 2048)),
	CONSTRAINT ck_users_5 CHECK (status IS NULL OR (length(btrim(status)) > 0 AND length(status) <= 2048)),
	CONSTRAINT ck_users_6 CHECK (username ~ '^[a-z0-9][a-z0-9_.@+-]{2,127}$'),
	CONSTRAINT ck_users_7 CHECK (password_hash LIKE '$argon2id$%%' AND length(password_hash) <= 512)
);

CREATE TABLE omnibook."WeeklySchedules" (
	tenant_id BIGINT NOT NULL,
	id BIGINT DEFAULT nextval('omnibook.weeklyschedules_id_seq') NOT NULL,
	resource_id BIGINT NOT NULL,
	weekday BIGINT NOT NULL,
	start_time TIME WITHOUT TIME ZONE NOT NULL,
	end_time TIME WITHOUT TIME ZONE NOT NULL,
	valid_from DATE NOT NULL,
	valid_until DATE,
	PRIMARY KEY (tenant_id, id),
	CONSTRAINT ck_weeklyschedules_1 CHECK (weekday BETWEEN 0 AND 6),
	CONSTRAINT ck_weeklyschedules_2 CHECK (start_time != end_time),
	CONSTRAINT ck_weeklyschedules_3 CHECK (valid_until IS NULL OR valid_from <= valid_until),
	CONSTRAINT ck_weeklyschedules_4 CHECK (tenant_id IS NULL OR tenant_id > 0),
	CONSTRAINT ck_weeklyschedules_5 CHECK (id IS NULL OR id > 0),
	CONSTRAINT ck_weeklyschedules_6 CHECK (resource_id IS NULL OR resource_id > 0),
	CONSTRAINT ck_weeklyschedules_finite_clock CHECK (isfinite(valid_from) AND (valid_until IS NULL OR isfinite(valid_until)) AND start_time < time '24:00' AND end_time < time '24:00')
);

ALTER TABLE omnibook."AppointmentLogs" ADD CONSTRAINT fk_appointmentlogs_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."AppointmentLogs" ADD CONSTRAINT fk_appointmentlogs_2 FOREIGN KEY(tenant_id, appointment_id) REFERENCES omnibook."Appointments" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."AppointmentLogs" ADD CONSTRAINT fk_appointmentlogs_3 FOREIGN KEY(tenant_id, actor_user_id) REFERENCES omnibook."TenantMemberships" (tenant_id, user_id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

CREATE INDEX ix_logs_time ON omnibook."AppointmentLogs" (tenant_id, appointment_id, sequence_no);

ALTER TABLE omnibook."Appointments" ADD CONSTRAINT fk_appointments_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."Appointments" ADD CONSTRAINT fk_appointments_2 FOREIGN KEY(tenant_id, customer_id) REFERENCES omnibook."Customers" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."Appointments" ADD CONSTRAINT fk_appointments_3 FOREIGN KEY(tenant_id, resource_service_id) REFERENCES omnibook."ResourceServices" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."Appointments" ADD CONSTRAINT fk_appointments_4 FOREIGN KEY(tenant_id, form_schema_id) REFERENCES omnibook."FormSchemas" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."Appointments" ADD CONSTRAINT fk_appointments_5 FOREIGN KEY(tenant_id, replaces_appointment_id) REFERENCES omnibook."Appointments" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

CREATE INDEX ix_appointment_customer_active ON omnibook."Appointments" (tenant_id, customer_id) WHERE status IN ('PENDING','CONFIRMED');

CREATE INDEX ix_appointment_resource_time ON omnibook."Appointments" (tenant_id, resource_service_id, start_at);

ALTER TABLE omnibook."BookingResources" ADD CONSTRAINT fk_bookingresources_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."CustomerAddresses" ADD CONSTRAINT fk_customeraddresses_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."CustomerAddresses" ADD CONSTRAINT fk_customeraddresses_2 FOREIGN KEY(tenant_id, customer_id) REFERENCES omnibook."Customers" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."CustomerPhones" ADD CONSTRAINT fk_customerphones_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."CustomerPhones" ADD CONSTRAINT fk_customerphones_2 FOREIGN KEY(tenant_id, customer_id) REFERENCES omnibook."Customers" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."Customers" ADD CONSTRAINT fk_customers_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."Customers" ADD CONSTRAINT fk_customers_2 FOREIGN KEY(tenant_id, membership_id) REFERENCES omnibook."TenantMemberships" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."Customers" ADD CONSTRAINT fk_customers_3 FOREIGN KEY(tenant_id, form_schema_id) REFERENCES omnibook."FormSchemas" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."FieldPolicies" ADD CONSTRAINT fk_fieldpolicies_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."FormDefinitions" ADD CONSTRAINT fk_formdefinitions_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."FormDefinitions" ADD CONSTRAINT fk_formdefinitions_2 FOREIGN KEY(tenant_id, service_id) REFERENCES omnibook."Services" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."FormSchemas" ADD CONSTRAINT fk_formschemas_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."FormSchemas" ADD CONSTRAINT fk_formschemas_2 FOREIGN KEY(tenant_id, schema_key) REFERENCES omnibook."FormDefinitions" (tenant_id, schema_key) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."MembershipRoles" ADD CONSTRAINT fk_membershiproles_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."MembershipRoles" ADD CONSTRAINT fk_membershiproles_2 FOREIGN KEY(tenant_id, membership_id) REFERENCES omnibook."TenantMemberships" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."MembershipRoles" ADD CONSTRAINT fk_membershiproles_3 FOREIGN KEY(role_id) REFERENCES omnibook."Roles" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."ProviderPhones" ADD CONSTRAINT fk_providerphones_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."ProviderPhones" ADD CONSTRAINT fk_providerphones_2 FOREIGN KEY(tenant_id, provider_id) REFERENCES omnibook."Providers" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."Providers" ADD CONSTRAINT fk_providers_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."Providers" ADD CONSTRAINT fk_providers_2 FOREIGN KEY(tenant_id, id) REFERENCES omnibook."BookingResources" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."Providers" ADD CONSTRAINT fk_providers_3 FOREIGN KEY(tenant_id, membership_id) REFERENCES omnibook."TenantMemberships" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."Providers" ADD CONSTRAINT fk_providers_4 FOREIGN KEY(tenant_id, form_schema_id) REFERENCES omnibook."FormSchemas" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."ResourceServices" ADD CONSTRAINT fk_resourceservices_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."ResourceServices" ADD CONSTRAINT fk_resourceservices_2 FOREIGN KEY(tenant_id, resource_id) REFERENCES omnibook."BookingResources" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."ResourceServices" ADD CONSTRAINT fk_resourceservices_3 FOREIGN KEY(tenant_id, service_id) REFERENCES omnibook."Services" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."ScheduleBreaks" ADD CONSTRAINT fk_schedulebreaks_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."ScheduleBreaks" ADD CONSTRAINT fk_schedulebreaks_2 FOREIGN KEY(tenant_id, schedule_id) REFERENCES omnibook."WeeklySchedules" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."ScheduleExceptions" ADD CONSTRAINT fk_scheduleexceptions_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."ScheduleExceptions" ADD CONSTRAINT fk_scheduleexceptions_2 FOREIGN KEY(tenant_id, resource_id) REFERENCES omnibook."BookingResources" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

CREATE INDEX ix_exceptions_resource_time ON omnibook."ScheduleExceptions" (tenant_id, resource_id, start_at);

ALTER TABLE omnibook."ServiceCategories" ADD CONSTRAINT fk_servicecategories_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."Services" ADD CONSTRAINT fk_services_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."Services" ADD CONSTRAINT fk_services_2 FOREIGN KEY(tenant_id, category_id) REFERENCES omnibook."ServiceCategories" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."TenantConfig" ADD CONSTRAINT fk_tenantconfig_1 FOREIGN KEY(id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."TenantMemberships" ADD CONSTRAINT fk_tenantmemberships_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."TenantMemberships" ADD CONSTRAINT fk_tenantmemberships_2 FOREIGN KEY(user_id) REFERENCES omnibook."Users" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."TenantMemberships" ADD CONSTRAINT fk_tenantmemberships_3 FOREIGN KEY(tenant_id, supervisor_membership_id) REFERENCES omnibook."TenantMemberships" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

CREATE INDEX ix_membership_user ON omnibook."TenantMemberships" (user_id, tenant_id);

ALTER TABLE omnibook."WeeklySchedules" ADD CONSTRAINT fk_weeklyschedules_1 FOREIGN KEY(tenant_id) REFERENCES omnibook."Tenants" (id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE omnibook."WeeklySchedules" ADD CONSTRAINT fk_weeklyschedules_2 FOREIGN KEY(tenant_id, resource_id) REFERENCES omnibook."BookingResources" (tenant_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

CREATE INDEX ix_schedules_resource_day ON omnibook."WeeklySchedules" (tenant_id, resource_id, weekday);
