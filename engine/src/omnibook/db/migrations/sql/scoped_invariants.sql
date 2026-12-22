-- Target deferred invariant checks to the changed rows and indexed lookups.
-- The tenant-wide assert_tenant() remains available for explicit full validation,
-- but everyday writes validate only the invariants their rows can affect.

CREATE INDEX ix_schedulebreaks_schedule ON omnibook."ScheduleBreaks" (tenant_id, schedule_id);
CREATE INDEX ix_appointment_tenant_time ON omnibook."Appointments" (tenant_id, start_at);

CREATE FUNCTION omnibook.check_tenant_core(t bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
DECLARE active boolean;
BEGIN
 IF NOT EXISTS(SELECT 1 FROM omnibook."Tenants" WHERE id=t) THEN RETURN; END IF;
 IF NOT EXISTS(SELECT 1 FROM omnibook."TenantConfig" WHERE id=t) THEN
  RAISE EXCEPTION 'Missing tenant configuration' USING ERRCODE='23514';
 END IF;
 SELECT status='ACTIVE' INTO active FROM omnibook."Tenants" WHERE id=t;
 IF active AND NOT EXISTS(
  SELECT 1 FROM omnibook."TenantMemberships" m
  JOIN omnibook."MembershipRoles" mr ON (mr.tenant_id,mr.membership_id)=(m.tenant_id,m.id)
  JOIN omnibook."Roles" r ON r.id=mr.role_id AND r.code='ADMIN'
  JOIN omnibook."Users" u ON u.id=m.user_id AND u.status='ACTIVE'
  WHERE m.tenant_id=t AND m.status='ACTIVE')
 THEN
  RAISE EXCEPTION 'Active tenant needs active administrator login' USING ERRCODE='23514';
 END IF;
END $$;

CREATE FUNCTION omnibook.check_membership(t bigint, mid bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
DECLARE cycle_found boolean;
BEGIN
 IF NOT EXISTS(SELECT 1 FROM omnibook."TenantMemberships" WHERE tenant_id=t AND id=mid) THEN RETURN; END IF;
 IF NOT EXISTS(SELECT 1 FROM omnibook."MembershipRoles" WHERE tenant_id=t AND membership_id=mid) THEN
  RAISE EXCEPTION 'Membership needs at least one role' USING ERRCODE='23514';
 END IF;
 WITH RECURSIVE walk AS (
  SELECT id, supervisor_membership_id, ARRAY[id] path, false cyclic
  FROM omnibook."TenantMemberships" WHERE tenant_id=t AND id=mid
  UNION ALL
  SELECT m.id, m.supervisor_membership_id, w.path||m.id, m.id=ANY(w.path)
  FROM walk w JOIN omnibook."TenantMemberships" m
   ON m.tenant_id=t AND m.id=w.supervisor_membership_id
  WHERE NOT w.cyclic)
 SELECT coalesce(bool_or(cyclic),false) INTO cycle_found FROM walk;
 IF cycle_found THEN
  RAISE EXCEPTION 'Supervisor cycle' USING ERRCODE='23514';
 END IF;
END $$;

CREATE FUNCTION omnibook.check_membership_profiles(t bigint, mid bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
BEGIN
 IF EXISTS(
  SELECT 1 FROM omnibook."Customers" c
  WHERE c.tenant_id=t AND c.membership_id=mid
  AND NOT EXISTS(SELECT 1 FROM omnibook."MembershipRoles" mr
   JOIN omnibook."Roles" ro ON ro.id=mr.role_id
   WHERE mr.tenant_id=t AND mr.membership_id=c.membership_id AND ro.code='CUSTOMER'))
 OR EXISTS(
  SELECT 1 FROM omnibook."Providers" p
  WHERE p.tenant_id=t AND p.membership_id=mid
  AND NOT EXISTS(SELECT 1 FROM omnibook."MembershipRoles" mr
   JOIN omnibook."Roles" ro ON ro.id=mr.role_id
   WHERE mr.tenant_id=t AND mr.membership_id=p.membership_id AND ro.code='PROVIDER'))
 THEN
  RAISE EXCEPTION 'Profile login role mismatch' USING ERRCODE='23514';
 END IF;
END $$;

CREATE FUNCTION omnibook.check_form_selection(t bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
DECLARE fs jsonb; k text; j jsonb; p record;
BEGIN
 SELECT form_selection INTO fs FROM omnibook."TenantConfig" WHERE id=t;
 IF NOT FOUND THEN RETURN; END IF;
 FOR k,j IN SELECT * FROM jsonb_each(fs) LOOP
  IF k='services' THEN
   IF jsonb_typeof(j)<>'object' OR EXISTS(
    SELECT 1 FROM jsonb_each(j) e
    WHERE jsonb_typeof(e.value)<>'string' OR e.key !~ '^[1-9][0-9]*$')
   THEN
    RAISE EXCEPTION 'Invalid service form selection type' USING ERRCODE='23514';
   END IF;
   FOR p IN SELECT key,value FROM jsonb_each_text(j) LOOP
    IF NOT EXISTS(
     SELECT 1 FROM omnibook."FormDefinitions" f JOIN omnibook."FormSchemas" v USING(tenant_id,schema_key)
     WHERE f.tenant_id=t AND f.schema_key=p.value AND f.target_scope='APPOINTMENT'
      AND f.service_id=p.key::bigint AND v.status='PUBLISHED')
    THEN
     RAISE EXCEPTION 'Invalid service form selection' USING ERRCODE='23514';
    END IF;
   END LOOP;
  ELSIF jsonb_typeof(j)<>'string' OR k NOT IN ('CUSTOMER','PROVIDER','APPOINTMENT') OR NOT EXISTS(
   SELECT 1 FROM omnibook."FormDefinitions" f JOIN omnibook."FormSchemas" v USING(tenant_id,schema_key)
   WHERE f.tenant_id=t AND f.schema_key=j #>> '{}' AND f.target_scope=k
    AND f.service_id IS NULL AND v.status='PUBLISHED')
  THEN
   RAISE EXCEPTION 'Invalid general form selection' USING ERRCODE='23514';
  END IF;
 END LOOP;
END $$;

CREATE FUNCTION omnibook.check_config(t bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
DECLARE cfg record; k text; j jsonb; p record; module text;
BEGIN
 SELECT * INTO cfg FROM omnibook."TenantConfig" WHERE id=t;
 IF NOT FOUND THEN RETURN; END IF;
 PERFORM omnibook.check_tenant_core(t);
 FOR k,j IN SELECT * FROM jsonb_each(cfg.enabled_modules) LOOP
  IF NOT k=ANY(omnibook.module_keys()) OR jsonb_typeof(j)<>'boolean' THEN
   RAISE EXCEPTION 'Invalid enabled module' USING ERRCODE='23514';
  END IF;
 END LOOP;
 IF cfg.booking_policy ? 'active_booking_limit' AND (
  jsonb_typeof(cfg.booking_policy->'active_booking_limit')<>'number'
  OR (cfg.booking_policy->>'active_booking_limit')::numeric<>trunc((cfg.booking_policy->>'active_booking_limit')::numeric)
  OR (cfg.booking_policy->>'active_booking_limit')::numeric<1) THEN
  RAISE EXCEPTION 'Invalid booking limit' USING ERRCODE='23514';
 END IF;
 IF cfg.booking_policy ? 'cancellation_hours' AND (
  jsonb_typeof(cfg.booking_policy->'cancellation_hours')<>'number'
  OR (cfg.booking_policy->>'cancellation_hours')::numeric<0) THEN
  RAISE EXCEPTION 'Invalid cancellation hours' USING ERRCODE='23514';
 END IF;
 FOR p IN SELECT * FROM omnibook."FieldPolicies" WHERE tenant_id=t AND mode='REQUIRED' LOOP
  module:=omnibook.field_module(p.target_scope,p.field_key);
  IF module IS NOT NULL AND cfg.enabled_modules->>module IS DISTINCT FROM 'true' THEN
   RAISE EXCEPTION 'Required field in disabled module' USING ERRCODE='23514';
  END IF;
 END LOOP;
 PERFORM omnibook.check_form_selection(t);
END $$;

CREATE FUNCTION omnibook.check_field_policy(t bigint, row_data jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
DECLARE cfg jsonb; scope text:=row_data->>'target_scope'; field text:=row_data->>'field_key';
 rules jsonb:=coalesce(row_data->'validation_rules','{}'::jsonb); mode text:=row_data->>'mode';
 k text; j jsonb; module text;
BEGIN
 SELECT enabled_modules INTO cfg FROM omnibook."TenantConfig" WHERE id=t;
 IF NOT FOUND THEN RAISE EXCEPTION 'Missing tenant configuration' USING ERRCODE='23514'; END IF;
 IF NOT omnibook.field_registry()->scope ? field THEN
  RAISE EXCEPTION 'Unknown standard field' USING ERRCODE='23514';
 END IF;
 module:=omnibook.field_module(scope,field);
 IF mode='REQUIRED' AND module IS NOT NULL AND cfg->>module IS DISTINCT FROM 'true' THEN
  RAISE EXCEPTION 'Required field in disabled module' USING ERRCODE='23514';
 END IF;
 FOR k IN SELECT jsonb_object_keys(rules) LOOP
  IF NOT k=ANY(ARRAY['pattern','min_length','max_length','min_items','max_items','minimum','maximum','enum','not_future','schema']) THEN
   RAISE EXCEPTION 'Unknown field rule' USING ERRCODE='23514';
  END IF;
 END LOOP;
 FOR k,j IN SELECT * FROM jsonb_each(rules) LOOP
  IF k IN ('min_length','max_length','min_items','max_items') THEN
   IF jsonb_typeof(j)<>'number' THEN RAISE EXCEPTION 'Invalid size rule' USING ERRCODE='23514'; END IF;
   IF (j::text)::numeric<0 OR (j::text)::numeric<>trunc((j::text)::numeric) OR (j::text)::numeric>2147483647 THEN
    RAISE EXCEPTION 'Invalid size rule' USING ERRCODE='23514';
   END IF;
  ELSIF k IN ('minimum','maximum') AND jsonb_typeof(j)<>'number' THEN
   RAISE EXCEPTION 'Invalid numeric rule' USING ERRCODE='23514';
  ELSIF k='not_future' AND jsonb_typeof(j)<>'boolean' THEN
   RAISE EXCEPTION 'Invalid date rule' USING ERRCODE='23514';
  ELSIF k='enum' THEN
   IF jsonb_typeof(j)<>'array' THEN RAISE EXCEPTION 'Invalid enum rule' USING ERRCODE='23514'; END IF;
   IF jsonb_array_length(j)=0 THEN RAISE EXCEPTION 'Empty enum rule' USING ERRCODE='23514'; END IF;
  END IF;
 END LOOP;
 FOREACH k IN ARRAY ARRAY['min_length','min_items','minimum'] LOOP
  module:=CASE k WHEN 'min_length' THEN 'max_length' WHEN 'min_items' THEN 'max_items' ELSE 'maximum' END;
  IF rules ? k AND rules ? module AND (rules->>k)::numeric>(rules->>module)::numeric THEN
   RAISE EXCEPTION 'Contradictory field rules' USING ERRCODE='23514';
  END IF;
 END LOOP;
 IF rules ? 'pattern' THEN
  IF jsonb_typeof(rules->'pattern')<>'string' THEN RAISE EXCEPTION 'Invalid pattern rule' USING ERRCODE='23514'; END IF;
  PERFORM '' ~ (rules->>'pattern');
 END IF;
 IF rules ? 'schema' AND NOT omnibook.schema_supported(rules->'schema') THEN
  RAISE EXCEPTION 'Unsupported field schema' USING ERRCODE='23514';
 END IF;
END $$;

CREATE FUNCTION omnibook.check_resource_providers(t bigint, rid bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
DECLARE kind text; n bigint; expected bigint;
BEGIN
 SELECT br.kind INTO kind FROM omnibook."BookingResources" br WHERE br.tenant_id=t AND br.id=rid;
 IF kind IS NULL THEN RETURN; END IF;
 SELECT count(*) INTO n FROM omnibook."Providers" WHERE tenant_id=t AND id=rid;
 expected:=CASE kind WHEN 'STAFF' THEN 1 ELSE 0 END;
 IF n<>expected THEN
  RAISE EXCEPTION 'Invalid resource/provider cardinality' USING ERRCODE='23514';
 END IF;
END $$;

CREATE FUNCTION omnibook.check_schedule_breaks(t bigint, sid bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
DECLARE s record; p record; first_at numeric; last_at numeric; pa numeric; pb numeric;
 intervals numrange[]:='{}';
BEGIN
 SELECT * INTO s FROM omnibook."WeeklySchedules" WHERE tenant_id=t AND id=sid;
 IF NOT FOUND THEN RETURN; END IF;
 first_at:=extract(epoch FROM s.start_time);
 last_at:=extract(epoch FROM s.end_time)+CASE WHEN s.end_time<s.start_time THEN 86400 ELSE 0 END;
 FOR p IN SELECT * FROM omnibook."ScheduleBreaks" WHERE tenant_id=t AND schedule_id=sid LOOP
  pa:=extract(epoch FROM p.start_time)+CASE WHEN p.start_time<s.start_time THEN 86400 ELSE 0 END;
  pb:=extract(epoch FROM p.end_time)+CASE WHEN p.end_time<s.start_time THEN 86400 ELSE 0 END
   +CASE WHEN p.end_time<p.start_time THEN 86400 ELSE 0 END;
  IF pa<first_at OR pb>last_at OR pa>=pb OR EXISTS(SELECT 1 FROM unnest(intervals) i WHERE i && numrange(pa,pb,'[)')) THEN
   RAISE EXCEPTION 'Invalid or overlapping break' USING ERRCODE='23514';
  END IF;
  intervals:=array_append(intervals,numrange(pa,pb,'[)'));
 END LOOP;
END $$;

CREATE FUNCTION omnibook.check_schedule_overlap(t bigint, sid bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
DECLARE s omnibook."WeeklySchedules"; q omnibook."WeeklySchedules";
BEGIN
 SELECT * INTO s FROM omnibook."WeeklySchedules" WHERE tenant_id=t AND id=sid;
 IF NOT FOUND THEN RETURN; END IF;
 FOR q IN SELECT * FROM omnibook."WeeklySchedules"
   WHERE tenant_id=t AND resource_id=s.resource_id AND id<>s.id LOOP
  IF EXISTS(
   SELECT 1 FROM generate_series(greatest(s.valid_from,q.valid_from)-1,greatest(s.valid_from,q.valid_from)+8,interval '1 day') d
   CROSS JOIN generate_series(-1,1) delta
   WHERE (extract(dow FROM d)::integer+1)%7=s.weekday
    AND (extract(dow FROM d+delta*interval '1 day')::integer+1)%7=q.weekday
    AND d::date>=s.valid_from AND (s.valid_until IS NULL OR d::date<=s.valid_until)
    AND (d+delta*interval '1 day')::date>=q.valid_from
    AND (q.valid_until IS NULL OR (d+delta*interval '1 day')::date<=q.valid_until)
    AND tsrange(d::date+s.start_time,d::date+s.end_time+CASE WHEN s.end_time<s.start_time THEN interval '1 day' ELSE interval '0' END,'[)')
     && tsrange((d+delta*interval '1 day')::date+q.start_time,
        (d+delta*interval '1 day')::date+q.end_time+CASE WHEN q.end_time<q.start_time THEN interval '1 day' ELSE interval '0' END,'[)'))
  THEN
   RAISE EXCEPTION 'Overlapping weekly schedules' USING ERRCODE='23514';
  END IF;
 END LOOP;
END $$;

CREATE FUNCTION omnibook.check_resource_calendar(t bigint, r bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
DECLARE rec record; occ interval;
BEGIN
 IF r IS NULL THEN RETURN; END IF;
 FOR rec IN
  SELECT ap.start_at,ap.duration_at_booking,ap.buffer_at_booking
  FROM omnibook."Appointments" ap
  JOIN omnibook."ResourceServices" rs ON (rs.tenant_id,rs.id)=(ap.tenant_id,ap.resource_service_id)
  WHERE ap.tenant_id=t AND rs.resource_id=r
   AND ap.status NOT IN ('CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER')
   AND ap.start_at+(ap.duration_at_booking+ap.buffer_at_booking)*interval '1 minute'>statement_timestamp()
 LOOP
  occ:=(rec.duration_at_booking+rec.buffer_at_booking)*interval '1 minute';
  IF NOT omnibook.calendar_covers(t,r,rec.start_at,rec.start_at+occ) THEN
   RAISE EXCEPTION 'Booking outside calendar or exception' USING ERRCODE='23514';
  END IF;
 END LOOP;
END $$;

CREATE FUNCTION omnibook.check_tenant_calendar(t bigint, r bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
DECLARE rec record; occ interval;
BEGIN
 FOR rec IN
  SELECT ap.start_at,ap.duration_at_booking,ap.buffer_at_booking,rs.resource_id
  FROM omnibook."Appointments" ap
  JOIN omnibook."ResourceServices" rs ON (rs.tenant_id,rs.id)=(ap.tenant_id,ap.resource_service_id)
  WHERE ap.tenant_id=t AND (r IS NULL OR rs.resource_id=r)
   AND ap.status NOT IN ('CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER')
   AND ap.start_at+(ap.duration_at_booking+ap.buffer_at_booking)*interval '1 minute'>statement_timestamp()
 LOOP
  occ:=(rec.duration_at_booking+rec.buffer_at_booking)*interval '1 minute';
  IF NOT omnibook.calendar_covers(t,rec.resource_id,rec.start_at,rec.start_at+occ) THEN
   RAISE EXCEPTION 'Booking outside calendar or exception' USING ERRCODE='23514';
  END IF;
 END LOOP;
END $$;

CREATE FUNCTION omnibook.check_exception(t bigint, e_resource bigint, e_start timestamptz, e_end timestamptz)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
DECLARE rec record; occ interval;
BEGIN
 FOR rec IN
  SELECT ap.start_at,ap.duration_at_booking,ap.buffer_at_booking,rs.resource_id
  FROM omnibook."Appointments" ap
  JOIN omnibook."ResourceServices" rs ON (rs.tenant_id,rs.id)=(ap.tenant_id,ap.resource_service_id)
  WHERE ap.tenant_id=t
   AND (e_resource IS NULL OR rs.resource_id=e_resource)
   AND ap.status NOT IN ('CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER')
   AND ap.start_at<e_end
   AND ap.start_at+(ap.duration_at_booking+ap.buffer_at_booking)*interval '1 minute'>e_start
   AND ap.start_at+(ap.duration_at_booking+ap.buffer_at_booking)*interval '1 minute'>statement_timestamp()
 LOOP
  occ:=(rec.duration_at_booking+rec.buffer_at_booking)*interval '1 minute';
  IF NOT omnibook.calendar_covers(t,rec.resource_id,rec.start_at,rec.start_at+occ) THEN
   RAISE EXCEPTION 'Booking outside calendar or exception' USING ERRCODE='23514';
  END IF;
 END LOOP;
END $$;

CREATE FUNCTION omnibook.check_appointment(t bigint, aid bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
DECLARE a omnibook."Appointments"; r record; v record; x record;
 occ interval; last_status text; cycle_found boolean; succ bigint;
BEGIN
 SELECT * INTO a FROM omnibook."Appointments" WHERE tenant_id=t AND id=aid;
 IF NOT FOUND THEN RETURN; END IF;
 SELECT * INTO STRICT r FROM omnibook."ResourceServices" WHERE tenant_id=t AND id=a.resource_service_id;
 PERFORM omnibook.check_form(t,'APPOINTMENT',to_jsonb(a),false,r.service_id);
 SELECT count(*) count_rows,min(sequence_no) first_seq,max(sequence_no) last_seq INTO x
  FROM omnibook."AppointmentLogs" WHERE tenant_id=t AND appointment_id=aid;
 IF x.count_rows=0 OR x.first_seq<>1 OR x.last_seq<>x.count_rows THEN
  RAISE EXCEPTION 'Invalid log sequence' USING ERRCODE='23514';
 END IF;
 IF NOT EXISTS(SELECT 1 FROM omnibook."AppointmentLogs"
  WHERE tenant_id=t AND appointment_id=aid AND sequence_no=1
   AND from_status IS NULL AND to_status='PENDING') THEN
  RAISE EXCEPTION 'Missing creation event' USING ERRCODE='23514';
 END IF;
 FOR v IN SELECT *,lag(to_status) OVER(ORDER BY sequence_no) prior,
   lag(changed_at) OVER(ORDER BY sequence_no) prior_time
  FROM omnibook."AppointmentLogs" WHERE tenant_id=t AND appointment_id=aid LOOP
  IF v.sequence_no>1 AND (v.from_status IS DISTINCT FROM v.prior OR v.changed_at<v.prior_time
   OR NOT((v.from_status='PENDING' AND v.to_status IN ('CONFIRMED','CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER'))
    OR (v.from_status='CONFIRMED' AND v.to_status IN ('COMPLETED','NO_SHOW','CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER')))) THEN
   RAISE EXCEPTION 'Invalid status history' USING ERRCODE='23514';
  END IF;
  IF v.to_status IN ('COMPLETED','NO_SHOW')
   AND v.changed_at<a.start_at+a.duration_at_booking*interval '1 minute' THEN
   RAISE EXCEPTION 'Premature history event' USING ERRCODE='23514';
  END IF;
 END LOOP;
 SELECT to_status INTO last_status FROM omnibook."AppointmentLogs"
  WHERE tenant_id=t AND appointment_id=aid ORDER BY sequence_no DESC LIMIT 1;
 IF last_status<>a.status THEN
  RAISE EXCEPTION 'Status and last event disagree' USING ERRCODE='23514';
 END IF;
 IF a.replaces_appointment_id IS NOT NULL THEN
  IF NOT EXISTS(SELECT 1 FROM omnibook."Appointments" p
   WHERE p.tenant_id=t AND p.id=a.replaces_appointment_id AND p.customer_id=a.customer_id
    AND p.status IN ('CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER')) THEN
   RAISE EXCEPTION 'Invalid predecessor' USING ERRCODE='23514';
  END IF;
  IF (SELECT max(changed_at) FROM omnibook."AppointmentLogs"
      WHERE tenant_id=t AND appointment_id=a.replaces_appointment_id) >
     (SELECT changed_at FROM omnibook."AppointmentLogs"
      WHERE tenant_id=t AND appointment_id=aid AND sequence_no=1) THEN
   RAISE EXCEPTION 'Replacement predates cancellation' USING ERRCODE='23514';
  END IF;
  WITH RECURSIVE walk AS(
   SELECT p.id,p.replaces_appointment_id,ARRAY[p.id] path,false cyclic
   FROM omnibook."Appointments" p WHERE p.tenant_id=t AND p.id=aid
   UNION ALL
   SELECT p.id,p.replaces_appointment_id,w.path||p.id,p.id=ANY(w.path)
   FROM walk w JOIN omnibook."Appointments" p ON p.tenant_id=t AND p.id=w.replaces_appointment_id
   WHERE NOT w.cyclic)
  SELECT coalesce(bool_or(cyclic),false) INTO cycle_found FROM walk;
  IF cycle_found THEN
   RAISE EXCEPTION 'Replacement cycle' USING ERRCODE='23514';
  END IF;
 END IF;
 SELECT y.id INTO succ FROM omnibook."Appointments" y
  WHERE y.tenant_id=t AND y.replaces_appointment_id=aid;
 IF FOUND AND (SELECT max(changed_at) FROM omnibook."AppointmentLogs"
               WHERE tenant_id=t AND appointment_id=aid) >
              (SELECT changed_at FROM omnibook."AppointmentLogs"
               WHERE tenant_id=t AND appointment_id=succ AND sequence_no=1) THEN
  RAISE EXCEPTION 'Replacement predates cancellation' USING ERRCODE='23514';
 END IF;
 occ:=(a.duration_at_booking+a.buffer_at_booking)*interval '1 minute';
 IF a.status NOT IN ('CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER')
  AND a.start_at+occ>statement_timestamp()
  AND NOT omnibook.calendar_covers(t,r.resource_id,a.start_at,a.start_at+occ) THEN
  RAISE EXCEPTION 'Booking outside calendar or exception' USING ERRCODE='23514';
 END IF;
 IF a.status NOT IN ('CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER') AND EXISTS(
  SELECT 1 FROM omnibook."ResourceServices" rs
  JOIN omnibook."Appointments" b ON b.tenant_id=rs.tenant_id AND b.resource_service_id=rs.id
  WHERE rs.tenant_id=t AND rs.resource_id=r.resource_id
   AND b.id<>a.id
   AND b.status NOT IN ('CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER')
   AND b.start_at>=a.start_at-interval '10080 minutes'
   AND b.start_at<a.start_at+occ
   AND b.start_at+(b.duration_at_booking+b.buffer_at_booking)*interval '1 minute'>a.start_at)
 THEN
  RAISE EXCEPTION 'Resource booking overlap' USING ERRCODE='23514';
 END IF;
END $$;

CREATE OR REPLACE FUNCTION omnibook.deferred_check() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
#variable_conflict use_column
DECLARE oldj jsonb; newj jsonb; j jsonb; t bigint; uid bigint; mid bigint; mids bigint[];
 scope text; provided text[]; row_data jsonb; owner_id bigint; owner_col text;
BEGIN
 oldj:=CASE WHEN TG_OP<>'INSERT' THEN to_jsonb(OLD) ELSE '{}' END;
 newj:=CASE WHEN TG_OP<>'DELETE' THEN to_jsonb(NEW) ELSE '{}' END;
 j:=CASE WHEN TG_OP='DELETE' THEN oldj ELSE newj END;
 t:=coalesce((j->>'tenant_id')::bigint,
      CASE WHEN TG_TABLE_NAME IN ('Tenants','TenantConfig') THEN (j->>'id')::bigint END);

 IF TG_TABLE_NAME='Tenants' THEN
  PERFORM omnibook.check_tenant_core(CASE WHEN TG_OP='DELETE' THEN OLD.id ELSE NEW.id END);
  IF TG_OP='UPDATE' AND NEW.timezone IS DISTINCT FROM OLD.timezone THEN
   PERFORM omnibook.check_tenant_calendar(NEW.id,NULL);
  END IF;
  RETURN NULL;
 END IF;
 IF TG_TABLE_NAME='TenantConfig' THEN
  IF TG_OP='DELETE' THEN
   PERFORM omnibook.check_tenant_core(OLD.id);
  ELSE
   PERFORM omnibook.check_config(NEW.id);
  END IF;
  RETURN NULL;
 END IF;
 IF TG_TABLE_NAME='Users' THEN
  uid:=CASE WHEN TG_OP='DELETE' THEN OLD.id ELSE NEW.id END;
  FOR t IN SELECT DISTINCT m.tenant_id FROM omnibook."TenantMemberships" m WHERE m.user_id=uid LOOP
   PERFORM omnibook.check_tenant_core(t);
  END LOOP;
  RETURN NULL;
 END IF;
 IF TG_TABLE_NAME='Roles' THEN
  FOR t IN SELECT id FROM omnibook."Tenants" ORDER BY id LOOP
   PERFORM omnibook.check_tenant_core(t);
   IF EXISTS(
    SELECT 1 FROM omnibook."Customers" c
    WHERE c.tenant_id=t AND c.membership_id IS NOT NULL
    AND NOT EXISTS(SELECT 1 FROM omnibook."MembershipRoles" mr JOIN omnibook."Roles" ro ON ro.id=mr.role_id
     WHERE mr.tenant_id=t AND mr.membership_id=c.membership_id AND ro.code='CUSTOMER'))
   OR EXISTS(
    SELECT 1 FROM omnibook."Providers" p
    WHERE p.tenant_id=t AND p.membership_id IS NOT NULL
    AND NOT EXISTS(SELECT 1 FROM omnibook."MembershipRoles" mr JOIN omnibook."Roles" ro ON ro.id=mr.role_id
     WHERE mr.tenant_id=t AND mr.membership_id=p.membership_id AND ro.code='PROVIDER'))
   THEN
    RAISE EXCEPTION 'Profile login role mismatch' USING ERRCODE='23514';
   END IF;
  END LOOP;
  RETURN NULL;
 END IF;
 IF TG_TABLE_NAME='TenantMemberships' THEN
  IF TG_OP='DELETE' THEN
   PERFORM omnibook.check_tenant_core(OLD.tenant_id);
  ELSE
   PERFORM omnibook.check_tenant_core(NEW.tenant_id);
   PERFORM omnibook.check_membership(NEW.tenant_id,NEW.id);
  END IF;
  RETURN NULL;
 END IF;
 IF TG_TABLE_NAME='MembershipRoles' THEN
  IF TG_OP='DELETE' THEN
   t:=OLD.tenant_id; mids:=ARRAY[OLD.membership_id];
  ELSE
   t:=NEW.tenant_id; mids:=ARRAY[NEW.membership_id];
   IF TG_OP='UPDATE' AND OLD.membership_id IS DISTINCT FROM NEW.membership_id THEN
    mids:=array_append(mids,OLD.membership_id);
   END IF;
  END IF;
  PERFORM omnibook.check_tenant_core(t);
  FOREACH mid IN ARRAY mids LOOP
   IF EXISTS(SELECT 1 FROM omnibook."TenantMemberships" WHERE tenant_id=t AND id=mid) THEN
    IF NOT EXISTS(SELECT 1 FROM omnibook."MembershipRoles" WHERE tenant_id=t AND membership_id=mid) THEN
     RAISE EXCEPTION 'Membership needs at least one role' USING ERRCODE='23514';
    END IF;
    PERFORM omnibook.check_membership_profiles(t,mid);
   END IF;
  END LOOP;
  RETURN NULL;
 END IF;
 IF TG_TABLE_NAME='FieldPolicies' THEN
  IF TG_OP<>'DELETE' THEN PERFORM omnibook.check_field_policy(t,newj); END IF;
  RETURN NULL;
 END IF;
 IF TG_TABLE_NAME IN ('FormDefinitions','FormSchemas') THEN
  PERFORM omnibook.check_form_selection(t);
  RETURN NULL;
 END IF;
 IF TG_TABLE_NAME='BookingResources' THEN
  IF TG_OP<>'DELETE' THEN PERFORM omnibook.check_resource_providers(t,NEW.id); END IF;
  IF TG_OP<>'INSERT' THEN PERFORM omnibook.check_resource_providers(t,OLD.id); END IF;
  RETURN NULL;
 END IF;
 IF TG_TABLE_NAME='Providers' AND TG_OP='DELETE' THEN
  PERFORM omnibook.check_resource_providers(t,OLD.id);
  RETURN NULL;
 END IF;
 IF TG_TABLE_NAME IN ('Customers','Providers','Services') AND TG_OP<>'DELETE' THEN
  scope:=CASE TG_TABLE_NAME WHEN 'Customers' THEN 'CUSTOMER' WHEN 'Providers' THEN 'PROVIDER' ELSE 'SERVICE' END;
  SELECT array_agg(n.key) INTO provided FROM jsonb_each(newj) n
   WHERE TG_OP='INSERT' OR n.value IS DISTINCT FROM oldj->n.key;
  EXECUTE format('SELECT to_jsonb(p) FROM omnibook.%I p WHERE tenant_id=$1 AND id=$2',TG_TABLE_NAME)
   INTO row_data USING t,(j->>'id')::bigint;
  IF row_data IS NULL THEN RETURN NULL; END IF;
  j:=row_data;
  provided:=array_remove(array_remove(provided,'contact_phone'),'address');
  IF TG_OP='INSERT' THEN PERFORM omnibook.check_fields(t,scope,j,NULL,true); END IF;
  PERFORM omnibook.check_fields(t,scope,j,provided,false);
  IF TG_TABLE_NAME IN ('Customers','Providers') THEN
   IF j->>'membership_id' IS NOT NULL AND NOT EXISTS(
    SELECT 1 FROM omnibook."MembershipRoles" mr JOIN omnibook."Roles" ro ON ro.id=mr.role_id
    WHERE mr.tenant_id=t AND mr.membership_id=(j->>'membership_id')::bigint
     AND ro.code=CASE TG_TABLE_NAME WHEN 'Customers' THEN 'CUSTOMER' ELSE 'PROVIDER' END)
   THEN
    RAISE EXCEPTION 'Profile login role mismatch' USING ERRCODE='23514';
   END IF;
   PERFORM omnibook.check_form(t,scope,j,false);
  END IF;
  IF TG_TABLE_NAME='Providers' THEN
   PERFORM omnibook.check_resource_providers(t,(j->>'id')::bigint);
  END IF;
  RETURN NULL;
 END IF;
 IF TG_TABLE_NAME IN ('CustomerPhones','CustomerAddresses','ProviderPhones') THEN
  scope:=CASE WHEN TG_TABLE_NAME='ProviderPhones' THEN 'PROVIDER' ELSE 'CUSTOMER' END;
  owner_col:=CASE WHEN scope='PROVIDER' THEN 'provider_id' ELSE 'customer_id' END;
  FOR owner_id IN SELECT DISTINCT x FROM unnest(
   CASE WHEN TG_OP='DELETE' THEN ARRAY[(oldj->>owner_col)::bigint]
        WHEN TG_OP='UPDATE' THEN ARRAY[(oldj->>owner_col)::bigint,(newj->>owner_col)::bigint]
        ELSE ARRAY[(newj->>owner_col)::bigint] END) AS u(x)
   WHERE x IS NOT NULL LOOP
   EXECUTE format('SELECT to_jsonb(p) FROM omnibook.%I p WHERE tenant_id=$1 AND id=$2',
    CASE WHEN scope='PROVIDER' THEN 'Providers' ELSE 'Customers' END)
    INTO row_data USING t,owner_id;
   IF row_data IS NOT NULL THEN
    PERFORM omnibook.check_fields(t,scope,row_data,
     ARRAY[CASE WHEN TG_TABLE_NAME='CustomerAddresses' THEN 'address' ELSE 'contact_phone' END],false);
   END IF;
  END LOOP;
  RETURN NULL;
 END IF;
 IF TG_TABLE_NAME='WeeklySchedules' THEN
  IF TG_OP='DELETE' THEN
   PERFORM omnibook.check_resource_calendar(t,OLD.resource_id);
   RETURN NULL;
  END IF;
  PERFORM omnibook.check_schedule_breaks(t,NEW.id);
  PERFORM omnibook.check_schedule_overlap(t,NEW.id);
  IF TG_OP='UPDATE' THEN
   PERFORM omnibook.check_resource_calendar(t,OLD.resource_id);
   IF NEW.resource_id IS DISTINCT FROM OLD.resource_id THEN
    PERFORM omnibook.check_resource_calendar(t,NEW.resource_id);
   END IF;
  END IF;
  RETURN NULL;
 END IF;
 IF TG_TABLE_NAME='ScheduleBreaks' THEN
  IF TG_OP='DELETE' THEN RETURN NULL; END IF;
  PERFORM omnibook.check_schedule_breaks(t,NEW.schedule_id);
  PERFORM omnibook.check_resource_calendar(t,
   (SELECT resource_id FROM omnibook."WeeklySchedules" WHERE tenant_id=t AND id=NEW.schedule_id));
  RETURN NULL;
 END IF;
 IF TG_TABLE_NAME='ScheduleExceptions' THEN
  IF TG_OP='DELETE' THEN RETURN NULL; END IF;
  PERFORM omnibook.check_exception(t,NEW.resource_id,NEW.start_at,NEW.end_at);
  RETURN NULL;
 END IF;
 IF TG_TABLE_NAME='Appointments' THEN
  IF TG_OP<>'DELETE' THEN PERFORM omnibook.check_appointment(t,NEW.id); END IF;
  RETURN NULL;
 END IF;
 IF TG_TABLE_NAME='AppointmentLogs' THEN
  IF TG_OP<>'DELETE' THEN PERFORM omnibook.check_appointment(t,NEW.appointment_id); END IF;
  RETURN NULL;
 END IF;
 RETURN NULL;
END $$;

REVOKE ALL ON FUNCTION omnibook.check_tenant_core(bigint),omnibook.check_membership(bigint,bigint),
 omnibook.check_membership_profiles(bigint,bigint),omnibook.check_form_selection(bigint),
 omnibook.check_config(bigint),omnibook.check_field_policy(bigint,jsonb),
 omnibook.check_resource_providers(bigint,bigint),omnibook.check_schedule_breaks(bigint,bigint),
 omnibook.check_schedule_overlap(bigint,bigint),omnibook.check_resource_calendar(bigint,bigint),
 omnibook.check_tenant_calendar(bigint,bigint),omnibook.check_exception(bigint,bigint,timestamptz,timestamptz),
 omnibook.check_appointment(bigint,bigint) FROM PUBLIC;
