-- Native PostgreSQL invariants; apply through the versioned migration.

SET LOCAL search_path = pg_catalog, omnibook;

CREATE FUNCTION omnibook.ctx_tenant() RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT nullif(current_setting('omnibook.tenant_id', true),'')::bigint
$$;
CREATE FUNCTION omnibook.ctx_user() RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT nullif(current_setting('omnibook.user_id', true),'')::bigint
$$;
CREATE FUNCTION omnibook.has_role(t bigint, u bigint, codes text[]) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
 SELECT EXISTS (SELECT 1 FROM omnibook."TenantMemberships" m
 JOIN omnibook."Users" u1 ON u1.id=m.user_id AND u1.status='ACTIVE'
 JOIN omnibook."MembershipRoles" mr ON (mr.tenant_id,mr.membership_id)=(m.tenant_id,m.id)
 JOIN omnibook."Roles" r ON r.id=mr.role_id
 WHERE m.tenant_id=t AND m.user_id=u AND m.status='ACTIVE' AND r.code=ANY(codes))
$$;
CREATE FUNCTION omnibook.tenant_access() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
 SELECT EXISTS (SELECT 1 FROM omnibook."TenantMemberships" m JOIN omnibook."Users" u ON u.id=m.user_id
 WHERE m.tenant_id=omnibook.ctx_tenant() AND m.user_id=omnibook.ctx_user()
 AND m.status='ACTIVE' AND u.status='ACTIVE')
$$;
CREATE FUNCTION omnibook.can_read_customer(t bigint,c bigint) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
 SELECT omnibook.has_role(t,omnibook.ctx_user(),ARRAY['ADMIN','RECEPTIONIST']) OR EXISTS (
 SELECT 1 FROM omnibook."Customers" x JOIN omnibook."TenantMemberships" m
 ON (m.tenant_id,m.id)=(x.tenant_id,x.membership_id)
 WHERE x.tenant_id=t AND x.id=c AND m.user_id=omnibook.ctx_user()) OR EXISTS (
 SELECT 1 FROM omnibook."Appointments" a JOIN omnibook."ResourceServices" rs ON (rs.tenant_id,rs.id)=(a.tenant_id,a.resource_service_id)
 JOIN omnibook."Providers" p ON (p.tenant_id,p.id)=(rs.tenant_id,rs.resource_id)
 JOIN omnibook."TenantMemberships" m ON (m.tenant_id,m.id)=(p.tenant_id,p.membership_id)
 WHERE a.tenant_id=t AND a.customer_id=c AND m.user_id=omnibook.ctx_user())
$$;
CREATE FUNCTION omnibook.can_read_appointment(t bigint,a bigint) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
 SELECT EXISTS (SELECT 1 FROM omnibook."Appointments" x WHERE x.tenant_id=t AND x.id=a
 AND (omnibook.has_role(t,omnibook.ctx_user(),ARRAY['ADMIN','RECEPTIONIST']) OR EXISTS (
 SELECT 1 FROM omnibook."Customers" c JOIN omnibook."TenantMemberships" m ON (m.tenant_id,m.id)=(c.tenant_id,c.membership_id)
 WHERE (c.tenant_id,c.id)=(x.tenant_id,x.customer_id) AND m.user_id=omnibook.ctx_user()) OR EXISTS (
 SELECT 1 FROM omnibook."ResourceServices" r JOIN omnibook."Providers" p ON (p.tenant_id,p.id)=(r.tenant_id,r.resource_id)
 JOIN omnibook."TenantMemberships" m ON (m.tenant_id,m.id)=(p.tenant_id,p.membership_id)
 WHERE (r.tenant_id,r.id)=(x.tenant_id,x.resource_service_id) AND m.user_id=omnibook.ctx_user())))
$$;

