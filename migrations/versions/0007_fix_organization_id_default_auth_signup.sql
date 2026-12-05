-- Ensure auth signup can create new tenant organizations when there is no
-- unclaimed demo workspace. The original table was created without an ID
-- default, while the signup trigger relied on one.
ALTER TABLE public.organizations
  ALTER COLUMN id SET DEFAULT pg_catalog.gen_random_uuid();

CREATE OR REPLACE FUNCTION private.handle_new_auth_user()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO ''
AS $function$
DECLARE
  v_org_id uuid;
  v_requested_name text;
  v_org_name text;
  v_slug text;
BEGIN
  v_requested_name := nullif(pg_catalog.btrim(new.raw_user_meta_data->>'organization_name'), '');

  -- First signup claims the existing demo workspace so its seeded CRM data remains intact.
  SELECT o.id INTO v_org_id
  FROM public.organizations o
  WHERE o.owner_user_id IS NULL
    AND NOT EXISTS (
      SELECT 1 FROM public.organization_members m
      WHERE m.organization_id = o.id
    )
  ORDER BY o.created_at
  LIMIT 1
  FOR UPDATE;

  IF v_org_id IS NOT NULL THEN
    UPDATE public.organizations
       SET owner_user_id = new.id,
           name = coalesce(v_requested_name, name),
           updated_at = pg_catalog.now()
     WHERE id = v_org_id;
  ELSE
    v_org_id := pg_catalog.gen_random_uuid();
    v_org_name := coalesce(
      v_requested_name,
      nullif(pg_catalog.split_part(coalesce(new.email, ''), '@', 1), ''),
      'New'
    );
    IF v_requested_name IS NULL THEN
      v_org_name := v_org_name || '''s Workspace';
    END IF;
    v_slug := 'org-' || pg_catalog.substr(pg_catalog.replace(pg_catalog.gen_random_uuid()::text, '-', ''), 1, 20);

    INSERT INTO public.organizations(id, name, slug, owner_user_id, status)
    VALUES (v_org_id, v_org_name, v_slug, new.id, 'active');
  END IF;

  INSERT INTO public.organization_members(organization_id, user_id, role, status)
  VALUES (v_org_id, new.id, 'owner', 'active')
  ON CONFLICT (organization_id, user_id) DO NOTHING;

  INSERT INTO public.user_profiles(user_id, email, display_name)
  VALUES (
    new.id,
    new.email,
    coalesce(
      nullif(pg_catalog.btrim(new.raw_user_meta_data->>'full_name'), ''),
      nullif(pg_catalog.btrim(new.raw_user_meta_data->>'name'), '')
    )
  )
  ON CONFLICT (user_id) DO UPDATE
    SET email = excluded.email,
        display_name = coalesce(excluded.display_name, public.user_profiles.display_name),
        updated_at = pg_catalog.now();

  RETURN new;
END;
$function$;
