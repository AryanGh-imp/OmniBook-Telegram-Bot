-- Runtime access also requires the business itself to be active.
CREATE OR REPLACE FUNCTION omnibook.tenant_access() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, omnibook AS $$
 SELECT EXISTS (
  SELECT 1 FROM omnibook."TenantMemberships" m
  JOIN omnibook."Users" u ON u.id=m.user_id AND u.status='ACTIVE'
  JOIN omnibook."Tenants" t ON t.id=m.tenant_id AND t.status='ACTIVE'
  WHERE m.tenant_id=omnibook.ctx_tenant() AND m.user_id=omnibook.ctx_user()
  AND m.status='ACTIVE')
$$;
REVOKE ALL ON FUNCTION omnibook.tenant_access() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION omnibook.tenant_access() TO omnibook_app;
