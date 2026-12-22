CREATE TABLE omnibook."Invitations" (
 id uuid PRIMARY KEY,
 tenant_id bigint NOT NULL REFERENCES omnibook."Tenants"(id),
 issued_by bigint NOT NULL REFERENCES omnibook."Users"(id),
 username text NOT NULL,
 roles text[] NOT NULL,
 token_hash text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 expires_at timestamptz NOT NULL,
 used_at timestamptz,
 revoked_at timestamptz,
 CONSTRAINT uq_invitations_token_hash UNIQUE(token_hash),
 CONSTRAINT ck_invitations_hash CHECK(token_hash ~ '^[0-9a-f]{64}$'),
 CONSTRAINT ck_invitations_username CHECK(username ~ '^[a-z0-9][a-z0-9_.@+-]{2,127}$'),
 CONSTRAINT ck_invitations_roles CHECK(cardinality(roles) BETWEEN 1 AND 4 AND roles <@ ARRAY['ADMIN','RECEPTIONIST','PROVIDER','CUSTOMER']::text[] AND array_position(roles,NULL) IS NULL),
 CONSTRAINT ck_invitations_expiry CHECK(expires_at > created_at)
);
CREATE TABLE omnibook."AuthSessions" (
 id uuid PRIMARY KEY,
 tenant_id bigint NOT NULL REFERENCES omnibook."Tenants"(id),
 user_id bigint NOT NULL REFERENCES omnibook."Users"(id),
 access_jti uuid NOT NULL,
 refresh_hash text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 expires_at timestamptz NOT NULL,
 revoked_at timestamptz,
 CONSTRAINT uq_authsessions_jti UNIQUE(access_jti),
 CONSTRAINT uq_authsessions_refresh UNIQUE(refresh_hash),
 CONSTRAINT ck_authsessions_hash CHECK(refresh_hash ~ '^[0-9a-f]{64}$'),
 CONSTRAINT ck_authsessions_expiry CHECK(expires_at > created_at)
);
CREATE TABLE omnibook."ConsumedRefreshTokens" (
 token_hash text PRIMARY KEY,
 session_id uuid NOT NULL REFERENCES omnibook."AuthSessions"(id) ON DELETE CASCADE,
 consumed_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_consumedrefresh_session ON omnibook."ConsumedRefreshTokens"(session_id);
ALTER TABLE omnibook."Invitations" ENABLE ROW LEVEL SECURITY;
CREATE POLICY read_invitations ON omnibook."Invitations" FOR SELECT TO omnibook_app
 USING (tenant_id=omnibook.ctx_tenant() AND omnibook.tenant_access() AND omnibook.has_role(tenant_id,omnibook.ctx_user(),ARRAY['ADMIN']));
CREATE POLICY insert_invitations ON omnibook."Invitations" FOR INSERT TO omnibook_app
 WITH CHECK (tenant_id=omnibook.ctx_tenant() AND issued_by=omnibook.ctx_user() AND omnibook.tenant_access() AND omnibook.has_role(tenant_id,omnibook.ctx_user(),ARRAY['ADMIN']));
CREATE POLICY revoke_invitations ON omnibook."Invitations" FOR UPDATE TO omnibook_app
 USING (tenant_id=omnibook.ctx_tenant() AND omnibook.tenant_access() AND omnibook.has_role(tenant_id,omnibook.ctx_user(),ARRAY['ADMIN']))
 WITH CHECK (tenant_id=omnibook.ctx_tenant() AND omnibook.tenant_access() AND omnibook.has_role(tenant_id,omnibook.ctx_user(),ARRAY['ADMIN']));
GRANT SELECT,INSERT ON omnibook."Invitations" TO omnibook_app;
GRANT UPDATE(revoked_at) ON omnibook."Invitations" TO omnibook_app;
ALTER TABLE omnibook."AuthSessions" ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_sessions ON omnibook."AuthSessions" TO omnibook_app
 USING (tenant_id=omnibook.ctx_tenant() AND user_id=omnibook.ctx_user() AND omnibook.tenant_access())
 WITH CHECK (tenant_id=omnibook.ctx_tenant() AND user_id=omnibook.ctx_user() AND omnibook.tenant_access());
GRANT SELECT,INSERT ON omnibook."AuthSessions" TO omnibook_app;
GRANT UPDATE(revoked_at) ON omnibook."AuthSessions" TO omnibook_app;
REVOKE ALL ON omnibook."Invitations",omnibook."AuthSessions",omnibook."ConsumedRefreshTokens" FROM PUBLIC;

CREATE FUNCTION omnibook.auth_invitation_context(p_hash text)
RETURNS TABLE(login text,tenant bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,omnibook AS $$
 SELECT i.username,i.tenant_id FROM omnibook."Invitations" i
 JOIN omnibook."Tenants" t ON t.id=i.tenant_id AND t.status='ACTIVE'
 WHERE i.token_hash=p_hash AND i.used_at IS NULL AND i.revoked_at IS NULL
 AND i.expires_at>statement_timestamp() AND omnibook.has_role(i.tenant_id,i.issued_by,ARRAY['ADMIN'])
$$;

CREATE FUNCTION omnibook.auth_accept_invitation(p_hash text,p_expected_user bigint,p_encoded text)
RETURNS TABLE(tenant bigint,account bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,omnibook AS $$
DECLARE invitation omnibook."Invitations"; existing omnibook."Users"; member bigint;
BEGIN
 -- Account creation follows the same global/tenant lock order as provisioning.
 PERFORM pg_advisory_xact_lock(1749001,1);
 PERFORM id FROM omnibook."Tenants" ORDER BY id FOR UPDATE;
 SELECT * INTO invitation FROM omnibook."Invitations" WHERE token_hash=p_hash FOR UPDATE;
 IF NOT FOUND OR invitation.used_at IS NOT NULL OR invitation.revoked_at IS NOT NULL
 OR invitation.expires_at<=statement_timestamp()
 OR NOT EXISTS(SELECT 1 FROM omnibook."Tenants" WHERE id=invitation.tenant_id AND status='ACTIVE')
 OR NOT omnibook.has_role(invitation.tenant_id,invitation.issued_by,ARRAY['ADMIN']) THEN RETURN; END IF;
 SELECT * INTO existing FROM omnibook."Users" WHERE username=invitation.username FOR UPDATE;
 IF FOUND THEN
  IF existing.id IS DISTINCT FROM p_expected_user OR existing.password_hash IS DISTINCT FROM p_encoded OR existing.status<>'ACTIVE' THEN RETURN; END IF;
 ELSE
  IF p_expected_user IS NOT NULL THEN RETURN; END IF;
 END IF;
 IF existing.id IS NOT NULL AND EXISTS(SELECT 1 FROM omnibook."TenantMemberships" WHERE tenant_id=invitation.tenant_id AND user_id=existing.id) THEN RETURN; END IF;
 PERFORM set_config('omnibook.tenant_id','',true),set_config('omnibook.user_id','',true);
 IF existing.id IS NULL THEN
  INSERT INTO omnibook."Users"(username,password_hash,status) VALUES(invitation.username,p_encoded,'ACTIVE') RETURNING * INTO existing;
 END IF;
 INSERT INTO omnibook."TenantMemberships"(tenant_id,user_id,status) VALUES(invitation.tenant_id,existing.id,'ACTIVE') RETURNING id INTO member;
 INSERT INTO omnibook."MembershipRoles"(tenant_id,membership_id,role_id)
 SELECT invitation.tenant_id,member,r.id FROM omnibook."Roles" r WHERE r.code=ANY(invitation.roles);
 UPDATE omnibook."Invitations" SET used_at=statement_timestamp() WHERE id=invitation.id;
 RETURN QUERY SELECT invitation.tenant_id,existing.id;
END $$;

CREATE FUNCTION omnibook.auth_rotate_refresh(p_hash text,p_next_hash text,p_jti uuid)
RETURNS TABLE(tenant bigint,account bigint,accepted boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,omnibook AS $$
DECLARE s omnibook."AuthSessions"; target uuid;
BEGIN
 SELECT id INTO target FROM omnibook."AuthSessions" WHERE refresh_hash=p_hash;
 IF NOT FOUND THEN SELECT session_id INTO target FROM omnibook."ConsumedRefreshTokens" WHERE token_hash=p_hash; END IF;
 IF target IS NULL THEN RETURN; END IF;
 SELECT * INTO s FROM omnibook."AuthSessions" WHERE id=target FOR UPDATE;
 IF NOT FOUND THEN RETURN; END IF;
 IF s.refresh_hash<>p_hash THEN
  UPDATE omnibook."AuthSessions" SET revoked_at=coalesce(revoked_at,statement_timestamp()) WHERE id=s.id;
  RETURN QUERY SELECT s.tenant_id,s.user_id,false; RETURN;
 END IF;
 IF s.revoked_at IS NOT NULL OR s.expires_at<=statement_timestamp()
 OR NOT EXISTS(SELECT 1 FROM omnibook."Tenants" WHERE id=s.tenant_id AND status='ACTIVE')
 OR NOT omnibook.has_role(s.tenant_id,s.user_id,ARRAY['ADMIN','RECEPTIONIST','PROVIDER','CUSTOMER']) THEN
  RETURN QUERY SELECT s.tenant_id,s.user_id,false; RETURN;
 END IF;
 INSERT INTO omnibook."ConsumedRefreshTokens"(token_hash,session_id) VALUES(p_hash,s.id);
 UPDATE omnibook."AuthSessions" SET refresh_hash=p_next_hash,access_jti=p_jti WHERE id=s.id;
 RETURN QUERY SELECT s.tenant_id,s.user_id,true;
END $$;
REVOKE ALL ON FUNCTION omnibook.auth_invitation_context(text),omnibook.auth_accept_invitation(text,bigint,text),omnibook.auth_rotate_refresh(text,text,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION omnibook.auth_invitation_context(text),omnibook.auth_accept_invitation(text,bigint,text),omnibook.auth_rotate_refresh(text,text,uuid) TO omnibook_app;

CREATE FUNCTION omnibook.auth_login_guard(p_tenant bigint,p_user bigint,p_snapshot text)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,omnibook AS $$
DECLARE business_status text; account omnibook."Users";
BEGIN
 SELECT status INTO business_status FROM omnibook."Tenants" WHERE id=p_tenant FOR UPDATE;
 IF business_status IS DISTINCT FROM 'ACTIVE' THEN RETURN false; END IF;
 SELECT * INTO account FROM omnibook."Users" WHERE id=p_user FOR UPDATE;
 RETURN FOUND AND account.status='ACTIVE' AND account.password_hash=p_snapshot
 AND omnibook.has_role(p_tenant,p_user,ARRAY['ADMIN','RECEPTIONIST','PROVIDER','CUSTOMER']);
END $$;
CREATE FUNCTION omnibook.auth_username() RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,omnibook AS $$
 SELECT username FROM omnibook."Users" WHERE id=omnibook.ctx_user() AND omnibook.tenant_access()
$$;
CREATE FUNCTION omnibook.auth_change_password(p_snapshot text,p_encoded text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,omnibook AS $$
DECLARE account omnibook."Users"; actor bigint:=omnibook.ctx_user();
BEGIN
 IF actor IS NULL OR NOT omnibook.tenant_access() THEN RETURN false; END IF;
 PERFORM pg_advisory_xact_lock(1749001,1);
 PERFORM id FROM omnibook."Tenants" ORDER BY id FOR UPDATE;
 SELECT * INTO account FROM omnibook."Users" WHERE id=actor FOR UPDATE;
 IF NOT FOUND OR account.status<>'ACTIVE' OR account.password_hash<>p_snapshot THEN RETURN false; END IF;
 UPDATE omnibook."Users" SET password_hash=p_encoded WHERE id=actor;
 UPDATE omnibook."AuthSessions" SET revoked_at=coalesce(revoked_at,statement_timestamp()) WHERE user_id=actor;
 RETURN true;
END $$;
REVOKE ALL ON FUNCTION omnibook.auth_login_guard(bigint,bigint,text),omnibook.auth_username(),omnibook.auth_change_password(text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION omnibook.auth_login_guard(bigint,bigint,text),omnibook.auth_username(),omnibook.auth_change_password(text,text) TO omnibook_app;
