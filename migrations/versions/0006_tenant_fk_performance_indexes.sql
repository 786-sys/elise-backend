-- Child-side indexes for tenant-scoped foreign keys.
-- These support joins, parent deletes/updates and organization-scoped CRM lookups.
CREATE INDEX IF NOT EXISTS idx_appointments_org_conversation_fk
  ON public.appointments (organization_id, conversation_id);
CREATE INDEX IF NOT EXISTS idx_appointments_org_customer_fk
  ON public.appointments (organization_id, customer_id);
CREATE INDEX IF NOT EXISTS idx_contact_points_org_customer_fk
  ON public.contact_points (organization_id, customer_id);
CREATE INDEX IF NOT EXISTS idx_conversations_org_customer_fk
  ON public.conversations (organization_id, customer_id);
CREATE INDEX IF NOT EXISTS idx_crm_activities_org_customer_fk
  ON public.crm_activities (organization_id, customer_id);
CREATE INDEX IF NOT EXISTS idx_crm_appointments_org_customer_fk
  ON public.crm_appointments (organization_id, customer_id);
CREATE INDEX IF NOT EXISTS idx_crm_appointments_org_property_fk
  ON public.crm_appointments (organization_id, property_id);
CREATE INDEX IF NOT EXISTS idx_crm_appointments_org_unit_fk
  ON public.crm_appointments (organization_id, unit_id);
CREATE INDEX IF NOT EXISTS idx_crm_customer_preferences_org_customer_fk
  ON public.crm_customer_preferences (organization_id, customer_id);
CREATE INDEX IF NOT EXISTS idx_crm_leads_org_customer_fk
  ON public.crm_leads (organization_id, customer_id);
CREATE INDEX IF NOT EXISTS idx_crm_tasks_org_customer_fk
  ON public.crm_tasks (organization_id, customer_id);
CREATE INDEX IF NOT EXISTS idx_crm_units_org_property_fk
  ON public.crm_units (organization_id, property_id);
CREATE INDEX IF NOT EXISTS idx_messages_org_conversation_fk
  ON public.messages (organization_id, conversation_id);
CREATE INDEX IF NOT EXISTS idx_organization_invitations_invited_by_fk
  ON public.organization_invitations (invited_by);
CREATE INDEX IF NOT EXISTS idx_organizations_owner_user_id_fk
  ON public.organizations (owner_user_id);