-- This narrowly scoped login lookup avoids granting SELECT on password hashes.
CREATE FUNCTION omnibook.lookup_login(login_name text)
RETURNS TABLE(id bigint,password_hash text,status text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
 SELECT u.id,u.password_hash,u.status FROM omnibook."Users" u WHERE u.username=login_name
$$;

-- Common local JSON Schema subset. Unknown validation keywords fail closed.
CREATE FUNCTION omnibook.json_matches(s jsonb,v jsonb,root_schema jsonb DEFAULT NULL,depth integer DEFAULT 0)
RETURNS boolean LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog, omnibook AS $$
#variable_conflict use_column
DECLARE k text; d jsonb; x jsonb; typ text; successes integer; p text[]; ref text;
BEGIN
 IF depth>32 THEN RETURN false; END IF;
 IF jsonb_typeof(s)='boolean' THEN RETURN s='true'::jsonb; END IF;
 IF jsonb_typeof(s)<>'object' THEN RETURN false; END IF;
 root_schema:=coalesce(root_schema,s);
 FOR k IN SELECT jsonb_object_keys(s) LOOP
  IF NOT k=ANY(ARRAY['$schema','$id','$defs','$ref','title','description','default','examples','type','properties','required','additionalProperties','items','minItems','maxItems','minLength','maxLength','minimum','maximum','enum','const','pattern','allOf','anyOf','oneOf','not']) THEN RETURN false; END IF;
 END LOOP;
 IF s ? '$ref' THEN
  ref:=s->>'$ref'; IF ref NOT LIKE '#/%' THEN RETURN false; END IF;
  SELECT array_agg(replace(replace(q,'~1','/'),'~0','~')) INTO p FROM unnest(string_to_array(substr(ref,3),'/')) q;
  d:=root_schema #> p; IF d IS NULL OR NOT omnibook.json_matches(d,v,root_schema,depth+1) THEN RETURN false; END IF;
 END IF;
 IF s ? 'type' THEN
  typ:=s->>'type';
  IF typ='integer' THEN IF jsonb_typeof(v)<>'number' OR (v::text)::numeric<>trunc((v::text)::numeric) THEN RETURN false; END IF;
  ELSIF typ NOT IN ('object','array','string','number','boolean','null') OR jsonb_typeof(v)<>typ THEN RETURN false; END IF;
 END IF;
 IF s ? 'enum' AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(s->'enum') z WHERE z=v) THEN RETURN false; END IF;
 IF s ? 'const' AND s->'const'<>v THEN RETURN false; END IF;
 IF jsonb_typeof(v)='object' THEN
  FOR k IN SELECT jsonb_array_elements_text(coalesce(s->'required','[]')) LOOP IF NOT v ? k THEN RETURN false; END IF; END LOOP;
  FOR k,x IN SELECT * FROM jsonb_each(v) LOOP
   IF coalesce(s->'properties','{}') ? k THEN
    IF NOT omnibook.json_matches(s->'properties'->k,x,root_schema,depth+1) THEN RETURN false; END IF;
   ELSIF s->'additionalProperties'='false'::jsonb THEN RETURN false;
   ELSIF jsonb_typeof(s->'additionalProperties')='object' AND NOT omnibook.json_matches(s->'additionalProperties',x,root_schema,depth+1) THEN RETURN false; END IF;
  END LOOP;
 END IF;
 IF jsonb_typeof(v)='array' THEN
  IF (s ? 'minItems' AND jsonb_array_length(v)<(s->>'minItems')::integer) OR (s ? 'maxItems' AND jsonb_array_length(v)>(s->>'maxItems')::integer) THEN RETURN false; END IF;
  IF s ? 'items' THEN FOR x IN SELECT jsonb_array_elements(v) LOOP IF NOT omnibook.json_matches(s->'items',x,root_schema,depth+1) THEN RETURN false; END IF; END LOOP; END IF;
 END IF;
 IF jsonb_typeof(v)='string' THEN
  k:=v #>> '{}';
  IF (s ? 'minLength' AND length(k)<(s->>'minLength')::integer) OR (s ? 'maxLength' AND length(k)>(s->>'maxLength')::integer) OR (s ? 'pattern' AND k !~ (s->>'pattern')) THEN RETURN false; END IF;
 END IF;
 IF jsonb_typeof(v)='number' THEN
  IF (s ? 'minimum' AND (v::text)::numeric<(s->>'minimum')::numeric) OR (s ? 'maximum' AND (v::text)::numeric>(s->>'maximum')::numeric) THEN RETURN false; END IF;
 END IF;
 FOREACH k IN ARRAY ARRAY['allOf','anyOf','oneOf'] LOOP
  IF s ? k THEN
   successes:=0; FOR d IN SELECT jsonb_array_elements(s->k) LOOP IF omnibook.json_matches(d,v,root_schema,depth+1) THEN successes:=successes+1; END IF; END LOOP;
   IF (k='allOf' AND successes<>jsonb_array_length(s->k)) OR (k='anyOf' AND successes=0) OR (k='oneOf' AND successes<>1) THEN RETURN false; END IF;
  END IF;
 END LOOP;
 IF s ? 'not' AND omnibook.json_matches(s->'not',v,root_schema,depth+1) THEN RETURN false; END IF;
 RETURN true;
