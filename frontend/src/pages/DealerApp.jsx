import { useCallback, useEffect, useMemo, useState } from 'react';
import { NavLink, Route, Routes, useLocation } from 'react-router-dom';
import { Activity, ArrowDownRight, ArrowRight, ArrowUpRight, Bell, BookOpen, Building2, CalendarDays, CheckCircle2, ChevronDown, ChevronLeft, ChevronRight, CircleHelp, Clock3, Command, FileText, Filter, Headphones, Inbox, LayoutDashboard, LogOut, Mail, MapPin, Menu, MessageCircle, MoreHorizontal, Plus, Search, Settings, ShieldCheck, Sparkles, Users, X, Mic, RefreshCw, CircleDot, ExternalLink, UploadCloud, Phone, SlidersHorizontal } from 'lucide-react';
import Brand from '../components/Brand.jsx';
import { api } from '../lib/api.js';
import { useAuth } from '../auth/AuthProvider.jsx';
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis } from 'recharts';

const initialOrganizations = [
  { id: 'harborline', name: 'Harborline Realty', plan: 'Growth', initials: 'HR', color: '#6b65d9' },
  { id: 'northstar', name: 'Northstar Properties', plan: 'Demo workspace', initials: 'NP', color: '#bf835a' },
];
const navGroups = [
  { label: 'WORKSPACE', items: [
    { to: '/dealer', label: 'Overview', icon: LayoutDashboard, end: true },
    { to: '/dealer/inbox', label: 'AI Inbox', icon: Inbox, badge: 'Live' },
    { to: '/dealer/leads', label: 'Customers & leads', icon: Users },
  ]},
  { label: 'PROPERTY OPERATIONS', items: [
    { to: '/dealer/properties', label: 'Properties', icon: Building2 },
    { to: '/dealer/appointments', label: 'Appointments', icon: CalendarDays },
    { to: '/dealer/tasks', label: 'Tasks', icon: CheckCircle2 },
  ]},
  { label: 'AI PLATFORM', items: [
    { to: '/dealer/knowledge', label: 'Knowledge base', icon: BookOpen },
    { to: '/dealer/channels', label: 'Channels & integrations', icon: Activity },
    { to: '/dealer/settings', label: 'Organization settings', icon: Settings },
  ]},
];
const money = (v) => v == null ? '—' : `₹${Number(v).toLocaleString('en-IN')}`;
const dateLabel = (value) => value ? new Date(value).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) : 'Not scheduled';

