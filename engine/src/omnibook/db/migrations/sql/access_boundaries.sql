-- Preserve onboarding ownership and make deactivation revoke sessions permanently.
REVOKE INSERT, DELETE, UPDATE ON omnibook."TenantMemberships" FROM omnibook_app;
GRANT UPDATE(status, supervisor_membership_id) ON omnibook."TenantMemberships" TO omnibook_app;

CREATE FUNCTION omnibook.guard_profile_link() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,omnibook AS $$
BEGIN
 IF omnibook.ctx_user() IS NOT NULL
 AND ((TG_OP='INSERT' AND NEW.membership_id IS NOT NULL)
      OR (TG_OP='UPDATE' AND NEW.membership_id IS DISTINCT FROM OLD.membership_id))
 AND NOT omnibook.has_role(NEW.tenant_id,omnibook.ctx_user(),ARRAY['ADMIN']) THEN
  RAISE EXCEPTION 'Profile account links require administrator permission' USING ERRCODE='42501';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER b_profile_link BEFORE INSERT OR UPDATE ON omnibook."Customers"
 FOR EACH ROW EXECUTE FUNCTION omnibook.guard_profile_link();
CREATE TRIGGER b_profile_link BEFORE INSERT OR UPDATE ON omnibook."Providers"
 FOR EACH ROW EXECUTE FUNCTION omnibook.guard_profile_link();

CREATE FUNCTION omnibook.revoke_inactive_sessions() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,omnibook AS $$
BEGIN
 IF NEW.status='INACTIVE' AND OLD.status IS DISTINCT FROM NEW.status THEN
  IF TG_TABLE_NAME='Tenants' THEN
   UPDATE omnibook."AuthSessions" SET revoked_at=statement_timestamp()
    WHERE tenant_id=NEW.id AND revoked_at IS NULL;
  ELSIF TG_TABLE_NAME='Users' THEN
   UPDATE omnibook."AuthSessions" SET revoked_at=statement_timestamp()
    WHERE user_id=NEW.id AND revoked_at IS NULL;
  ELSE
   UPDATE omnibook."AuthSessions" SET revoked_at=statement_timestamp()
    WHERE tenant_id=NEW.tenant_id AND user_id=NEW.user_id AND revoked_at IS NULL;
  END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER c_revoke_sessions AFTER UPDATE OF status ON omnibook."Tenants"
 FOR EACH ROW EXECUTE FUNCTION omnibook.revoke_inactive_sessions();
CREATE TRIGGER c_revoke_sessions AFTER UPDATE OF status ON omnibook."Users"
 FOR EACH ROW EXECUTE FUNCTION omnibook.revoke_inactive_sessions();
CREATE TRIGGER c_revoke_sessions AFTER UPDATE OF status ON omnibook."TenantMemberships"
 FOR EACH ROW EXECUTE FUNCTION omnibook.revoke_inactive_sessions();

UPDATE omnibook."AuthSessions" s SET revoked_at=statement_timestamp()
WHERE s.revoked_at IS NULL AND (
 EXISTS(SELECT 1 FROM omnibook."Tenants" t WHERE t.id=s.tenant_id AND t.status='INACTIVE')
 OR EXISTS(SELECT 1 FROM omnibook."Users" u WHERE u.id=s.user_id AND u.status='INACTIVE')
 OR EXISTS(SELECT 1 FROM omnibook."TenantMemberships" m
           WHERE m.tenant_id=s.tenant_id AND m.user_id=s.user_id AND m.status='INACTIVE')
);

CREATE FUNCTION omnibook.guard_session_revocation() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,omnibook AS $$
BEGIN
 IF omnibook.ctx_user() IS NOT NULL AND OLD.revoked_at IS NOT NULL
 AND NEW.revoked_at IS NULL THEN
  RAISE EXCEPTION 'Session revocation is permanent' USING ERRCODE='42501';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER b_permanent_revocation BEFORE UPDATE ON omnibook."AuthSessions"
 FOR EACH ROW EXECUTE FUNCTION omnibook.guard_session_revocation();
REVOKE ALL ON FUNCTION omnibook.guard_profile_link(),omnibook.revoke_inactive_sessions(),
 omnibook.guard_session_revocation() FROM PUBLIC;

-- Internal booking validation projects only required fields to the trusted backend.
-- It does not change profile row policies or expose a profile through HTTP.
CREATE FUNCTION omnibook.booking_provider_fields(t bigint,customer bigint,pair bigint)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,omnibook AS $$
 SELECT coalesce(jsonb_object_agg(f.field_key,
  CASE WHEN f.field_key='contact_phone' THEN
   (SELECT coalesce(jsonb_agg(phone_number),'[]'::jsonb) FROM omnibook."ProviderPhones"
    WHERE tenant_id=t AND provider_id=p.id)
  ELSE to_jsonb(p)->f.field_key END) FILTER (WHERE f.field_key IS NOT NULL),'{}'::jsonb)
 FROM omnibook."ResourceServices" rs
 JOIN omnibook."Providers" p ON p.tenant_id=rs.tenant_id AND p.id=rs.resource_id
 LEFT JOIN omnibook."FieldPolicies" f ON f.tenant_id=t AND f.target_scope='PROVIDER' AND f.mode='REQUIRED'
 WHERE t=omnibook.ctx_tenant() AND omnibook.tenant_access()
 AND omnibook.can_book(t,customer,pair) AND rs.tenant_id=t AND rs.id=pair
 HAVING count(p.id)>0
$$;
REVOKE ALL ON FUNCTION omnibook.booking_provider_fields(bigint,bigint,bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION omnibook.booking_provider_fields(bigint,bigint,bigint) TO omnibook_app;