END $$;

CREATE FUNCTION omnibook.local_boundary(w timestamp,z text) RETURNS timestamptz
LANGUAGE plpgsql STABLE SET search_path = pg_catalog, omnibook AS $$
#variable_conflict use_column
DECLARE u timestamptz:=w AT TIME ZONE z; h integer; sample timestamptz; candidate timestamptz; choices timestamptz[]:='{}'; off interval;
BEGIN
 FOREACH h IN ARRAY ARRAY[-48,-24,-12,-6,0,6,12,24,48] LOOP
  sample:=u+make_interval(hours=>h);off:=(sample AT TIME ZONE z)-(sample AT TIME ZONE 'UTC');
  candidate:=(w-off) AT TIME ZONE 'UTC';
  IF candidate AT TIME ZONE z=w AND NOT candidate=ANY(choices) THEN choices:=array_append(choices,candidate); END IF;
 END LOOP;
 IF cardinality(choices)<>1 THEN RAISE EXCEPTION 'Ambiguous or nonexistent local boundary' USING ERRCODE='23514'; END IF;
 RETURN choices[1];
END $$;

CREATE FUNCTION omnibook.calendar_covers(t bigint,r bigint,a timestamptz,b timestamptz) RETURNS boolean
LANGUAGE plpgsql STABLE SET search_path = pg_catalog, omnibook AS $$
#variable_conflict use_column
DECLARE z text; d date; s record; p record; working tstzmultirange:='{}'; piece tstzmultirange; sa timestamp; sb timestamp; pa timestamp; pb timestamp;
BEGIN
 SELECT timezone INTO STRICT z FROM omnibook."Tenants" WHERE id=t;
 IF a>=b OR b-a>interval '7 days' THEN RETURN false; END IF;
 FOR d IN SELECT generate_series((a AT TIME ZONE z)::date-1,(b AT TIME ZONE z)::date,interval '1 day')::date LOOP
  FOR s IN SELECT * FROM omnibook."WeeklySchedules" WHERE tenant_id=t AND resource_id=r AND weekday=(extract(dow FROM d)::integer+1)%7 AND valid_from<=d AND (valid_until IS NULL OR valid_until>=d) LOOP
   sa:=d+s.start_time;sb:=d+s.end_time+CASE WHEN s.end_time<s.start_time THEN interval '1 day' ELSE interval '0' END;
   piece:=tstzmultirange(tstzrange(omnibook.local_boundary(sa,z),omnibook.local_boundary(sb,z),'[)'));
   FOR p IN SELECT * FROM omnibook."ScheduleBreaks" WHERE tenant_id=t AND schedule_id=s.id LOOP
    pa:=d+p.start_time+CASE WHEN p.start_time<s.start_time THEN interval '1 day' ELSE interval '0' END;
    pb:=d+p.end_time+CASE WHEN p.start_time<s.start_time THEN interval '1 day' ELSE interval '0' END+CASE WHEN p.end_time<p.start_time THEN interval '1 day' ELSE interval '0' END;
    piece:=piece-tstzmultirange(tstzrange(omnibook.local_boundary(pa,z),omnibook.local_boundary(pb,z),'[)'));
   END LOOP;
   working:=working+piece;
  END LOOP;
 END LOOP;
 FOR p IN SELECT start_at,end_at FROM omnibook."ScheduleExceptions" WHERE tenant_id=t AND (resource_id=r OR resource_id IS NULL) AND start_at<b AND end_at>a LOOP
  working:=working-tstzmultirange(tstzrange(p.start_at,p.end_at,'[)'));
 END LOOP;
 RETURN working @> tstzrange(a,b,'[)');