function useLoad(loader, deps = []) {
  const [state, setState] = useState({ data: null, loading: true, error: '' });
  const refresh = useCallback(async () => {
    setState((s) => ({ ...s, loading: true, error: '' }));
    try { setState({ data: await loader(), loading: false, error: '' }); }
    catch (error) { setState({ data: null, loading: false, error: error.message }); }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => { refresh(); }, [refresh]);
  return { ...state, refresh };
}

function Header({ title, subtitle, onMenu, organizationName }) {
  const { user, signOut } = useAuth();
  return <header className="dealer-header"><button className="mobile-menu" onClick={onMenu}><Menu size={20}/></button><div><div className="header-kicker">{organizationName ? organizationName.toUpperCase() : 'YOUR ORGANIZATION'} / WORKSPACE</div><h1>{title}</h1><p>{subtitle}</p></div><div className="header-actions"><button className="header-icon" title="Search"><Search size={18}/></button><button className="header-icon notification" title="Notifications"><Bell size={18}/><i/></button><button className="header-icon" title={`Sign out ${user?.email || ''}`} onClick={signOut}><LogOut size={18}/></button><div className="header-avatar">{(user?.email || 'HR').slice(0,2).toUpperCase()}</div></div></header>;
}

function StatCard({ label, value, change, icon: Icon, tint, foot }) {
  return <article className="stat-card"><div className="stat-top"><span>{label}</span><span className={`stat-icon ${tint}`}><Icon size={18}/></span></div><div className="stat-value">{value ?? '—'}</div><div className="stat-foot">{change && <span className="stat-change"><ArrowUpRight size={13}/>{change}</span>}<span>{foot || 'Updated just now'}</span></div></article>;
}

function OverviewPage() {
  const dash = useLoad(api.dashboard, []);
  const leads = useLoad(() => api.leads('?limit=6'), []);
  const conversations = useLoad(api.conversations, []);
  const kpis = dash.data?.kpis || {};
  const recent = dash.data?.recent_activity || [];
  const leadItems = leads.data?.items || [];
  const chartData = useMemo(() => {
    const pipeline = dash.data?.pipeline || [];
    const stages = ['new', 'contacted', 'qualified', 'tour_scheduled', 'proposal', 'negotiation', 'won'];
    const values = Object.fromEntries(pipeline.map((item) => [item.stage, item.count]));
    return stages.map((stage, i) => ({ day: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'][i], leads: values[stage] || 0 }));
  }, [dash.data]);
  return <div className="dealer-content">
    <div className="welcome-banner"><div><span className="welcome-chip"><Sparkles size={13}/> ELISE AI IS ON</span><h2>Good morning, team.</h2><p>Your AI receptionist is handling incoming enquiries. Here's what is happening across your workspace.</p><div className="welcome-actions"><NavLink to="/dealer/inbox" className="button button-white button-small">Open AI inbox <ArrowRight size={15}/></NavLink><NavLink to="/dealer/leads" className="welcome-text-link">View all leads <ArrowUpRight size={14}/></NavLink></div></div><div className="banner-art"><div className="banner-ring ring-one"/><div className="banner-ring ring-two"/><div className="banner-orb"><Sparkles size={33}/></div><div className="banner-floating"><span className="live-pulse"/> Elise is responding</div></div></div>
    {dash.loading ? <div className="loading-panel">Loading workspace metrics…</div> : dash.error ? <div className="error-panel">Could not load dashboard: {dash.error}</div> : <div className="stats-grid"><StatCard label="Total leads" value={kpis.total_leads} change="CRM" icon={Users} tint="purple" foot="Across all channels"/><StatCard label="Active pipeline" value={kpis.active_leads} icon={Activity} tint="blue" foot="In progress"/><StatCard label="Available units" value={`${kpis.available_units ?? 0} / ${kpis.total_units ?? 0}`} icon={Building2} tint="green" foot="Connected inventory"/><StatCard label="Upcoming viewings" value={kpis.upcoming_appointments} icon={CalendarDays} tint="orange" foot="Confirmed appointments"/></div>}
    <div className="overview-grid"><section className="panel chart-panel"><div className="panel-heading"><div><h3>Lead pipeline</h3><p>Current distribution by stage</p></div><button className="select-pill">This workspace <ChevronDown size={14}/></button></div><div className="chart-wrap">{dash.loading ? <div className="empty-state">Loading chart…</div> : <ResponsiveContainer width="100%" height="100%"><AreaChart data={chartData} margin={{ top: 15, right: 12, left: -22, bottom: 0 }}><defs><linearGradient id="leadFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#8278e8" stopOpacity={0.27}/><stop offset="100%" stopColor="#8278e8" stopOpacity={0.01}/></linearGradient></defs><CartesianGrid stroke="#edf0f6" vertical={false}/><XAxis dataKey="day" axisLine={false} tickLine={false} tick={{ fill: '#98a0b2', fontSize: 11 }}/><Tooltip contentStyle={{ border: '1px solid #e9ebf2', borderRadius: 12, boxShadow: '0 12px 30px #19213b15' }}/><Area type="monotone" dataKey="leads" stroke="#776fe1" strokeWidth={2.5} fill="url(#leadFill)"/></AreaChart></ResponsiveContainer>}</div><div className="chart-legend"><span><i className="legend-dot purple-dot"/> Leads across current pipeline</span><span className="chart-total">{kpis.total_leads ?? 0} total records</span></div></section>
      <section className="panel activity-panel"><div className="panel-heading"><div><h3>Recent activity</h3><p>Latest customer touchpoints</p></div><NavLink to="/dealer/inbox" className="subtle-link">View inbox <ArrowUpRight size={14}/></NavLink></div><div className="activity-list">{recent.length ? recent.slice(0, 5).map((item, i) => <div className="activity-item" key={`${item.customer_id}-${i}`}><span className={`activity-icon activity-${item.channel || 'system'}`}>{item.channel === 'email' ? <Mail size={15}/> : item.channel === 'voice' ? <Mic size={15}/> : <MessageCircle size={15}/>}</span><div className="activity-copy"><strong>{item.full_name || 'New customer'}</strong><span>{item.subject || item.summary || 'Customer interaction'}</span></div><time>{dateLabel(item.activity_at)}</time></div>) : <div className="empty-state">No recent activity yet.</div>}</div></section></div>
    <div className="overview-grid lower-grid"><section className="panel"><div className="panel-heading"><div><h3>Recent leads</h3><p>People who have reached out to Elise</p></div><NavLink to="/dealer/leads" className="subtle-link">All leads <ArrowUpRight size={14}/></NavLink></div><div className="table-scroll"><table className="data-table"><thead><tr><th>Customer</th><th>Interest</th><th>Stage</th><th>Priority</th></tr></thead><tbody>{leadItems.slice(0, 5).map((lead) => <tr key={lead.customer_id}><td><div className="customer-cell"><span className="customer-avatar">{(lead.full_name || 'N').split(' ').map((s) => s[0]).slice(0, 2).join('')}</span><span><b>{lead.full_name}</b><small>{lead.email || lead.phone}</small></span></div></td><td>{lead.preferred_bedrooms ? `${lead.preferred_bedrooms} BHK` : '—'}{lead.preferred_locality ? ` · ${lead.preferred_locality}` : ''}</td><td><span className={`stage-pill stage-${lead.stage}`}>{(lead.stage || 'new').replaceAll('_', ' ')}</span></td><td><span className={`priority-text priority-${lead.priority}`}>{lead.priority}</span></td></tr>)}</tbody></table></div>{leads.error && <div className="inline-error">{leads.error}</div>}</section>
      <section className="panel conversations-panel"><div className="panel-heading"><div><h3>Conversation pulse</h3><p>Latest conversations across channels</p></div><span className="live-label"><i/> LIVE DATA</span></div>{(conversations.data?.items || []).slice(0, 4).map((item) => <div className="conversation-mini" key={item.conversation_id}><span className="conversation-avatar">{(item.display_name || 'C')[0]}</span><div><b>{item.display_name || 'Customer'}</b><small>{item.last_message || 'Conversation started'}</small></div><span className="channel-mini">{item.last_channel || '—'}</span></div>)}{!conversations.loading && !conversations.data?.items?.length && <div className="empty-state">No conversations recorded yet.</div>}<NavLink to="/dealer/inbox" className="panel-bottom-link">Open all conversations <ArrowRight size={14}/></NavLink></section></div>
  </div>;
}

function LeadsPage() {
  const [search, setSearch] = useState('');
  const [stage, setStage] = useState('');
  const [showCreate, setShowCreate] = useState(false);
  const [saving, setSaving] = useState(false);
  const [createError, setCreateError] = useState('');
  const [leadForm, setLeadForm] = useState({
    full_name: '', email: '', phone: '', preferred_bedrooms: '',
    preferred_locality: '', budget_min: '', budget_max: '', priority: 'medium', notes: '',
  });
  const leads = useLoad(() => api.leads(`?limit=250${search ? `&search=${encodeURIComponent(search)}` : ''}${stage ? `&stage=${encodeURIComponent(stage)}` : ''}`), [search, stage]);
  const setField = (key, value) => setLeadForm((old) => ({ ...old, [key]: value }));
  const createLead = async (event) => {
    event.preventDefault();
    setSaving(true); setCreateError('');
    const payload = {
      ...leadForm,
      preferred_bedrooms: leadForm.preferred_bedrooms ? Number(leadForm.preferred_bedrooms) : null,
      budget_min: leadForm.budget_min ? Number(leadForm.budget_min) : null,
      budget_max: leadForm.budget_max ? Number(leadForm.budget_max) : null,
      email: leadForm.email.trim() || null,
      phone: leadForm.phone.trim() || null,
    };
    try {
      await api.post('/api/v1/crm/leads', payload);
      setShowCreate(false);
      setLeadForm({ full_name: '', email: '', phone: '', preferred_bedrooms: '', preferred_locality: '', budget_min: '', budget_max: '', priority: 'medium', notes: '' });
      await leads.refresh();
    } catch (error) { setCreateError(error.message); }
    finally { setSaving(false); }
  };
  const updateStage = async (lead, nextStage) => {
    try { await api.patch(`/api/v1/crm/leads/${encodeURIComponent(lead.customer_id)}`, { stage: nextStage }); await leads.refresh(); }
    catch (error) { window.alert(`Could not update lead: ${error.message}`); }
  };
  return <div className="dealer-content">
    <div className="page-toolbar"><div><h2>Customers & leads</h2><p>Every enquiry, captured and organized by Elise.</p></div><div className="toolbar-actions"><span className="record-count">{leads.data?.items?.length ?? 0} records</span><button className="button button-primary button-small" onClick={() => setShowCreate(true)}><Plus size={15}/> Add lead</button></div></div>
    <section className="panel"><div className="filter-bar"><div className="search-field"><Search size={16}/><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search name, email, phone or locality"/></div><select value={stage} onChange={(e) => setStage(e.target.value)}><option value="">All stages</option>{['new','contacted','qualified','tour_scheduled','proposal','negotiation','won','lost'].map((s) => <option key={s} value={s}>{s.replaceAll('_', ' ')}</option>)}</select><button className="button button-outline button-small" onClick={leads.refresh}><RefreshCw size={14}/> Refresh</button></div>
      {leads.loading ? <div className="loading-panel">Loading leads…</div> : leads.error ? <div className="error-panel">{leads.error}</div> : <div className="table-scroll"><table className="data-table leads-table"><thead><tr><th>Customer</th><th>Contact</th><th>Requirement</th><th>Budget range</th><th>Stage</th><th>Priority</th><th>Score</th></tr></thead><tbody>{(leads.data?.items || []).map((lead) => <tr key={lead.customer_id}><td><div className="customer-cell"><span className="customer-avatar">{(lead.full_name || 'N').split(' ').map((s) => s[0]).slice(0, 2).join('')}</span><span><b>{lead.full_name}</b><small>{lead.source || 'AI enquiry'}</small></span></div></td><td><span>{lead.email || '—'}</span><small className="table-subline">{lead.phone || ''}</small></td><td>{lead.preferred_bedrooms ? `${lead.preferred_bedrooms} BHK` : '—'}<small className="table-subline">{lead.preferred_locality || 'Locality not set'}</small></td><td>{lead.budget_min || lead.budget_max ? `${money(lead.budget_min)} – ${money(lead.budget_max)}` : '—'}</td><td><select className="inline-stage-select" value={lead.stage || 'new'} onChange={(e) => updateStage(lead, e.target.value)}>{['new','contacted','qualified','tour_scheduled','proposal','negotiation','won','lost'].map((s) => <option key={s} value={s}>{s.replaceAll('_', ' ')}</option>)}</select></td><td><span className={`priority-text priority-${lead.priority}`}>{lead.priority}</span></td><td><b>{lead.lead_score ?? '—'}</b></td></tr>)}</tbody></table></div>}
    </section>
    {showCreate && <div className="modal-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) setShowCreate(false); }}><form className="conversation-modal lead-create-modal" onSubmit={createLead}><header className="modal-header"><div className="assistant-avatar"><Users size={19}/></div><div><strong>Create a customer lead</strong><span>Add a lead to the organization CRM</span></div><button type="button" className="modal-close" onClick={() => setShowCreate(false)}><X size={18}/></button></header><div className="modal-content"><div className="form-grid"><label className="field full-field">Full name<input required minLength="2" maxLength="120" value={leadForm.full_name} onChange={(e) => setField('full_name', e.target.value)} placeholder="Customer name"/></label><label className="field">Email<input type="email" value={leadForm.email} onChange={(e) => setField('email', e.target.value)} placeholder="name@example.com"/></label><label className="field">Phone<input type="tel" value={leadForm.phone} onChange={(e) => setField('phone', e.target.value)} placeholder="+91…"/></label><label className="field">Bedrooms<input type="number" min="1" max="10" value={leadForm.preferred_bedrooms} onChange={(e) => setField('preferred_bedrooms', e.target.value)} placeholder="2"/></label><label className="field">Preferred locality<input value={leadForm.preferred_locality} onChange={(e) => setField('preferred_locality', e.target.value)} placeholder="Powai"/></label><label className="field">Budget minimum (₹/month)<input type="number" min="0" value={leadForm.budget_min} onChange={(e) => setField('budget_min', e.target.value)} placeholder="35000"/></label><label className="field">Budget maximum (₹/month)<input type="number" min="0" value={leadForm.budget_max} onChange={(e) => setField('budget_max', e.target.value)} placeholder="50000"/></label><label className="field full-field">Priority<select value={leadForm.priority} onChange={(e) => setField('priority', e.target.value)}><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option></select></label><label className="field full-field">Notes<textarea rows="3" value={leadForm.notes} onChange={(e) => setField('notes', e.target.value)} placeholder="Requirements, timeline, preferences…"/></label></div>{createError && <div className="inline-error">{createError}</div>}<button className="button button-primary button-wide" disabled={saving}>{saving ? 'Saving lead…' : 'Create lead'} <ArrowRight size={15}/></button><p className="modal-disclaimer">At least one contact method (email or phone) is required.</p></div></form></div>}
  </div>;
}
function InboxPage() {
  const conversations = useLoad(api.conversations, []);
  const [selected, setSelected] = useState('');
  const [history, setHistory] = useState(null);
  const [loadingHistory, setLoadingHistory] = useState(false);
  useEffect(() => {
    const first = conversations.data?.items?.[0];
    if (first && !selected) setSelected(first.conversation_id);
  }, [conversations.data, selected]);
  useEffect(() => {
    if (!selected) return;
    setLoadingHistory(true);
    api.conversationHistory(selected).then(setHistory).catch(() => setHistory(null)).finally(() => setLoadingHistory(false));
  }, [selected]);
  const selectedConversation = conversations.data?.items?.find((x) => x.conversation_id === selected);
  return <div className="dealer-content"><div className="page-toolbar"><div><h2>AI Inbox</h2><p>One timeline for the conversations Elise handles across channels.</p></div><span className="live-label"><i/> CONNECTED TO CRM</span></div><div className="inbox-layout panel"><aside className="inbox-list"><div className="inbox-list-head"><b>Conversations</b><button className="header-icon"><SlidersHorizontal size={16}/></button></div>{conversations.loading ? <div className="empty-state">Loading conversations…</div> : (conversations.data?.items || []).map((item) => <button key={item.conversation_id} className={`inbox-row ${selected === item.conversation_id ? 'selected' : ''}`} onClick={() => setSelected(item.conversation_id)}><span className="conversation-avatar">{(item.display_name || 'C').slice(0, 1)}</span><span className="inbox-row-main"><b>{item.display_name || 'Customer'}</b><small>{item.last_message || 'New conversation'}</small><em>{dateLabel(item.updated_at)}</em></span><span className={`channel-mini channel-${item.last_channel}`}>{item.last_channel}</span></button>)}{!conversations.loading && !conversations.data?.items?.length && <div className="empty-state">No conversations found.</div>}</aside><section className="inbox-thread"><div className="thread-header"><div><b>{selectedConversation?.display_name || 'Select a conversation'}</b><small>{selectedConversation ? `Customer ID · ${selectedConversation.customer_id}` : 'Choose a customer from the list'}</small></div>{selectedConversation && <span className="stage-pill stage-contacted">{selectedConversation.status || 'open'}</span>}</div><div className="thread-messages">{loadingHistory ? <div className="empty-state">Loading conversation history…</div> : (history?.messages || []).map((message, index) => <div className={`thread-message ${message.direction === 'outbound' ? 'from-elise' : 'from-customer'}`} key={`${message.created_at}-${index}`}><div className="thread-meta"><span>{message.direction === 'outbound' ? 'Elise AI' : selectedConversation?.display_name || 'Customer'}</span><span>{message.channel} · {dateLabel(message.created_at)}</span></div><p>{message.body}</p></div>)}{!loadingHistory && history && !history.messages?.length && <div className="empty-state">No messages in this conversation.</div>}</div><div className="thread-readonly"><ShieldCheck size={15}/> Responses are generated and sent by the connected AI workflow. Human reply controls can be added with the escalation workflow.</div></section></div></div>;
}

function PropertiesPage() {
  const data = useLoad(api.properties, []);
  const [showCreate, setShowCreate] = useState(false);
  const [unitProperty, setUnitProperty] = useState(null);
  const [saving, setSaving] = useState(false);
  const [createError, setCreateError] = useState('');
  const [unitError, setUnitError] = useState('');
  const [propertyForm, setPropertyForm] = useState({
    name: '', locality: '', address: '', property_type: 'Residential', description: '',
  });
  const [unitForm, setUnitForm] = useState({
    unit_code: '', bedrooms: '2', bathrooms: '1', area_sqft: '', monthly_rent: '',
    availability: 'available', floor_number: '',
  });

  const saveProperty = async (event) => {
    event.preventDefault();
    setSaving(true); setCreateError('');
    try {
      await api.post('/api/v1/crm/properties', {
        ...propertyForm,
        name: propertyForm.name.trim(),
        locality: propertyForm.locality.trim(),
        address: propertyForm.address.trim(),
        description: propertyForm.description.trim() || null,
      });
      setShowCreate(false);
      setPropertyForm({ name: '', locality: '', address: '', property_type: 'Residential', description: '' });
      await data.refresh();
    } catch (error) {
      setCreateError(error.message);
    } finally {
      setSaving(false);
    }
  };

  const saveUnit = async (event) => {
    event.preventDefault();
    if (!unitProperty) return;
    setSaving(true); setUnitError('');
    try {
      await api.post('/api/v1/crm/properties/' + encodeURIComponent(unitProperty.id) + '/units', {
        unit_code: unitForm.unit_code.trim(),
        bedrooms: Number(unitForm.bedrooms),
        bathrooms: Number(unitForm.bathrooms),
        area_sqft: Number(unitForm.area_sqft),
        monthly_rent: Number(unitForm.monthly_rent),
        availability: unitForm.availability,
        floor_number: unitForm.floor_number === '' ? null : Number(unitForm.floor_number),
      });
      setUnitProperty(null);
      setUnitForm({ unit_code: '', bedrooms: '2', bathrooms: '1', area_sqft: '', monthly_rent: '', availability: 'available', floor_number: '' });
      await data.refresh();
    } catch (error) {
      setUnitError(error.message);
    } finally {
      setSaving(false);
    }
  };

  const properties = data.data?.items || [];
  return <div className="dealer-content">
    <div className="page-toolbar">
      <div><h2>Properties</h2><p>Manage your organization's property inventory and individual units.</p></div>
      <div className="toolbar-actions">
        <span className="record-count">{properties.length} properties</span>
        <button className="button button-primary button-small" onClick={() => { setCreateError(''); setShowCreate(true); }}><Plus size={15}/> Add property</button>
        <button className="button button-outline button-small" onClick={data.refresh}><RefreshCw size={14}/> Refresh</button>
      </div>
    </div>
    {data.loading ? <div className="loading-panel">Loading properties…</div> : data.error ? <div className="error-panel">{data.error}</div> : properties.length ? <div className="dealer-property-grid">
      {properties.map((property) => <article className="panel dealer-property" key={property.id}>
        <div className="dealer-property-visual"><Building2 size={30}/><span>{property.available_units ?? 0} available</span></div>
        <div className="dealer-property-body">
          <div className="property-location"><MapPin size={14}/>{property.locality}</div>
          <h3>{property.name}</h3>
          <p>{property.address}</p>
          <div className="inventory-stats">
            <span><b>{property.total_units ?? property.units?.length ?? 0}</b><small>Total units</small></span>
            <span><b>{property.available_units ?? 0}</b><small>Available</small></span>
          </div>
          <div className="unit-list">{(property.units || []).slice(0, 4).map((unit) => <div key={unit.id}>
            <span>{unit.unit_code} · {unit.bedrooms} BHK</span>
            <b>{money(unit.monthly_rent)}/mo</b>
            <i className={'unit-status unit-' + unit.availability}>{unit.availability}</i>
          </div>)}</div>
          <button className="button button-outline button-small" onClick={() => { setUnitError(''); setUnitProperty(property); }}><Plus size={14}/> Add unit</button>
        </div>
      </article>)}
    </div> : <section className="panel empty-state">
      <Building2 size={28}/>
      <h3>No properties added yet</h3>
      <p>Add your first VESIT property to start building the inventory available to Elise AI.</p>
      <button className="button button-primary button-small" onClick={() => setShowCreate(true)}><Plus size={15}/> Add your first property</button>
    </section>}

    {showCreate && <div className="modal-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) setShowCreate(false); }}>
      <form className="conversation-modal lead-create-modal" onSubmit={saveProperty}>
        <header className="modal-header">
          <div className="assistant-avatar"><Building2 size={19}/></div>
          <div><strong>Add a property</strong><span>Save a property to the VESIT organization inventory</span></div>
          <button type="button" className="modal-close" onClick={() => setShowCreate(false)}><X size={18}/></button>
        </header>
        <div className="modal-content">
          <div className="form-grid">
            <label className="field full-field">Property name<input required minLength="2" maxLength="160" value={propertyForm.name} onChange={(e) => setPropertyForm((old) => ({ ...old, name: e.target.value }))} placeholder="e.g. VESIT Heights"/></label>
            <label className="field">Locality<input required minLength="2" maxLength="120" value={propertyForm.locality} onChange={(e) => setPropertyForm((old) => ({ ...old, locality: e.target.value }))} placeholder="Chembur"/></label>
            <label className="field">Property type<select value={propertyForm.property_type} onChange={(e) => setPropertyForm((old) => ({ ...old, property_type: e.target.value }))}><option>Residential</option><option>Commercial</option><option>Plot</option><option>Other</option></select></label>
            <label className="field full-field">Full address<input required minLength="4" maxLength="300" value={propertyForm.address} onChange={(e) => setPropertyForm((old) => ({ ...old, address: e.target.value }))} placeholder="Building, street, locality, city"/></label>
            <label className="field full-field">Description<textarea rows="3" maxLength="2000" value={propertyForm.description} onChange={(e) => setPropertyForm((old) => ({ ...old, description: e.target.value }))} placeholder="Property highlights, amenities and nearby landmarks"/></label>
          </div>
          {createError && <div className="inline-error">{createError}</div>}
          <button className="button button-primary button-wide" disabled={saving}>{saving ? 'Saving property…' : 'Save property'} <ArrowRight size={15}/></button>
        </div>
      </form>
    </div>}

    {unitProperty && <div className="modal-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) setUnitProperty(null); }}>
      <form className="conversation-modal lead-create-modal" onSubmit={saveUnit}>
        <header className="modal-header">
          <div className="assistant-avatar"><Building2 size={19}/></div>
          <div><strong>Add a unit</strong><span>{unitProperty.name}</span></div>
          <button type="button" className="modal-close" onClick={() => setUnitProperty(null)}><X size={18}/></button>
        </header>
        <div className="modal-content">
          <div className="form-grid">
            <label className="field">Unit / flat number<input required maxLength="40" value={unitForm.unit_code} onChange={(e) => setUnitForm((old) => ({ ...old, unit_code: e.target.value }))} placeholder="e.g. A-1204"/></label>
            <label className="field">Bedrooms (BHK)<input type="number" required min="1" max="10" value={unitForm.bedrooms} onChange={(e) => setUnitForm((old) => ({ ...old, bedrooms: e.target.value }))}/></label>
            <label className="field">Bathrooms<input type="number" required min="1" max="10" value={unitForm.bathrooms} onChange={(e) => setUnitForm((old) => ({ ...old, bathrooms: e.target.value }))}/></label>
            <label className="field">Area (sq. ft.)<input type="number" required min="1" max="100000" value={unitForm.area_sqft} onChange={(e) => setUnitForm((old) => ({ ...old, area_sqft: e.target.value }))} placeholder="850"/></label>
            <label className="field">Monthly rent (₹)<input type="number" required min="0" value={unitForm.monthly_rent} onChange={(e) => setUnitForm((old) => ({ ...old, monthly_rent: e.target.value }))} placeholder="42000"/></label>
            <label className="field">Floor number<input type="number" min="-10" max="300" value={unitForm.floor_number} onChange={(e) => setUnitForm((old) => ({ ...old, floor_number: e.target.value }))} placeholder="12"/></label>
            <label className="field full-field">Availability<select value={unitForm.availability} onChange={(e) => setUnitForm((old) => ({ ...old, availability: e.target.value }))}><option value="available">Available</option><option value="reserved">Reserved</option><option value="occupied">Occupied</option><option value="maintenance">Maintenance</option></select></label>
          </div>
          {unitError && <div className="inline-error">{unitError}</div>}
          <button className="button button-primary button-wide" disabled={saving}>{saving ? 'Saving unit…' : 'Save unit'} <ArrowRight size={15}/></button>
        </div>
      </form>
    </div>}
  </div>;
}

function AppointmentsPage() {
  const data = useLoad(api.appointments, []);
  return <div className="dealer-content"><div className="page-toolbar"><div><h2>Appointments</h2><p>Property tours and bookings created by the AI workflow.</p></div><button className="button button-outline button-small" onClick={data.refresh}><RefreshCw size={14}/> Refresh</button></div><section className="panel">{data.loading ? <div className="loading-panel">Loading appointments…</div> : data.error ? <div className="error-panel">{data.error}</div> : <div className="table-scroll"><table className="data-table"><thead><tr><th>Customer</th><th>Property</th><th>Unit</th><th>Date & time</th><th>Assigned to</th><th>Status</th></tr></thead><tbody>{(Array.isArray(data.data) ? data.data : data.data?.items || []).map((item) => <tr key={item.id}><td><b>{item.full_name}</b><small className="table-subline">{item.email || item.phone}</small></td><td>{item.property_name || 'General enquiry'}</td><td>{item.unit_code || '—'}</td><td>{dateLabel(item.starts_at)}</td><td>{item.assigned_to}</td><td><span className="stage-pill stage-qualified">{item.status}</span></td></tr>)}</tbody></table>{!(Array.isArray(data.data) ? data.data : data.data?.items || []).length && <div className="empty-state">No appointments yet.</div>}</div>}</section></div>;
}

function TasksPage() {
  const data = useLoad(api.tasks, []);
  return <div className="dealer-content"><div className="page-toolbar"><div><h2>Tasks & follow-ups</h2><p>Keep the team's next steps visible alongside AI-managed enquiries.</p></div><button className="button button-outline button-small" onClick={data.refresh}><RefreshCw size={14}/> Refresh</button></div><section className="panel">{data.loading ? <div className="loading-panel">Loading tasks…</div> : data.error ? <div className="error-panel">{data.error}</div> : <div className="task-list">{(Array.isArray(data.data) ? data.data : data.data?.items || []).map((task) => <div className="task-row" key={task.id}><span className={`task-check ${task.status === 'completed' ? 'checked' : ''}`}>{task.status === 'completed' && <CheckCircle2 size={16}/>}</span><div><b>{task.title}</b><small>{task.full_name || 'Unassigned customer'} · Due {dateLabel(task.due_at)}</small></div><span className={`priority-text priority-${task.priority}`}>{task.priority}</span><span className="stage-pill stage-contacted">{task.status}</span></div>)}{!(Array.isArray(data.data) ? data.data : data.data?.items || []).length && <div className="empty-state">No follow-up tasks found.</div>}</div>}</section></div>;
}

function KnowledgePage() {
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const submit = async () => {
    if (!file) return;
    setBusy(true); setError(''); setResult(null);
    try { const fd = new FormData(); fd.append('file', file); setResult(await api.upload('/api/v1/knowledge/documents', fd)); }
    catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };
  return <div className="dealer-content"><div className="page-toolbar"><div><h2>Knowledge base</h2><p>Give Elise organization-specific information to ground her responses.</p></div></div><div className="knowledge-grid"><section className="panel upload-panel"><div className="knowledge-icon"><BookOpen size={23}/></div><h3>Upload a knowledge document</h3><p>Add property FAQs, leasing policies, process documents or organization guides. Elise can retrieve relevant information when customers ask questions.</p><label className="upload-drop"><UploadCloud size={27}/><b>{file ? file.name : 'Choose a document'}</b><span>PDF, TXT or Markdown · up to 15 MB</span><input type="file" accept=".pdf,.txt,.md" onChange={(e) => setFile(e.target.files?.[0] || null)}/></label><button className="button button-primary" disabled={!file || busy} onClick={submit}>{busy ? 'Uploading & indexing…' : 'Upload to knowledge base'} <ArrowRight size={15}/></button>{error && <div className="inline-error">{error}</div>}{result && <div className="success-panel"><CheckCircle2 size={17}/> Document indexed successfully. {result.chunks ?? result.chunk_count ?? ''} chunks created.</div>}</section><section className="panel knowledge-guidance"><div className="eyebrow eyebrow-muted">GOOD TO KNOW</div><h3>Help Elise answer with confidence.</h3><div className="guidance-item"><span>01</span><div><b>Use current information</b><p>Remove outdated rates, policies and property documents when details change.</p></div></div><div className="guidance-item"><span>02</span><div><b>Separate facts from marketing</b><p>Include clear, factual descriptions and mark any illustrative content.</p></div></div><div className="guidance-item"><span>03</span><div><b>Keep each organization private</b><p>Only upload documents that belong to this organization's knowledge base.</p></div></div></section></div></div>;
}

function ChannelsPage() {
  const status = useLoad(api.integrations, []);
  const health = useLoad(api.health, []);
  const s = status.data || {};
  const h = health.data || {};
  const rows = [
    { name: 'Email', provider: s.email?.provider || 'Brevo', configured: s.email?.configured, icon: Mail, detail: 'Gmail inbound · Brevo outbound' },
    { name: 'SMS', provider: 'Twilio', configured: h.twilio_configured, icon: MessageCircle, detail: 'Inbound webhook · outbound messages' },
    { name: 'Voice', provider: 'Deepgram + Edge TTS', configured: h.deepgram_configured && h.edge_tts_configured, icon: Headphones, detail: 'Speech transcription · synthesized responses' },
    { name: 'Calendar', provider: s.calendar?.provider || 'Local calendar', configured: s.calendar?.configured, icon: CalendarDays, detail: 'Appointment scheduling and sync' },
    { name: 'External CRM', provider: 'Property CRM adapter', configured: s.property_crm?.configured, icon: Building2, detail: 'External CRM event synchronization' },
  ];
  return <div className="dealer-content"><div className="page-toolbar"><div><h2>Channels & integrations</h2><p>Monitor the communication providers connected to your ELISE workspace.</p></div><button className="button button-outline button-small" onClick={() => { status.refresh(); health.refresh(); }}><RefreshCw size={14}/> Refresh status</button></div><div className="integration-grid">{rows.map((row) => <article className="panel integration-card" key={row.name}><div className="integration-top"><span className="integration-icon"><row.icon size={19}/></span><span className={`integration-status ${row.configured ? 'is-connected' : 'is-pending'}`}><i/>{row.configured ? 'Configured' : 'Needs setup'}</span></div><h3>{row.name}</h3><b>{row.provider}</b><p>{row.detail}</p></article>)}</div><section className="panel runtime-panel"><div><h3>Backend runtime</h3><p>Live status from the FastAPI service.</p></div><div className="runtime-values"><span><small>API status</small><b>{h.status || '—'}</b></span><span><small>Database</small><b>{h.database || '—'}</b></span><span><small>LangGraph</small><b>{h.langgraph || '—'}</b></span><span><small>Outbound delivery</small><b>{s.outbound_delivery_enabled ? 'Enabled' : 'Demo mode'}</b></span></div></section></div>;
}

function SettingsPage({ org, setOrg, organizations, addOrganization }) {
  const [name, setName] = useState(org.name);
  const [success, setSuccess] = useState(false);
  useEffect(() => setName(org.name), [org.name]);
  const save = () => { setOrg({ ...org, name: name.trim() || org.name }); setSuccess(true); setTimeout(() => setSuccess(false), 2400); };
  return <div className="dealer-content"><div className="page-toolbar"><div><h2>Organization settings</h2><p>Manage the identity and workspace presentation for this property team.</p></div></div><div className="settings-grid"><section className="panel settings-panel"><div className="eyebrow eyebrow-muted">WORKSPACE PROFILE</div><h3>Organization identity</h3><label className="field">Organization name<input value={name} onChange={(e) => setName(e.target.value)}/></label><label className="field">Platform branding<input value="ELISE AI" disabled/></label><label className="field">Workspace ID<input value={org.id} disabled/></label><button className="button button-primary button-small" onClick={save}>Save workspace details</button>{success && <div className="success-panel"><CheckCircle2 size={16}/> Workspace display name saved in this browser.</div>}</section><section className="panel settings-panel"><div className="eyebrow eyebrow-muted">ORGANIZATION WORKSPACES</div><h3>Workspace switcher</h3><p className="settings-note">The interface supports multiple organization workspaces. The current backend API has not yet implemented tenant-level data isolation, so this switcher is currently a UI preview.</p>{organizations.map((item) => <button className={`org-list-row ${org.id === item.id ? 'active' : ''}`} key={item.id} onClick={() => setOrg(item)}><span className="org-avatar" style={{ background: item.color }}>{item.initials}</span><span><b>{item.name}</b><small>{item.plan}</small></span>{org.id === item.id && <CheckCircle2 size={17}/>}</button>)}<button className="button button-outline button-small" onClick={addOrganization}><Plus size={15}/> Add demo workspace</button></section></div></div>;
}

export default function DealerApp() {
  const membership = useLoad(api.me, []);
  const [orgs, setOrgs] = useState(() => {
    try { return JSON.parse(localStorage.getItem('elise-demo-organizations')) || initialOrganizations; } catch { return initialOrganizations; }
  });
  const [org, setOrgState] = useState(() => {
    try { const saved = JSON.parse(localStorage.getItem('elise-active-organization')); return saved || initialOrganizations[0]; } catch { return initialOrganizations[0]; }
  });
  const [orgMenu, setOrgMenu] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    const membershipOrg = membership.data?.organization;
    if (!membershipOrg?.id) return;
    const actualOrg = {
      id: membershipOrg.id,
      name: membershipOrg.name,
      plan: membershipOrg.role || 'member',
      initials: (membershipOrg.name || 'EL').trim().split(/\s+/).map((part) => part[0]).slice(0, 2).join('').toUpperCase(),
      color: '#6b65d9',
    };
    setOrgState(actualOrg);
    setOrgs([actualOrg]);
    localStorage.setItem('elise-active-organization', JSON.stringify(actualOrg));
    localStorage.setItem('elise-demo-organizations', JSON.stringify([actualOrg]));
  }, [membership.data]);

  const location = useLocation();
  const title = navGroups.flatMap((g) => g.items).find((item) => item.to === location.pathname)?.label || 'Workspace';
  const subtitle = ({ '/dealer': 'A clear view of what is happening across your property business.', '/dealer/inbox': 'See every customer conversation in one connected timeline.', '/dealer/leads': 'Keep customer details, requirements and follow-ups together.', '/dealer/properties': 'Review property inventory connected to Elise.', '/dealer/appointments': 'Stay on top of upcoming property viewings.', '/dealer/tasks': 'Organize the work that needs a human touch.', '/dealer/knowledge': 'Manage the information Elise uses to answer customers.', '/dealer/channels': 'Check your AI communication stack.', '/dealer/settings': 'Customize your organization workspace.' })[location.pathname] || 'Manage your ELISE AI workspace.';
  const setOrg = (next) => { setOrgState(next); localStorage.setItem('elise-active-organization', JSON.stringify(next)); setOrgMenu(false); };
  const addOrganization = () => {
    const name = window.prompt('Name your demo organization');
    if (!name?.trim()) return;
    const created = { id: `demo-${Date.now()}`, name: name.trim(), plan: 'Demo workspace', initials: name.trim().split(/\s+/).map((s) => s[0]).slice(0, 2).join('').toUpperCase(), color: '#5e9b93' };
    const next = [...orgs, created]; setOrgs(next); localStorage.setItem('elise-demo-organizations', JSON.stringify(next)); setOrg(created);
  };
  return <div className="dealer-app">
    {mobileOpen && <button className="sidebar-scrim" onClick={() => setMobileOpen(false)} aria-label="Close menu"/>}
    <aside className={`dealer-sidebar ${mobileOpen ? 'mobile-open' : ''}`}><div className="sidebar-brand"><Brand/><span className="workspace-label">DEALER CONSOLE</span></div><div className="org-switch-wrap"><button className="org-switch" onClick={() => setOrgMenu(!orgMenu)}><span className="org-avatar" style={{ background: org.color }}>{org.initials}</span><span><b>{org.name}</b><small>{org.plan} workspace</small></span><ChevronDown size={15}/></button>{orgMenu && <div className="org-menu">{orgs.map((item) => <button key={item.id} onClick={() => setOrg(item)}><span className="org-avatar" style={{ background: item.color }}>{item.initials}</span><span>{item.name}</span>{org.id === item.id && <CheckCircle2 size={15}/>}</button>)}<button className="org-add" onClick={addOrganization}><Plus size={14}/> Add demo workspace</button></div>}</div><div className="sidebar-nav">{navGroups.map((group) => <div className="nav-group" key={group.label}><div className="nav-group-label">{group.label}</div>{group.items.map((item) => <NavLink key={item.to} to={item.to} end={item.end} onClick={() => setMobileOpen(false)} className={({ isActive }) => `sidebar-link ${isActive ? 'active' : ''}`}><item.icon size={17}/><span>{item.label}</span>{item.badge && <i>{item.badge}</i>}</NavLink>)}</div>)}</div><div className="sidebar-bottom"><div className="sidebar-help"><span><CircleHelp size={17}/></span><div><b>Need a hand?</b><small>Visit the setup guide</small></div><ArrowUpRight size={14}/></div><div className="sidebar-user"><span className="user-avatar">HR</span><div><b>Workspace admin</b><small>Property team</small></div><MoreHorizontal size={17}/></div></div></aside>
    <main className="dealer-main"><Header title={title} subtitle={subtitle} organizationName={membership.data?.organization?.name} onMenu={() => setMobileOpen(true)}/><div className="tenant-notice"><ShieldCheck size={15}/><span><b>Secure organization workspace.</b> CRM data is scoped to the organization attached to your signed-in account. Switching between multiple memberships is not enabled in this interface yet.</span><button onClick={() => window.open(`${import.meta.env.VITE_API_ROOT || ''}/docs`, '_blank', 'noopener,noreferrer')}>API docs <ExternalLink size={13}/></button></div><Routes><Route index element={<OverviewPage/>}/><Route path="inbox" element={<InboxPage/>}/><Route path="leads" element={<LeadsPage/>}/><Route path="properties" element={<PropertiesPage/>}/><Route path="appointments" element={<AppointmentsPage/>}/><Route path="tasks" element={<TasksPage/>}/><Route path="knowledge" element={<KnowledgePage/>}/><Route path="channels" element={<ChannelsPage/>}/><Route path="settings" element={<SettingsPage org={org} setOrg={setOrg} organizations={orgs} addOrganization={addOrganization}/>}/></Routes><footer className="dealer-footer"><Brand compact/><span>AI-powered operations for modern property teams.</span><span>ELISE AI · Workspace console</span></footer></main>
  </div>;
}
