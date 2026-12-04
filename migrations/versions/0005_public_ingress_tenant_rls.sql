-- ELISE AI: secure public enquiry processing within tenant RLS.
-- app.public_ingress can only be set by the backend using its private DB connection.
CREATE OR REPLACE FUNCTION private.is_public_ingress()
RETURNS boolean LANGUAGE sql STABLE SECURITY INVOKER SET search_path = '' AS $function$
  SELECT
    COALESCE(pg_catalog.current_setting('app.public_ingress', true) = 'true', false)
    AND (SELECT auth.uid()) IS NULL
    AND NULLIF(pg_catalog.current_setting('app.current_organization_id', true), '') IS NOT NULL;
$function$;

REVOKE ALL ON FUNCTION private.is_public_ingress() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION private.is_public_ingress() TO authenticated;

DO $migration$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'customers','contact_points','conversations','messages','appointments',
    'crm_leads','crm_customer_preferences','crm_activities','crm_appointments',
    'crm_properties','crm_units','knowledge_chunks'
  ] LOOP
    EXECUTE format('DROP POLICY IF EXISTS public_ingress_select ON public.%I', t);
    EXECUTE format(
      'CREATE POLICY public_ingress_select ON public.%I FOR SELECT TO authenticated USING (
        organization_id = (SELECT NULLIF(pg_catalog.current_setting(''app.current_organization_id'', true), '''')::uuid)
        AND (SELECT private.is_public_ingress())
      )', t
    );
  END LOOP;

  FOREACH t IN ARRAY ARRAY[
    'customers','contact_points','conversations','messages','appointments',
    'crm_leads','crm_customer_preferences','crm_activities','crm_appointments'
  ] LOOP
    EXECUTE format('DROP POLICY IF EXISTS public_ingress_insert ON public.%I', t);
    EXECUTE format(
      'CREATE POLICY public_ingress_insert ON public.%I FOR INSERT TO authenticated WITH CHECK (
        organization_id = (SELECT NULLIF(pg_catalog.current_setting(''app.current_organization_id'', true), '''')::uuid)
        AND (SELECT private.is_public_ingress())
      )', t
    );
  END LOOP;

  FOREACH t IN ARRAY ARRAY[
    'customers','conversations','crm_leads','crm_customer_preferences'
  ] LOOP
    EXECUTE format('DROP POLICY IF EXISTS public_ingress_update ON public.%I', t);
    EXECUTE format(
      'CREATE POLICY public_ingress_update ON public.%I FOR UPDATE TO authenticated
       USING (
         organization_id = (SELECT NULLIF(pg_catalog.current_setting(''app.current_organization_id'', true), '''')::uuid)
         AND (SELECT private.is_public_ingress())
       )
       WITH CHECK (
         organization_id = (SELECT NULLIF(pg_catalog.current_setting(''app.current_organization_id'', true), '''')::uuid)
         AND (SELECT private.is_public_ingress())
       )', t
    );
  END LOOP;
END
$migration$;

DROP INDEX IF EXISTS public.idx_appointments_confirmed_resource_slot;
DROP INDEX IF EXISTS public.idx_messages_external_id;