END $$;

-- Generic serialization / immutability guard. Runtime services lock tenant first.
CREATE FUNCTION omnibook.guard_write() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
#variable_conflict use_column
DECLARE oldj jsonb; newj jsonb; t bigint; k text; family text;
BEGIN
 oldj:=CASE WHEN TG_OP<>'INSERT' THEN to_jsonb(OLD) ELSE '{}' END;
 newj:=CASE WHEN TG_OP<>'DELETE' THEN to_jsonb(NEW) ELSE '{}' END;
 IF TG_TABLE_NAME='Tenants' AND TG_OP<>'DELETE' AND oldj->'timezone' IS DISTINCT FROM newj->'timezone' THEN
  IF NOT EXISTS(SELECT 1 FROM pg_timezone_names WHERE name=newj->>'timezone') THEN RAISE EXCEPTION 'Unknown IANA timezone' USING ERRCODE='23514'; END IF;
 END IF;
 t:=coalesce((newj->>'tenant_id')::bigint,(oldj->>'tenant_id')::bigint,CASE WHEN TG_TABLE_NAME IN ('Tenants','TenantConfig') THEN coalesce((newj->>'id')::bigint,(oldj->>'id')::bigint) END);
 IF t IS NOT NULL THEN PERFORM id FROM omnibook."Tenants" WHERE id=t FOR UPDATE; END IF;
 IF TG_OP='UPDATE' AND (oldj->'tenant_id' IS DISTINCT FROM newj->'tenant_id' OR oldj->'id' IS DISTINCT FROM newj->'id') THEN RAISE EXCEPTION 'Primary identity is immutable' USING ERRCODE='23514'; END IF;
 IF TG_TABLE_NAME='AppointmentLogs' AND TG_OP<>'INSERT' THEN RAISE EXCEPTION 'History is append-only' USING ERRCODE='23514'; END IF;
 IF TG_TABLE_NAME='Appointments' THEN
  IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Booking history cannot be deleted' USING ERRCODE='23514'; END IF;
  IF TG_OP='UPDATE' AND oldj-'status' IS DISTINCT FROM newj-'status' THEN RAISE EXCEPTION 'Use a linked replacement to change booking facts' USING ERRCODE='23514'; END IF;
  IF TG_OP='INSERT' AND (NEW.status<>'PENDING' OR NEW.start_at<statement_timestamp()) THEN RAISE EXCEPTION 'New booking must be pending and not in the past' USING ERRCODE='23514'; END IF;
  IF TG_OP='UPDATE' AND OLD.status<>NEW.status THEN
   IF NOT ((OLD.status='PENDING' AND NEW.status IN ('CONFIRMED','CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER')) OR (OLD.status='CONFIRMED' AND NEW.status IN ('COMPLETED','NO_SHOW','CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER'))) THEN RAISE EXCEPTION 'Invalid status transition' USING ERRCODE='23514'; END IF;
   IF NEW.status IN ('COMPLETED','NO_SHOW') AND statement_timestamp()<NEW.start_at+NEW.duration_at_booking*interval '1 minute' THEN RAISE EXCEPTION 'Premature completion' USING ERRCODE='23514'; END IF;
  END IF;
 END IF;
 IF TG_TABLE_NAME='ResourceServices' AND EXISTS(SELECT 1 FROM omnibook."Appointments" a WHERE a.tenant_id=t AND a.resource_service_id=(oldj->>'id')::bigint) THEN
  IF TG_OP='DELETE' OR oldj->'resource_id' IS DISTINCT FROM newj->'resource_id' OR oldj->'service_id' IS DISTINCT FROM newj->'service_id' THEN RAISE EXCEPTION 'Used qualification is immutable' USING ERRCODE='23514'; END IF;
 END IF;
 IF TG_TABLE_NAME='BookingResources' AND TG_OP='UPDATE' AND oldj->'kind' IS DISTINCT FROM newj->'kind' AND EXISTS(SELECT 1 FROM omnibook."Appointments" a JOIN omnibook."ResourceServices" rs ON (rs.tenant_id,rs.id)=(a.tenant_id,a.resource_service_id) WHERE rs.tenant_id=t AND rs.resource_id=(oldj->>'id')::bigint) THEN RAISE EXCEPTION 'Booked resource kind is immutable' USING ERRCODE='23514'; END IF;
 IF TG_TABLE_NAME='FormSchemas' AND TG_OP<>'INSERT' AND oldj->>'status' IN ('PUBLISHED','RETIRED') THEN
  IF TG_OP='DELETE' OR oldj-'status' IS DISTINCT FROM newj-'status' OR NOT(newj->>'status'=oldj->>'status' OR (oldj->>'status'='PUBLISHED' AND newj->>'status'='RETIRED')) THEN RAISE EXCEPTION 'Published form version is immutable' USING ERRCODE='23514'; END IF;
 END IF;
 IF TG_TABLE_NAME='FormDefinitions' AND TG_OP<>'INSERT' AND oldj IS DISTINCT FROM newj AND EXISTS(SELECT 1 FROM omnibook."FormSchemas" v WHERE v.tenant_id=t AND v.schema_key=oldj->>'schema_key' AND v.status IN ('PUBLISHED','RETIRED')) THEN RAISE EXCEPTION 'Published form family is immutable' USING ERRCODE='23514'; END IF;
 RETURN CASE WHEN TG_OP='DELETE' THEN OLD ELSE NEW END;
