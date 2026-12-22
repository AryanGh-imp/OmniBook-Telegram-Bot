SET LOCAL search_path = pg_catalog, omnibook;

CREATE FUNCTION omnibook.lock_tenant(t bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
#variable_conflict use_column
BEGIN
 IF t IS DISTINCT FROM omnibook.ctx_tenant() OR NOT omnibook.tenant_access() THEN RAISE EXCEPTION 'Tenant access denied' USING ERRCODE='42501'; END IF;
 PERFORM id FROM omnibook."Tenants" WHERE id=t FOR UPDATE;
 IF NOT omnibook.tenant_access() THEN RAISE EXCEPTION 'Membership changed' USING ERRCODE='42501'; END IF;
 IF NOT FOUND THEN RAISE EXCEPTION 'Tenant missing' USING ERRCODE='23503'; END IF;
END $$;

CREATE FUNCTION omnibook.schema_supported(s jsonb,depth integer DEFAULT 0) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog, omnibook AS $$
#variable_conflict use_column
DECLARE k text; v jsonb;
BEGIN
 IF depth>32 THEN RETURN false; END IF;
 IF jsonb_typeof(s)='boolean' THEN RETURN true; END IF;
 IF jsonb_typeof(s)<>'object' THEN RETURN false; END IF;
 FOR k IN SELECT jsonb_object_keys(s) LOOP
  IF NOT k=ANY(ARRAY['$schema','$id','$defs','$ref','title','description','default','examples','type','properties','required','additionalProperties','items','minItems','maxItems','minLength','maxLength','minimum','maximum','enum','const','pattern','allOf','anyOf','oneOf','not']) THEN RETURN false; END IF;
 END LOOP;
 IF s ? 'type' AND (jsonb_typeof(s->'type')<>'string' OR NOT s->>'type'=ANY(ARRAY['object','array','string','number','integer','boolean','null'])) THEN RETURN false; END IF;
 IF s ? '$ref' AND s->>'$ref' NOT LIKE '#/%' THEN RETURN false; END IF;
 FOREACH k IN ARRAY ARRAY['properties','$defs'] LOOP
  IF s ? k THEN
   IF jsonb_typeof(s->k)<>'object' THEN RETURN false; END IF;
   FOR v IN SELECT value FROM jsonb_each(s->k) LOOP IF NOT omnibook.schema_supported(v,depth+1) THEN RETURN false; END IF; END LOOP;
  END IF;
 END LOOP;
 FOREACH k IN ARRAY ARRAY['items','not','additionalProperties'] LOOP
  IF s ? k AND jsonb_typeof(s->k)<>'boolean' AND NOT omnibook.schema_supported(s->k,depth+1) THEN RETURN false; END IF;
 END LOOP;
 FOREACH k IN ARRAY ARRAY['allOf','anyOf','oneOf'] LOOP
  IF s ? k THEN
   IF jsonb_typeof(s->k)<>'array' OR jsonb_array_length(s->k)=0 THEN RETURN false; END IF;
   FOR v IN SELECT jsonb_array_elements(s->k) LOOP IF NOT omnibook.schema_supported(v,depth+1) THEN RETURN false; END IF; END LOOP;
  END IF;
 END LOOP;
 FOREACH k IN ARRAY ARRAY['$schema','$id','$ref','title','description','type','pattern'] LOOP
  IF s ? k AND jsonb_typeof(s->k)<>'string' THEN RETURN false; END IF;
 END LOOP;
 FOREACH k IN ARRAY ARRAY['minLength','maxLength','minItems','maxItems'] LOOP
  IF s ? k THEN
   IF jsonb_typeof(s->k)<>'number' THEN RETURN false; END IF;
   IF (s->>k)::numeric<0 OR (s->>k)::numeric<>trunc((s->>k)::numeric) OR (s->>k)::numeric>2147483647 THEN RETURN false; END IF;
  END IF;
 END LOOP;
 FOREACH k IN ARRAY ARRAY['minimum','maximum'] LOOP
  IF s ? k AND jsonb_typeof(s->k)<>'number' THEN RETURN false; END IF;
 END LOOP;
 IF s ? 'required' THEN
  IF jsonb_typeof(s->'required')<>'array' THEN RETURN false; END IF;
  IF EXISTS(SELECT 1 FROM jsonb_array_elements(s->'required') e WHERE jsonb_typeof(e)<>'string') OR
   (SELECT count(*)<>count(DISTINCT e) FROM jsonb_array_elements(s->'required') e) THEN RETURN false; END IF;
 END IF;
 IF s ? 'enum' AND (jsonb_typeof(s->'enum')<>'array' OR jsonb_array_length(s->'enum')=0) THEN RETURN false; END IF;
 IF s ? 'pattern' THEN PERFORM '' ~ (s->>'pattern'); END IF;
 RETURN true;
EXCEPTION WHEN invalid_regular_expression OR invalid_text_representation THEN RETURN false;
END $$;

CREATE FUNCTION omnibook.check_form(t bigint,scope text,row_data jsonb,fresh boolean DEFAULT false,service bigint DEFAULT NULL)
RETURNS void LANGUAGE plpgsql SET search_path = pg_catalog, omnibook AS $$
#variable_conflict use_column
DECLARE v record; form_id bigint:=(row_data->>'form_schema_id')::bigint; payload jsonb; choice text; cfg record;
BEGIN
 payload:=coalesce(row_data->CASE WHEN scope='APPOINTMENT' THEN 'custom_intake_data' ELSE 'custom_data' END,'{}');
 IF form_id IS NULL THEN IF payload<>'{}' THEN RAISE EXCEPTION 'Custom input needs a form version' USING ERRCODE='23514'; END IF; RETURN; END IF;
 SELECT s.*,f.target_scope,f.service_id INTO v FROM omnibook."FormSchemas" s JOIN omnibook."FormDefinitions" f USING(tenant_id,schema_key) WHERE s.tenant_id=t AND s.id=form_id;
 IF NOT FOUND OR v.target_scope<>scope OR v.status NOT IN ('PUBLISHED','RETIRED') OR (v.service_id IS NOT NULL AND v.service_id IS DISTINCT FROM service) THEN RAISE EXCEPTION 'Form scope or version mismatch' USING ERRCODE='23514'; END IF;
 IF NOT omnibook.json_matches(v.definition,payload) THEN RAISE EXCEPTION 'Invalid custom response' USING ERRCODE='23514'; END IF;
 IF fresh THEN
  SELECT * INTO STRICT cfg FROM omnibook."TenantConfig" WHERE id=t;
  choice:=CASE WHEN scope='APPOINTMENT' THEN coalesce(cfg.form_selection->'services'->>service::text,cfg.form_selection->>'APPOINTMENT') ELSE cfg.form_selection->>scope END;
  IF v.status<>'PUBLISHED' OR v.schema_key IS DISTINCT FROM choice OR cfg.enabled_modules->>'forms' IS DISTINCT FROM 'true' THEN RAISE EXCEPTION 'New input needs the selected published form' USING ERRCODE='23514'; END IF;
 END IF;
END $$;

CREATE FUNCTION omnibook.check_fields(t bigint,scope text,row_data jsonb,provided text[] DEFAULT NULL,required_only boolean DEFAULT false)
RETURNS void LANGUAGE plpgsql SET search_path = pg_catalog, omnibook AS $$
#variable_conflict use_column
DECLARE p record; v jsonb; x jsonb; k text; module text; cfg jsonb; present boolean;
BEGIN
 SELECT enabled_modules INTO STRICT cfg FROM omnibook."TenantConfig" WHERE id=t;
 FOR k IN SELECT jsonb_array_elements_text(omnibook.field_registry()->scope) LOOP
  SELECT mode,validation_rules INTO p FROM omnibook."FieldPolicies" WHERE tenant_id=t AND target_scope=scope AND field_key=k;
  IF NOT FOUND THEN p.mode:='OPTIONAL';p.validation_rules:='{}'; END IF;
  IF required_only AND p.mode<>'REQUIRED' THEN CONTINUE; END IF;
  v:=row_data->k;
  IF k='contact_phone' THEN
   IF scope='CUSTOMER' THEN SELECT coalesce(jsonb_agg(phone_number),'[]') INTO v FROM omnibook."CustomerPhones" WHERE tenant_id=t AND customer_id=(row_data->>'id')::bigint;
   ELSE SELECT coalesce(jsonb_agg(phone_number),'[]') INTO v FROM omnibook."ProviderPhones" WHERE tenant_id=t AND provider_id=(row_data->>'id')::bigint; END IF;
  ELSIF k='address' THEN SELECT coalesce(jsonb_agg(to_jsonb(a)),'[]') INTO v FROM omnibook."CustomerAddresses" a WHERE tenant_id=t AND customer_id=(row_data->>'id')::bigint; END IF;
  present:=v IS NOT NULL AND v NOT IN ('null'::jsonb,'[]'::jsonb,'""'::jsonb);
  IF p.mode='REQUIRED' AND (required_only OR provided IS NULL OR k=ANY(provided)) AND NOT present THEN RAISE EXCEPTION 'Required field missing: %',k USING ERRCODE='23514'; END IF;
  IF NOT present OR (provided IS NOT NULL AND NOT k=ANY(provided) AND NOT required_only) THEN CONTINUE; END IF;
  module:=omnibook.field_module(scope,k);
  IF NOT required_only AND (p.mode='DISABLED' OR (module IS NOT NULL AND cfg->>module IS DISTINCT FROM 'true')) THEN RAISE EXCEPTION 'Disabled field collection: %',k USING ERRCODE='23514'; END IF;
  IF p.validation_rules ? 'schema' AND NOT omnibook.json_matches(p.validation_rules->'schema',v) THEN RAISE EXCEPTION 'Field schema mismatch: %',k USING ERRCODE='23514'; END IF;
  IF p.validation_rules ? 'pattern' THEN
   FOR x IN SELECT jsonb_array_elements(CASE WHEN jsonb_typeof(v)='array' THEN v ELSE jsonb_build_array(v) END) LOOP
    IF jsonb_typeof(x)<>'string' OR (x #>> '{}') !~ ('^(?:'||(p.validation_rules->>'pattern')||')$') THEN RAISE EXCEPTION 'Field pattern mismatch' USING ERRCODE='23514'; END IF;
   END LOOP;
  END IF;
  IF p.validation_rules ? 'enum' AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(p.validation_rules->'enum') e WHERE e=v) THEN RAISE EXCEPTION 'Field enum mismatch' USING ERRCODE='23514'; END IF;
  IF p.validation_rules->>'not_future'='true' THEN
   IF (v #>> '{}')::date>current_date THEN RAISE EXCEPTION 'Future date is invalid' USING ERRCODE='23514'; END IF;
  END IF;
  IF jsonb_typeof(v)='string' AND ((p.validation_rules ? 'min_length' AND length(v #>> '{}')<(p.validation_rules->>'min_length')::integer) OR (p.validation_rules ? 'max_length' AND length(v #>> '{}')>(p.validation_rules->>'max_length')::integer)) THEN RAISE EXCEPTION 'Field length mismatch' USING ERRCODE='23514'; END IF;
  IF jsonb_typeof(v)='array' AND ((p.validation_rules ? 'min_items' AND jsonb_array_length(v)<(p.validation_rules->>'min_items')::integer) OR (p.validation_rules ? 'max_items' AND jsonb_array_length(v)>(p.validation_rules->>'max_items')::integer)) THEN RAISE EXCEPTION 'Field count mismatch' USING ERRCODE='23514'; END IF;
  IF jsonb_typeof(v)='number' AND ((p.validation_rules ? 'minimum' AND (v::text)::numeric<(p.validation_rules->>'minimum')::numeric) OR (p.validation_rules ? 'maximum' AND (v::text)::numeric>(p.validation_rules->>'maximum')::numeric)) THEN RAISE EXCEPTION 'Field number mismatch' USING ERRCODE='23514'; END IF;
 END LOOP;
END $$;

CREATE FUNCTION omnibook.guard_input() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
#variable_conflict use_column
DECLARE t bigint:=NEW.tenant_id; cfg record; pair record; r record; service record; c record; scope text; supplied text[]; module text; limit_count integer;
BEGIN
 IF TG_TABLE_NAME='Appointments' AND TG_OP='INSERT' THEN
  SELECT * INTO STRICT cfg FROM omnibook."TenantConfig" WHERE id=t;
  SELECT * INTO STRICT pair FROM omnibook."ResourceServices" WHERE tenant_id=t AND id=NEW.resource_service_id;
  SELECT * INTO STRICT r FROM omnibook."BookingResources" WHERE tenant_id=t AND id=pair.resource_id;
  SELECT * INTO STRICT service FROM omnibook."Services" WHERE tenant_id=t AND id=pair.service_id;
  IF pair.status<>'ACTIVE' OR r.status<>'ACTIVE' OR service.status<>'ACTIVE' OR (SELECT status FROM omnibook."Tenants" WHERE id=t)<>'ACTIVE' OR (r.kind='STAFF' AND cfg.enabled_modules->>'providers' IS DISTINCT FROM 'true') THEN RAISE EXCEPTION 'Inactive booking target' USING ERRCODE='23514'; END IF;
  IF NEW.duration_at_booking<>service.duration_minutes OR NEW.buffer_at_booking<>service.buffer_time_minutes OR NEW.currency<>service.currency THEN RAISE EXCEPTION 'Booking snapshot differs from current service' USING ERRCODE='23514'; END IF;
  IF omnibook.ctx_user() IS NOT NULL AND NOT omnibook.has_role(t,omnibook.ctx_user(),ARRAY['ADMIN','RECEPTIONIST']) AND NEW.amount_at_booking<>service.base_price THEN RAISE EXCEPTION 'Price override requires staff permission' USING ERRCODE='42501'; END IF;
  SELECT * INTO STRICT c FROM omnibook."Customers" WHERE tenant_id=t AND id=NEW.customer_id;
  PERFORM omnibook.check_fields(t,'CUSTOMER',to_jsonb(c),NULL,true);
  PERFORM omnibook.check_fields(t,'SERVICE',to_jsonb(service),NULL,true);
  IF r.kind='STAFF' THEN PERFORM omnibook.check_fields(t,'PROVIDER',to_jsonb(p),NULL,true) FROM omnibook."Providers" p WHERE p.tenant_id=t AND p.id=r.id; END IF;
  PERFORM omnibook.check_fields(t,'APPOINTMENT',to_jsonb(NEW),NULL,false);
  PERFORM omnibook.check_form(t,'APPOINTMENT',to_jsonb(NEW),true,pair.service_id);
  limit_count:=(cfg.booking_policy->>'active_booking_limit')::integer;
  IF limit_count IS NOT NULL AND (SELECT count(*) FROM omnibook."Appointments" WHERE tenant_id=t AND customer_id=NEW.customer_id AND status IN ('PENDING','CONFIRMED'))>=limit_count THEN RAISE EXCEPTION 'Active booking limit reached' USING ERRCODE='23514'; END IF;
 END IF;
 IF TG_TABLE_NAME IN ('Customers','Providers','Services') THEN
  scope:=CASE TG_TABLE_NAME WHEN 'Customers' THEN 'CUSTOMER' WHEN 'Providers' THEN 'PROVIDER' ELSE 'SERVICE' END;
  SELECT array_agg(n.key) INTO supplied FROM jsonb_each(to_jsonb(NEW)) n WHERE TG_OP='INSERT' OR n.value IS DISTINCT FROM to_jsonb(OLD)->n.key;
  -- Required contacts may be inserted later in the same transaction.
  IF TG_TABLE_NAME<>'Services' THEN
   IF TG_OP='INSERT' OR NEW.form_schema_id IS DISTINCT FROM OLD.form_schema_id OR NEW.custom_data IS DISTINCT FROM OLD.custom_data THEN PERFORM omnibook.check_form(t,scope,to_jsonb(NEW),true); END IF;
  END IF;
  -- Collection checks are deferred together with required fields/contacts.
 END IF;
 IF TG_TABLE_NAME='FormSchemas' THEN
  IF NOT omnibook.schema_supported(NEW.definition) THEN RAISE EXCEPTION 'Unsupported SQL JSON Schema definition' USING ERRCODE='23514'; END IF;
 END IF;
 IF TG_TABLE_NAME='AppointmentLogs' THEN
  SELECT * INTO STRICT c FROM omnibook."Appointments" WHERE tenant_id=t AND id=NEW.appointment_id;
  IF NEW.to_status<>c.status OR NEW.changed_at>clock_timestamp()+interval '1 second' THEN RAISE EXCEPTION 'Event does not describe current booking' USING ERRCODE='23514'; END IF;
 END IF;
 IF TG_TABLE_NAME='AppointmentLogs' THEN
  IF omnibook.ctx_user() IS NOT NULL AND (NEW.actor_kind<>'HUMAN' OR NEW.actor_user_id IS DISTINCT FROM omnibook.ctx_user()) THEN RAISE EXCEPTION 'Actor impersonation is forbidden' USING ERRCODE='42501'; END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION omnibook.assert_tenant(t bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
#variable_conflict use_column
DECLARE cfg record; s record; p record; x record; a record; v record; r record; j jsonb; k text; module text; first_at numeric; last_at numeric; pa numeric; pb numeric; intervals numrange[]; cycle_found boolean;
BEGIN
 IF NOT EXISTS(SELECT 1 FROM omnibook."Tenants" WHERE id=t) THEN RETURN; END IF;
 PERFORM id FROM omnibook."Tenants" WHERE id=t FOR UPDATE;
 SELECT * INTO cfg FROM omnibook."TenantConfig" WHERE id=t;
 IF NOT FOUND THEN RAISE EXCEPTION 'Missing tenant configuration' USING ERRCODE='23514'; END IF;
 IF (SELECT status FROM omnibook."Tenants" WHERE id=t)='ACTIVE' AND NOT EXISTS(SELECT 1 FROM omnibook."TenantMemberships" m WHERE m.tenant_id=t AND omnibook.has_role(t,m.user_id,ARRAY['ADMIN'])) THEN RAISE EXCEPTION 'Active tenant needs active administrator login' USING ERRCODE='23514'; END IF;
 IF EXISTS(SELECT 1 FROM omnibook."TenantMemberships" m WHERE m.tenant_id=t AND NOT EXISTS(SELECT 1 FROM omnibook."MembershipRoles" mr WHERE (mr.tenant_id,mr.membership_id)=(m.tenant_id,m.id))) THEN RAISE EXCEPTION 'Membership needs at least one role' USING ERRCODE='23514'; END IF;
 FOR s IN SELECT * FROM omnibook."TenantMemberships" WHERE tenant_id=t LOOP
  WITH RECURSIVE walk AS (SELECT id,supervisor_membership_id,ARRAY[id] path,false cyclic FROM omnibook."TenantMemberships" WHERE tenant_id=t AND id=s.id UNION ALL SELECT m.id,m.supervisor_membership_id,path||m.id,m.id=ANY(path) FROM walk w JOIN omnibook."TenantMemberships" m ON m.tenant_id=t AND m.id=w.supervisor_membership_id WHERE NOT w.cyclic)
  SELECT coalesce(bool_or(cyclic),false) INTO cycle_found FROM walk;
  IF cycle_found THEN RAISE EXCEPTION 'Supervisor cycle' USING ERRCODE='23514'; END IF;
 END LOOP;
 IF EXISTS(SELECT 1 FROM omnibook."BookingResources" br WHERE br.tenant_id=t AND (SELECT count(*) FROM omnibook."Providers" p WHERE p.tenant_id=t AND p.id=br.id)<>CASE WHEN br.kind='STAFF' THEN 1 ELSE 0 END) THEN RAISE EXCEPTION 'Invalid resource/provider cardinality' USING ERRCODE='23514'; END IF;
 FOREACH k IN ARRAY ARRAY['Customers','Providers'] LOOP
  FOR j IN EXECUTE format('SELECT to_jsonb(p) FROM omnibook.%I p WHERE tenant_id=$1',k) USING t LOOP
   IF j->>'membership_id' IS NOT NULL AND NOT EXISTS(SELECT 1 FROM omnibook."MembershipRoles" mr JOIN omnibook."Roles" ro ON ro.id=mr.role_id WHERE mr.tenant_id=t AND mr.membership_id=(j->>'membership_id')::bigint AND ro.code=CASE k WHEN 'Customers' THEN 'CUSTOMER' ELSE 'PROVIDER' END) THEN RAISE EXCEPTION 'Profile login role mismatch' USING ERRCODE='23514'; END IF;
   PERFORM omnibook.check_form(t,CASE k WHEN 'Customers' THEN 'CUSTOMER' ELSE 'PROVIDER' END,j,false);
  END LOOP;
 END LOOP;
 FOR k,j IN SELECT * FROM jsonb_each(cfg.enabled_modules) LOOP
  IF NOT k=ANY(omnibook.module_keys()) OR jsonb_typeof(j)<>'boolean' THEN RAISE EXCEPTION 'Invalid enabled module' USING ERRCODE='23514'; END IF;
 END LOOP;
 IF cfg.booking_policy ? 'active_booking_limit' AND (jsonb_typeof(cfg.booking_policy->'active_booking_limit')<>'number' OR (cfg.booking_policy->>'active_booking_limit')::numeric<>trunc((cfg.booking_policy->>'active_booking_limit')::numeric) OR (cfg.booking_policy->>'active_booking_limit')::numeric<1) THEN RAISE EXCEPTION 'Invalid booking limit' USING ERRCODE='23514'; END IF;
 IF cfg.booking_policy ? 'cancellation_hours' AND (jsonb_typeof(cfg.booking_policy->'cancellation_hours')<>'number' OR (cfg.booking_policy->>'cancellation_hours')::numeric<0) THEN RAISE EXCEPTION 'Invalid cancellation hours' USING ERRCODE='23514'; END IF;
 FOR p IN SELECT * FROM omnibook."FieldPolicies" WHERE tenant_id=t LOOP
  IF NOT omnibook.field_registry()->p.target_scope ? p.field_key THEN RAISE EXCEPTION 'Unknown standard field' USING ERRCODE='23514'; END IF;
  module:=omnibook.field_module(p.target_scope,p.field_key);
  IF p.mode='REQUIRED' AND module IS NOT NULL AND cfg.enabled_modules->>module IS DISTINCT FROM 'true' THEN RAISE EXCEPTION 'Required field in disabled module' USING ERRCODE='23514'; END IF;
  FOR k IN SELECT jsonb_object_keys(p.validation_rules) LOOP IF NOT k=ANY(ARRAY['pattern','min_length','max_length','min_items','max_items','minimum','maximum','enum','not_future','schema']) THEN RAISE EXCEPTION 'Unknown field rule' USING ERRCODE='23514'; END IF; END LOOP;
  FOR k,j IN SELECT * FROM jsonb_each(p.validation_rules) LOOP
   IF k IN ('min_length','max_length','min_items','max_items') THEN
    IF jsonb_typeof(j)<>'number' THEN RAISE EXCEPTION 'Invalid size rule' USING ERRCODE='23514'; END IF;
    IF (j::text)::numeric<0 OR (j::text)::numeric<>trunc((j::text)::numeric) OR (j::text)::numeric>2147483647 THEN RAISE EXCEPTION 'Invalid size rule' USING ERRCODE='23514'; END IF;
   ELSIF k IN ('minimum','maximum') AND jsonb_typeof(j)<>'number' THEN RAISE EXCEPTION 'Invalid numeric rule' USING ERRCODE='23514';
   ELSIF k='not_future' AND jsonb_typeof(j)<>'boolean' THEN RAISE EXCEPTION 'Invalid date rule' USING ERRCODE='23514';
   ELSIF k='enum' THEN
    IF jsonb_typeof(j)<>'array' THEN RAISE EXCEPTION 'Invalid enum rule' USING ERRCODE='23514'; END IF;
    IF jsonb_array_length(j)=0 THEN RAISE EXCEPTION 'Empty enum rule' USING ERRCODE='23514'; END IF;
   END IF;
  END LOOP;
  FOREACH k IN ARRAY ARRAY['min_length','min_items','minimum'] LOOP
   module:=CASE k WHEN 'min_length' THEN 'max_length' WHEN 'min_items' THEN 'max_items' ELSE 'maximum' END;
   IF p.validation_rules ? k AND p.validation_rules ? module AND (p.validation_rules->>k)::numeric>(p.validation_rules->>module)::numeric THEN RAISE EXCEPTION 'Contradictory field rules' USING ERRCODE='23514'; END IF;
  END LOOP;
  IF p.validation_rules ? 'pattern' THEN
   IF jsonb_typeof(p.validation_rules->'pattern')<>'string' THEN RAISE EXCEPTION 'Invalid pattern rule' USING ERRCODE='23514'; END IF;
   PERFORM '' ~ (p.validation_rules->>'pattern');
  END IF;
  IF p.validation_rules ? 'schema' AND NOT omnibook.schema_supported(p.validation_rules->'schema') THEN RAISE EXCEPTION 'Unsupported field schema' USING ERRCODE='23514'; END IF;
 END LOOP;
 FOR k,j IN SELECT * FROM jsonb_each(cfg.form_selection) LOOP
  IF k='services' THEN
   IF jsonb_typeof(j)<>'object' OR EXISTS(SELECT 1 FROM jsonb_each(j) e WHERE jsonb_typeof(e.value)<>'string' OR e.key !~ '^[1-9][0-9]*$') THEN RAISE EXCEPTION 'Invalid service form selection type' USING ERRCODE='23514'; END IF;
   FOR p IN SELECT key,value FROM jsonb_each_text(j) LOOP
    IF NOT EXISTS(SELECT 1 FROM omnibook."FormDefinitions" f JOIN omnibook."FormSchemas" v USING(tenant_id,schema_key) WHERE f.tenant_id=t AND f.schema_key=p.value AND f.target_scope='APPOINTMENT' AND f.service_id=p.key::bigint AND v.status='PUBLISHED') THEN RAISE EXCEPTION 'Invalid service form selection' USING ERRCODE='23514'; END IF;
   END LOOP;
  ELSIF jsonb_typeof(j)<>'string' OR k NOT IN ('CUSTOMER','PROVIDER','APPOINTMENT') OR NOT EXISTS(SELECT 1 FROM omnibook."FormDefinitions" f JOIN omnibook."FormSchemas" v USING(tenant_id,schema_key) WHERE f.tenant_id=t AND f.schema_key=j #>> '{}' AND f.target_scope=k AND f.service_id IS NULL AND v.status='PUBLISHED') THEN RAISE EXCEPTION 'Invalid general form selection' USING ERRCODE='23514'; END IF;
 END LOOP;
 FOR s IN SELECT * FROM omnibook."WeeklySchedules" WHERE tenant_id=t LOOP
  first_at:=extract(epoch FROM s.start_time);last_at:=extract(epoch FROM s.end_time)+CASE WHEN s.end_time<s.start_time THEN 86400 ELSE 0 END;intervals:='{}';
  FOR p IN SELECT * FROM omnibook."ScheduleBreaks" WHERE tenant_id=t AND schedule_id=s.id LOOP
   pa:=extract(epoch FROM p.start_time)+CASE WHEN p.start_time<s.start_time THEN 86400 ELSE 0 END;
   pb:=extract(epoch FROM p.end_time)+CASE WHEN p.start_time<s.start_time THEN 86400 ELSE 0 END+CASE WHEN p.end_time<p.start_time THEN 86400 ELSE 0 END;
   IF pa<first_at OR pb>last_at OR pa>=pb OR EXISTS(SELECT 1 FROM unnest(intervals) i WHERE i && numrange(pa,pb,'[)')) THEN RAISE EXCEPTION 'Invalid or overlapping break' USING ERRCODE='23514'; END IF;
   intervals:=array_append(intervals,numrange(pa,pb,'[)'));
  END LOOP;
 END LOOP;
 IF EXISTS(SELECT 1 FROM omnibook."WeeklySchedules" l JOIN omnibook."WeeklySchedules" r ON r.tenant_id=l.tenant_id AND r.resource_id=l.resource_id AND r.id>l.id
 CROSS JOIN LATERAL generate_series(greatest(l.valid_from,r.valid_from)-1,greatest(l.valid_from,r.valid_from)+8,interval '1 day') d
 CROSS JOIN generate_series(-1,1) delta
 WHERE l.tenant_id=t AND (extract(dow FROM d)::integer+1)%7=l.weekday AND (extract(dow FROM d+delta*interval '1 day')::integer+1)%7=r.weekday
 AND d::date>=l.valid_from AND (l.valid_until IS NULL OR d::date<=l.valid_until)
 AND (d+delta*interval '1 day')::date>=r.valid_from AND (r.valid_until IS NULL OR (d+delta*interval '1 day')::date<=r.valid_until)
 AND tsrange(d::date+l.start_time,d::date+l.end_time+CASE WHEN l.end_time<l.start_time THEN interval '1 day' ELSE interval '0' END,'[)') && tsrange((d+delta*interval '1 day')::date+r.start_time,(d+delta*interval '1 day')::date+r.end_time+CASE WHEN r.end_time<r.start_time THEN interval '1 day' ELSE interval '0' END,'[)')) THEN RAISE EXCEPTION 'Overlapping weekly schedules' USING ERRCODE='23514'; END IF;
 FOR a IN SELECT * FROM omnibook."Appointments" WHERE tenant_id=t LOOP
  SELECT * INTO STRICT r FROM omnibook."ResourceServices" WHERE tenant_id=t AND id=a.resource_service_id;
  PERFORM omnibook.check_form(t,'APPOINTMENT',to_jsonb(a),false,r.service_id);
  SELECT count(*) count_rows,min(sequence_no) first_seq,max(sequence_no) last_seq INTO x FROM omnibook."AppointmentLogs" WHERE tenant_id=t AND appointment_id=a.id;
  IF x.count_rows=0 OR x.first_seq<>1 OR x.last_seq<>x.count_rows THEN RAISE EXCEPTION 'Invalid log sequence' USING ERRCODE='23514'; END IF;
  IF NOT EXISTS(SELECT 1 FROM omnibook."AppointmentLogs" WHERE tenant_id=t AND appointment_id=a.id AND sequence_no=1 AND from_status IS NULL AND to_status='PENDING') THEN RAISE EXCEPTION 'Missing creation event' USING ERRCODE='23514'; END IF;
  FOR v IN SELECT *,lag(to_status) OVER(ORDER BY sequence_no) prior,lag(changed_at) OVER(ORDER BY sequence_no) prior_time FROM omnibook."AppointmentLogs" WHERE tenant_id=t AND appointment_id=a.id LOOP
   IF v.sequence_no>1 AND (v.from_status IS DISTINCT FROM v.prior OR v.changed_at<v.prior_time OR NOT((v.from_status='PENDING' AND v.to_status IN ('CONFIRMED','CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER')) OR (v.from_status='CONFIRMED' AND v.to_status IN ('COMPLETED','NO_SHOW','CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER')))) THEN RAISE EXCEPTION 'Invalid status history' USING ERRCODE='23514'; END IF;
   IF v.to_status IN ('COMPLETED','NO_SHOW') AND v.changed_at<a.start_at+a.duration_at_booking*interval '1 minute' THEN RAISE EXCEPTION 'Premature history event' USING ERRCODE='23514'; END IF;
  END LOOP;
  IF v.to_status<>a.status THEN RAISE EXCEPTION 'Status and last event disagree' USING ERRCODE='23514'; END IF;
  IF a.replaces_appointment_id IS NOT NULL THEN
   IF NOT EXISTS(SELECT 1 FROM omnibook."Appointments" p WHERE p.tenant_id=t AND p.id=a.replaces_appointment_id AND p.customer_id=a.customer_id AND p.status IN ('CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER')) THEN RAISE EXCEPTION 'Invalid predecessor' USING ERRCODE='23514'; END IF;
   IF (SELECT max(changed_at) FROM omnibook."AppointmentLogs" WHERE tenant_id=t AND appointment_id=a.replaces_appointment_id)>(SELECT changed_at FROM omnibook."AppointmentLogs" WHERE tenant_id=t AND appointment_id=a.id AND sequence_no=1) THEN RAISE EXCEPTION 'Replacement predates cancellation' USING ERRCODE='23514'; END IF;
   WITH RECURSIVE walk AS(SELECT id,replaces_appointment_id,ARRAY[id] path,false cyclic FROM omnibook."Appointments" WHERE tenant_id=t AND id=a.id UNION ALL SELECT p.id,p.replaces_appointment_id,path||p.id,p.id=ANY(path) FROM walk w JOIN omnibook."Appointments" p ON p.tenant_id=t AND p.id=w.replaces_appointment_id WHERE NOT w.cyclic)
   SELECT coalesce(bool_or(cyclic),false) INTO cycle_found FROM walk;
   IF cycle_found THEN RAISE EXCEPTION 'Replacement cycle' USING ERRCODE='23514'; END IF;
  END IF;
  IF a.status NOT IN ('CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER') AND a.start_at+(a.duration_at_booking+a.buffer_at_booking)*interval '1 minute'>statement_timestamp() AND NOT omnibook.calendar_covers(t,r.resource_id,a.start_at,a.start_at+(a.duration_at_booking+a.buffer_at_booking)*interval '1 minute') THEN RAISE EXCEPTION 'Booking outside calendar or exception' USING ERRCODE='23514'; END IF;
 END LOOP;
 IF EXISTS(SELECT 1 FROM omnibook."Appointments" a JOIN omnibook."ResourceServices" ra ON (ra.tenant_id,ra.id)=(a.tenant_id,a.resource_service_id)
 JOIN omnibook."Appointments" b ON b.tenant_id=a.tenant_id AND b.id>a.id JOIN omnibook."ResourceServices" rb ON (rb.tenant_id,rb.id)=(b.tenant_id,b.resource_service_id)
 WHERE a.tenant_id=t AND ra.resource_id=rb.resource_id AND a.status NOT IN ('CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER') AND b.status NOT IN ('CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER') AND tstzrange(a.start_at,a.start_at+(a.duration_at_booking+a.buffer_at_booking)*interval '1 minute','[)') && tstzrange(b.start_at,b.start_at+(b.duration_at_booking+b.buffer_at_booking)*interval '1 minute','[)')) THEN RAISE EXCEPTION 'Resource booking overlap' USING ERRCODE='23514'; END IF;
END $$;

CREATE FUNCTION omnibook.deferred_check() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
#variable_conflict use_column
DECLARE j jsonb; t bigint; u bigint; scope text; provided text[]; row_data jsonb; owner_id bigint;
BEGIN
 j:=CASE WHEN TG_OP='DELETE' THEN to_jsonb(OLD) ELSE to_jsonb(NEW) END;
 t:=coalesce((j->>'tenant_id')::bigint,CASE WHEN TG_TABLE_NAME IN ('Tenants','TenantConfig') THEN (j->>'id')::bigint END);
 IF t IS NOT NULL THEN PERFORM omnibook.assert_tenant(t);
 ELSE FOR t IN SELECT id FROM omnibook."Tenants" ORDER BY id LOOP PERFORM omnibook.assert_tenant(t); END LOOP; END IF;
 IF TG_TABLE_NAME IN ('Customers','Providers','Services') AND TG_OP<>'DELETE' THEN
  scope:=CASE TG_TABLE_NAME WHEN 'Customers' THEN 'CUSTOMER' WHEN 'Providers' THEN 'PROVIDER' ELSE 'SERVICE' END;
  SELECT array_agg(n.key) INTO provided FROM jsonb_each(j) n WHERE TG_OP='INSERT' OR n.value IS DISTINCT FROM to_jsonb(OLD)->n.key;
  EXECUTE format('SELECT to_jsonb(p) FROM omnibook.%I p WHERE tenant_id=$1 AND id=$2',TG_TABLE_NAME) INTO row_data USING t,(j->>'id')::bigint;
  IF row_data IS NULL THEN RETURN NULL; END IF;
  j:=row_data;
  -- Contacts are collected by their own child-row checks.
  provided:=array_remove(array_remove(provided,'contact_phone'),'address');
  IF TG_OP='INSERT' THEN PERFORM omnibook.check_fields(t,scope,j,NULL,true); END IF;
  PERFORM omnibook.check_fields(t,scope,j,provided,false);
 ELSIF TG_TABLE_NAME IN ('CustomerPhones','CustomerAddresses','ProviderPhones') THEN
  scope:=CASE WHEN TG_TABLE_NAME='ProviderPhones' THEN 'PROVIDER' ELSE 'CUSTOMER' END;
  owner_id:=(j->>CASE WHEN scope='PROVIDER' THEN 'provider_id' ELSE 'customer_id' END)::bigint;
  EXECUTE format('SELECT to_jsonb(p) FROM omnibook.%I p WHERE tenant_id=$1 AND id=$2',CASE WHEN scope='PROVIDER' THEN 'Providers' ELSE 'Customers' END) INTO row_data USING t,owner_id;
  IF row_data IS NOT NULL THEN PERFORM omnibook.check_fields(t,scope,row_data,ARRAY[CASE WHEN TG_TABLE_NAME='CustomerAddresses' THEN 'address' ELSE 'contact_phone' END],false); END IF;
 END IF;
 RETURN NULL;
END $$;
