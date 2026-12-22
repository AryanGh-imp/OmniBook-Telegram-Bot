-- Narrow owner helpers: no caller-controlled table names or SQL fragments.

CREATE FUNCTION omnibook.serialize_statement() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,omnibook AS $$
#variable_conflict use_column
DECLARE t bigint;
BEGIN
 IF TG_TABLE_NAME IN ('Users','Roles') OR omnibook.ctx_user() IS NULL THEN
  FOR t IN SELECT id FROM omnibook."Tenants" ORDER BY id LOOP
   PERFORM id FROM omnibook."Tenants" WHERE id=t FOR UPDATE;
  END LOOP;
 ELSE
  PERFORM omnibook.lock_tenant(omnibook.ctx_tenant());
 END IF;
 RETURN NULL;
END $$;

CREATE FUNCTION omnibook.lock_booking_rows(t bigint,c bigint,resources bigint[],appointments bigint[])
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,omnibook AS $$
#variable_conflict use_column
DECLARE i bigint;
BEGIN
 PERFORM omnibook.lock_tenant(t);
 IF NOT omnibook.can_read_customer(t,c) THEN RAISE EXCEPTION 'Customer access denied' USING ERRCODE='42501'; END IF;
 PERFORM id FROM omnibook."Customers" WHERE tenant_id=t AND id=c FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'Customer missing' USING ERRCODE='23503'; END IF;
 FOR i IN SELECT DISTINCT unnest(resources) ORDER BY 1 LOOP
  PERFORM id FROM omnibook."BookingResources" WHERE tenant_id=t AND id=i FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Resource missing' USING ERRCODE='23503'; END IF;
 END LOOP;
 FOR i IN SELECT DISTINCT unnest(appointments) ORDER BY 1 LOOP
  IF NOT omnibook.can_read_appointment(t,i) THEN RAISE EXCEPTION 'Booking access denied' USING ERRCODE='42501'; END IF;
  PERFORM id FROM omnibook."Appointments" WHERE tenant_id=t AND id=i AND customer_id=c FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Booking missing' USING ERRCODE='23503'; END IF;
 END LOOP;
END $$;

CREATE FUNCTION omnibook.slot_available(t bigint,pair_id bigint,a timestamptz,b timestamptz)
RETURNS boolean LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,omnibook AS $$
#variable_conflict use_column
DECLARE r bigint; expected interval;
BEGIN
 IF t IS DISTINCT FROM omnibook.ctx_tenant() OR NOT omnibook.tenant_access() THEN RAISE EXCEPTION 'Tenant access denied' USING ERRCODE='42501'; END IF;
 SELECT rs.resource_id,(s.duration_minutes+s.buffer_time_minutes)*interval '1 minute'
 INTO r,expected FROM omnibook."ResourceServices" rs
 JOIN omnibook."Services" s ON (s.tenant_id,s.id)=(rs.tenant_id,rs.service_id)
 JOIN omnibook."BookingResources" br ON (br.tenant_id,br.id)=(rs.tenant_id,rs.resource_id)
 JOIN omnibook."Tenants" te ON te.id=rs.tenant_id
 JOIN omnibook."TenantConfig" cfg ON cfg.id=te.id
 WHERE rs.tenant_id=t AND rs.id=pair_id AND rs.status='ACTIVE' AND s.status='ACTIVE'
 AND br.status='ACTIVE' AND te.status='ACTIVE'
 AND (br.kind<>'STAFF' OR cfg.enabled_modules->>'providers'='true');
 IF NOT FOUND OR NOT isfinite(a) OR NOT isfinite(b) OR a<statement_timestamp() OR b-a<>expected THEN RETURN false; END IF;
 RETURN omnibook.calendar_covers(t,r,a,b) AND NOT EXISTS(
  SELECT 1 FROM omnibook."Appointments" x JOIN omnibook."ResourceServices" rs ON (rs.tenant_id,rs.id)=(x.tenant_id,x.resource_service_id)
  WHERE x.tenant_id=t AND rs.resource_id=r AND x.status NOT IN ('CANCELLED_BY_CUSTOMER','CANCELLED_BY_PROVIDER')
  AND tstzrange(x.start_at,x.start_at+(x.duration_at_booking+x.buffer_at_booking)*interval '1 minute','[)') && tstzrange(a,b,'[)'));
END $$;