END $$;

-- Appends an event; must be committed atomically with the corresponding status.
CREATE FUNCTION omnibook.add_event(t bigint,a bigint,previous text,next_state text,actor bigint,why text DEFAULT NULL)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
#variable_conflict use_column
DECLARE n bigint; when_at timestamptz;
BEGIN
 IF t IS DISTINCT FROM omnibook.ctx_tenant() OR NOT omnibook.tenant_access() OR actor IS DISTINCT FROM omnibook.ctx_user() OR NOT omnibook.can_read_appointment(t,a) THEN RAISE EXCEPTION 'Event access denied' USING ERRCODE='42501'; END IF;
 PERFORM omnibook.lock_tenant(t);
 PERFORM id FROM omnibook."Appointments" WHERE tenant_id=t AND id=a FOR UPDATE;
 SELECT coalesce(max(sequence_no),0)+1,greatest(clock_timestamp(),max(changed_at)) INTO n,when_at FROM omnibook."AppointmentLogs" WHERE tenant_id=t AND appointment_id=a;
 INSERT INTO omnibook."AppointmentLogs"(tenant_id,appointment_id,sequence_no,changed_at,from_status,to_status,actor_kind,actor_user_id,reason)
 VALUES(t,a,n,coalesce(when_at,clock_timestamp()),previous,next_state,CASE WHEN actor IS NULL THEN 'SYSTEM' ELSE 'HUMAN' END,actor,why);
END $$;
