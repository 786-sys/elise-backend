"""Fictional local CRM data/service for Elise AI demos."""
from __future__ import annotations
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo
from app.services.store import utc_now, ConversationStore
from app.services.db import DatabaseEngine, ManagedConnection

def demo_id(label: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f'elise-ai-demo:{label}'))

class CRMService:
    def __init__(self, database_path: Path | str | None = None, seed_demo_data: bool = True, database_engine: DatabaseEngine | None = None):
        self.database_engine = database_engine or DatabaseEngine(database_path=database_path)
        self.database_path = str(database_path or "")
        self.initialize()
        if seed_demo_data:
            self.seed_demo_data()

    def connect(self) -> ManagedConnection:
        return self.database_engine.connect()

    def initialize(self):
        with self.connect() as c:
            c.executescript('''
            CREATE TABLE IF NOT EXISTS crm_leads (
              customer_id TEXT PRIMARY KEY REFERENCES customers(id) ON DELETE CASCADE,
              full_name TEXT NOT NULL, email TEXT, phone TEXT,
              preferred_bedrooms INTEGER, budget_min INTEGER, budget_max INTEGER,
              preferred_locality TEXT, source TEXT NOT NULL DEFAULT 'AI inbound',
              stage TEXT NOT NULL DEFAULT 'new', priority TEXT NOT NULL DEFAULT 'medium',
              lead_score INTEGER NOT NULL DEFAULT 30, assigned_to TEXT NOT NULL DEFAULT 'Unassigned',
              notes TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, last_contacted_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_crm_leads_stage ON crm_leads(stage);
            CREATE TABLE IF NOT EXISTS crm_properties (
              id TEXT PRIMARY KEY, name TEXT NOT NULL, locality TEXT NOT NULL,
              address TEXT NOT NULL, property_type TEXT NOT NULL DEFAULT 'Residential',
              total_units INTEGER NOT NULL DEFAULT 0, description TEXT, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS crm_units (
              id TEXT PRIMARY KEY, property_id TEXT NOT NULL REFERENCES crm_properties(id) ON DELETE CASCADE,
              unit_code TEXT NOT NULL, bedrooms INTEGER NOT NULL, bathrooms INTEGER NOT NULL,
              area_sqft INTEGER NOT NULL, monthly_rent INTEGER NOT NULL,
              availability TEXT NOT NULL CHECK(availability IN ('available','reserved','occupied','maintenance')),
              floor_number INTEGER, UNIQUE(property_id,unit_code)
            );
            CREATE TABLE IF NOT EXISTS crm_activities (
              id TEXT PRIMARY KEY, customer_id TEXT NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
              channel TEXT NOT NULL, activity_type TEXT NOT NULL, subject TEXT NOT NULL,
              summary TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_crm_activities_customer ON crm_activities(customer_id,created_at DESC);
            CREATE TABLE IF NOT EXISTS crm_tasks (
              id TEXT PRIMARY KEY, customer_id TEXT REFERENCES customers(id) ON DELETE SET NULL,
              title TEXT NOT NULL, due_at TEXT NOT NULL,
              status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','in_progress','completed','cancelled')),
              priority TEXT NOT NULL DEFAULT 'medium' CHECK(priority IN ('low','medium','high')),
              assigned_to TEXT NOT NULL DEFAULT 'Unassigned', created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS crm_appointments (
              id TEXT PRIMARY KEY, booking_id TEXT UNIQUE,
              customer_id TEXT NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
              property_id TEXT REFERENCES crm_properties(id), unit_id TEXT REFERENCES crm_units(id),
              starts_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'confirmed',
              assigned_to TEXT NOT NULL DEFAULT 'Leasing Team', purpose TEXT NOT NULL DEFAULT 'Property tour',
              source TEXT NOT NULL DEFAULT 'CRM demo', notes TEXT, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS crm_customer_preferences (
            customer_id TEXT PRIMARY KEY REFERENCES customers(id) ON DELETE CASCADE,
            preferred_bedrooms INTEGER,
            budget_amount BIGINT,
            budget_currency TEXT,
            budget_type TEXT,
            preferred_locality TEXT,
            furnishing_preference TEXT,
            updated_at TEXT NOT NULL
            );
            ''')

    def seed_demo_data(self):
        now = datetime.now(ZoneInfo('Asia/Kolkata'))
        now_utc = utc_now()
        with self.connect() as c:
            if c.execute('SELECT COUNT(*) n FROM crm_leads').fetchone()['n']:
                return
            properties = [
              (demo_id('property-harborline'),'Harborline Heights','Powai','Lake Boulevard, Powai, Mumbai','Premium high-rise apartments near Powai Lake.'),
              (demo_id('property-palm-grove'),'Palm Grove Residences','Chembur','Central Avenue, Chembur, Mumbai','Family-oriented community with landscaped open spaces.'),
              (demo_id('property-skyline'),'Skyline One','Andheri East','Marol Pipeline Road, Andheri East, Mumbai','Modern homes near major business districts.'),
              (demo_id('property-seabreeze'),'Seabreeze Residency','Bandra West','Hill Road, Bandra West, Mumbai','Boutique residential building close to retail and transit.')]
            for p in properties:
                c.execute('INSERT INTO crm_properties(id,name,locality,address,total_units,description,created_at) VALUES(?,?,?,?,?,?,?)',(p[0],p[1],p[2],p[3],36,p[4],now_utc))
            units = [
              (demo_id('unit-hh-1204'),demo_id('property-harborline'),'1204',2,2,845,48500,'available',12),(demo_id('unit-hh-0802'),demo_id('property-harborline'),'0802',1,1,610,34500,'reserved',8),(demo_id('unit-hh-1501'),demo_id('property-harborline'),'1501',3,3,1250,72000,'occupied',15),
              (demo_id('unit-pg-0603'),demo_id('property-palm-grove'),'0603',2,2,790,39000,'available',6),(demo_id('unit-pg-0301'),demo_id('property-palm-grove'),'0301',1,1,560,28500,'available',3),(demo_id('unit-pg-1002'),demo_id('property-palm-grove'),'1002',3,3,1120,59000,'maintenance',10),
              (demo_id('unit-so-0905'),demo_id('property-skyline'),'0905',2,2,815,42000,'available',9),(demo_id('unit-so-0404'),demo_id('property-skyline'),'0404',1,1,590,31000,'occupied',4),(demo_id('unit-sr-0701'),demo_id('property-seabreeze'),'0701',2,2,880,62000,'available',7)]
            c.executemany('INSERT INTO crm_units(id,property_id,unit_code,bedrooms,bathrooms,area_sqft,monthly_rent,availability,floor_number) VALUES(?,?,?,?,?,?,?,?,?)',units)
            # Fictional sample people. All email domains use example.com; no real messages are sent.
            leads = [
              (demo_id('customer-001'),'Aarav Mehta','aarav.mehta@example.com','+919000010001',2,40000,52000,'Powai','Website enquiry','qualified','high',88,'Priya Nair','Interested in a 2 BHK; prefers evening property tours.'),
              (demo_id('customer-002'),'Ananya Shah','ananya.shah@example.com','+919000010002',1,25000,35000,'Chembur','Property portal','new','medium',54,'Rahul Menon','First-time renter; asked about deposit and maintenance.'),
              (demo_id('customer-003'),'Rohan Desai','rohan.desai@example.com','+919000010003',2,35000,45000,'Andheri East','Referral','tour_scheduled','high',92,'Priya Nair','Relocating for work; prefers weekday visits.'),
              (demo_id('customer-004'),'Isha Kulkarni','isha.kulkarni@example.com','+919000010004',3,55000,75000,'Powai','Walk-in','proposal','high',95,'Sana Contractor','Family of four; needs parking and next-month move-in.'),
              (demo_id('customer-005'),'Kabir Khan','kabir.khan@example.com','+919000010005',2,45000,60000,'Bandra West','Social campaign','contacted','medium',67,'Rahul Menon','Asked for furnished options and pet policy.'),
              (demo_id('customer-006'),"Sara D'Souza",'sara.dsouza@example.com','+919000010006',1,28000,36000,'Chembur','Website enquiry','negotiation','medium',81,'Sana Contractor','Discussing lease start date and security deposit.'),
              (demo_id('customer-007'),'Nikhil Patil','nikhil.patil@example.com','+919000010007',2,32000,43000,'Andheri East','Property portal','lost','low',24,'Rahul Menon','Chose another property; retain for future updates.'),
              (demo_id('customer-008'),'Mira Joshi','mira.joshi@example.com','+919000010008',3,60000,80000,'Bandra West','Referral','new','high',73,'Priya Nair','Looking for a larger home near schools; email preferred.'),
              (demo_id('customer-009'),'Dev Malhotra','dev.malhotra@example.com','+919000010009',2,40000,50000,'Powai','Corporate relocation','contacted','medium',61,'Sana Contractor','HR team may require company lease documentation.'),
              (demo_id('customer-010'),'Zoya Merchant','zoya.merchant@example.com','+919000010010',1,30000,40000,'Chembur','Social campaign','qualified','high',86,'Priya Nair','Wants a ready-to-move unit with natural light.')]
            for i, l in enumerate(leads):
                cid,name,email,phone,beds,bmin,bmax,locality,source,stage,priority,score,owner,notes=l
                created=(now-timedelta(days=2+i*3)).astimezone(timezone.utc).isoformat()
                contacted=(now-timedelta(hours=3+i*5)).astimezone(timezone.utc).isoformat()
                c.execute('INSERT INTO customers(id,display_name,created_at) VALUES(?,?,?)',(cid,name,created))
                c.execute('INSERT INTO contact_points(id,customer_id,contact_type,value_normalized,created_at) VALUES(?,?,?,?,?)',(str(uuid.uuid4()),cid,'email',email,created))
                c.execute('INSERT INTO contact_points(id,customer_id,contact_type,value_normalized,created_at) VALUES(?,?,?,?,?)',(str(uuid.uuid4()),cid,'phone',phone,created))
                c.execute('''INSERT INTO crm_leads(customer_id,full_name,email,phone,preferred_bedrooms,budget_min,budget_max,preferred_locality,source,stage,priority,lead_score,assigned_to,notes,created_at,updated_at,last_contacted_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(cid,name,email,phone,beds,bmin,bmax,locality,source,stage,priority,score,owner,notes,created,created,contacted))
                conv=demo_id(f'conversation-{i+1:03d}')
                c.execute("INSERT INTO conversations(id,customer_id,status,created_at,updated_at) VALUES(?,?,'open',?,?)",(conv,cid,created,created))
                channel='email' if i in (3,7) else ('voice' if i in (0,2,5) else 'sms')
                summary=f'{name} discussed {beds} BHK requirements in {locality}; budget range ₹{bmin:,}–₹{bmax:,} per month.'
                c.execute('INSERT INTO crm_activities(id,customer_id,channel,activity_type,subject,summary,created_at) VALUES(?,?,?,?,?,?,?)',(str(uuid.uuid4()),cid,channel,'customer_interaction',f'Initial {channel.upper()} enquiry',summary,created))
                if i%2==0:
                    due=(now+timedelta(days=(i%4)+1)).isoformat(timespec='minutes')
                    c.execute('INSERT INTO crm_tasks(id,customer_id,title,due_at,status,priority,assigned_to,created_at) VALUES(?,?,?,? ,\'open\',?,?,?)',(str(uuid.uuid4()),cid,'Follow up on property requirements',due,'high' if priority=='high' else 'medium',owner,now_utc))
            tours=[(demo_id('customer-001'),demo_id('property-harborline'),demo_id('unit-hh-1204'),1,'Priya Nair'),(demo_id('customer-003'),demo_id('property-skyline'),demo_id('unit-so-0905'),2,'Rahul Menon'),(demo_id('customer-004'),demo_id('property-harborline'),demo_id('unit-hh-1501'),3,'Sana Contractor')]
            for i,(cid,pid,uid,days,owner) in enumerate(tours):
                starts=(now+timedelta(days=days)).replace(hour=11+i*2,minute=0,second=0,microsecond=0).isoformat(timespec='minutes')
                c.execute('''INSERT INTO crm_appointments(id,booking_id,customer_id,property_id,unit_id,starts_at,status,assigned_to,purpose,source,notes,created_at) VALUES(?,?,?,?,?,?,'confirmed',?,'Property tour','CRM demo',?,?)''',(str(uuid.uuid4()),f'demo-booking-{i+1:03d}',cid,pid,uid,starts,owner,'Fictional sample appointment for local demo.',now_utc))

    def get_customer_preferences(self, customer_id):
        """Return saved preferences, falling back to fields on the CRM lead."""
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT preferred_bedrooms, budget_amount, budget_currency,
                       budget_type, preferred_locality, furnishing_preference,
                       updated_at
                FROM crm_customer_preferences
                WHERE customer_id = ?
                """,
                (customer_id,),
            ).fetchone()

            lead = conn.execute(
                """
                SELECT preferred_bedrooms, preferred_locality,
                       budget_min, budget_max
                FROM crm_leads
                WHERE customer_id = ?
                """,
                (customer_id,),
            ).fetchone()

        result = dict(row) if row else {}

        # Backward compatibility with preferences already stored on CRM leads.
        if lead:
            for field in ("preferred_bedrooms", "preferred_locality"):
                if result.get(field) is None:
                    result[field] = lead[field]
            result["budget_min"] = lead["budget_min"]
            result["budget_max"] = lead["budget_max"]

        return result

    def update_customer_preferences(self, customer_id, updates):
        """Persist explicitly extracted customer preferences without erasing older fields."""
        allowed_fields = (
            "preferred_bedrooms",
            "budget_amount",
            "budget_currency",
            "budget_type",
            "preferred_locality",
            "furnishing_preference",
        )
        data = {
            key: value
            for key, value in updates.items()
            if key in allowed_fields and value is not None
        }

        if not data:
            return self.get_customer_preferences(customer_id)

        if "preferred_bedrooms" in data:
            try:
                bedrooms = int(data["preferred_bedrooms"])
            except (TypeError, ValueError) as exc:
                raise ValueError("Bedroom preference must be an integer") from exc
            if not 1 <= bedrooms <= 10:
                raise ValueError("Invalid bedroom preference")
            data["preferred_bedrooms"] = bedrooms

        if "budget_amount" in data:
            try:
                budget_amount = int(data["budget_amount"])
            except (TypeError, ValueError) as exc:
                raise ValueError("Budget amount must be a positive integer") from exc
            if budget_amount <= 0:
                raise ValueError("Budget must be greater than zero")
            data["budget_amount"] = budget_amount

        if "preferred_locality" in data:
            locality = str(data["preferred_locality"]).strip()
            if not locality or len(locality) > 120:
                raise ValueError("Preferred locality must contain 1 to 120 characters")
            data["preferred_locality"] = locality

        if "budget_currency" in data:
            currency = str(data["budget_currency"]).strip().upper()
            if len(currency) != 3 or not currency.isalpha():
                raise ValueError("Budget currency must be a three-letter currency code")
            data["budget_currency"] = currency

        if "budget_type" in data and data["budget_type"] not in {
            "purchase", "monthly_rent", "unspecified"
        }:
            raise ValueError("Invalid budget type")

        if "furnishing_preference" in data:
            furnishing = str(data["furnishing_preference"]).strip().lower()
            allowed_furnishing = {
                "furnished", "fully furnished", "semi-furnished", "unfurnished"
            }
            if furnishing not in allowed_furnishing:
                raise ValueError("Invalid furnishing preference")
            data["furnishing_preference"] = furnishing

        now = utc_now()
        with self.connect() as conn:
            customer = conn.execute(
                "SELECT id FROM customers WHERE id = ?",
                (customer_id,),
            ).fetchone()
            if not customer:
                raise ValueError("Customer not found")

            existing = conn.execute(
                """
                SELECT customer_id FROM crm_customer_preferences
                WHERE customer_id = ?
                """,
                (customer_id,),
            ).fetchone()

            if existing:
                assignments = ", ".join(f"{key} = ?" for key in data)
                conn.execute(
                    f"""
                    UPDATE crm_customer_preferences
                    SET {assignments}, updated_at = ?
                    WHERE customer_id = ?
                    """,
                    (*data.values(), now, customer_id),
                )
            else:
                columns = ["customer_id", *allowed_fields, "updated_at"]
                values = [customer_id]
                values.extend(data.get(field) for field in allowed_fields)
                values.append(now)
                placeholders = ", ".join("?" for _ in columns)
                conn.execute(
                    f"""
                    INSERT INTO crm_customer_preferences
                    ({", ".join(columns)})
                    VALUES ({placeholders})
                    """,
                    values,
                )

        # Keep the existing CRM lead's searchable preference fields synchronized.
        lead_updates = {
            key: data[key]
            for key in ("preferred_bedrooms", "preferred_locality")
            if key in data
        }
        if lead_updates:
            self.update_lead(customer_id, lead_updates)

        return self.get_customer_preferences(customer_id)

    def dashboard(self) -> dict[str, Any]:
        with self.connect() as c:
            k=c.execute("SELECT COUNT(*) total,COUNT(*) FILTER (WHERE stage='new') new_leads,COUNT(*) FILTER (WHERE stage IN ('contacted','qualified','tour_scheduled','proposal','negotiation')) active_leads,COUNT(*) FILTER (WHERE stage='won') won_leads FROM crm_leads").fetchone()
            u=c.execute("SELECT COUNT(*) total,COUNT(*) FILTER (WHERE availability='available') available FROM crm_units").fetchone()
            ap=c.execute("SELECT COUNT(*) n FROM crm_appointments WHERE status='confirmed' AND starts_at>=?",(datetime.now(ZoneInfo('Asia/Kolkata')).isoformat(timespec='minutes'),)).fetchone()['n']
            tasks=c.execute("SELECT COUNT(*) n FROM crm_tasks WHERE status IN ('open','in_progress')").fetchone()['n']
            pipeline=c.execute('SELECT stage,COUNT(*) count FROM crm_leads GROUP BY stage').fetchall()
            recent=c.execute('''SELECT l.customer_id,l.full_name,l.stage,l.priority,l.preferred_locality,a.channel,a.subject,a.summary,a.created_at activity_at FROM crm_leads l LEFT JOIN crm_activities a ON a.id=(SELECT a2.id FROM crm_activities a2 WHERE a2.customer_id=l.customer_id ORDER BY a2.created_at DESC LIMIT 1) ORDER BY COALESCE(a.created_at,l.updated_at) DESC LIMIT 6''').fetchall()
        return {'kpis':{'total_leads':k['total'] or 0,'new_leads':k['new_leads'] or 0,'active_leads':k['active_leads'] or 0,'won_leads':k['won_leads'] or 0,'available_units':u['available'] or 0,'total_units':u['total'] or 0,'upcoming_appointments':ap,'open_tasks':tasks},'pipeline':[dict(r) for r in pipeline],'recent_activity':[dict(r) for r in recent]}

    def list_leads(self, search=None, stage=None, priority=None, limit=100):
        clauses=[]; params=[]
        if search:
            q=f'%{search.strip()}%'; clauses.append('(full_name LIKE ? OR email LIKE ? OR phone LIKE ? OR preferred_locality LIKE ?)'); params += [q]*4
        if stage: clauses.append('stage=?'); params.append(stage)
        if priority: clauses.append('priority=?'); params.append(priority)
        where=' WHERE '+' AND '.join(clauses) if clauses else ''
        with self.connect() as c:
            return [dict(r) for r in c.execute(f'SELECT * FROM crm_leads{where} ORDER BY updated_at DESC LIMIT ?',(*params,max(1,min(limit,250)))).fetchall()]

    def get_lead(self, customer_id):
        with self.connect() as c:
            row=c.execute('SELECT * FROM crm_leads WHERE customer_id=?',(customer_id,)).fetchone()
            if not row: return None
            result=dict(row)
            for key,sql in [('activities','SELECT * FROM crm_activities WHERE customer_id=? ORDER BY created_at DESC LIMIT 30'),('tasks','SELECT * FROM crm_tasks WHERE customer_id=? ORDER BY due_at'),('appointments','SELECT a.*,p.name property_name,u.unit_code FROM crm_appointments a LEFT JOIN crm_properties p ON p.id=a.property_id LEFT JOIN crm_units u ON u.id=a.unit_id WHERE a.customer_id=? ORDER BY starts_at DESC')]:
                result[key]=[dict(r) for r in c.execute(sql,(customer_id,)).fetchall()]
            return result

    def create_lead(self, customer_id, data):
        now=utc_now(); d=data.copy()
        with self.connect() as c:
            c.execute('''INSERT OR IGNORE INTO crm_leads(customer_id,full_name,email,phone,preferred_bedrooms,budget_min,budget_max,preferred_locality,source,stage,priority,lead_score,assigned_to,notes,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(customer_id,d['full_name'],d.get('email'),d.get('phone'),d.get('preferred_bedrooms'),d.get('budget_min'),d.get('budget_max'),d.get('preferred_locality'),d.get('source','Manual CRM entry'),d.get('stage','new'),d.get('priority','medium'),d.get('lead_score',30),d.get('assigned_to','Unassigned'),d.get('notes'),now,now))
        return self.get_lead(customer_id)

    def update_lead(self, customer_id, updates):
        allowed={'full_name','email','phone','preferred_bedrooms','budget_min','budget_max','preferred_locality','source','stage','priority','lead_score','assigned_to','notes'}
        d={k:v for k,v in updates.items() if k in allowed}
        if not d: return self.get_lead(customer_id)
        with self.connect() as c:
            current=c.execute('SELECT * FROM crm_leads WHERE customer_id=?',(customer_id,)).fetchone()
            if not current: return None
            # Keep the CRM contact card and cross-channel identity index synchronized.
            for kind in ('email','phone'):
                if kind not in d:
                    continue
                old_value=current[kind]
                new_value=(d[kind] or '').strip() or None
                if old_value == new_value:
                    continue
                if new_value:
                    normalized=ConversationStore.normalize_contact(kind,new_value)
                    conflict=c.execute('SELECT customer_id FROM contact_points WHERE value_normalized=?',(normalized,)).fetchone()
                    if conflict and conflict['customer_id'] != customer_id:
                        raise ValueError(f'This {kind} address is already linked to another customer')
                    c.execute('INSERT OR IGNORE INTO contact_points(id,customer_id,contact_type,value_normalized,created_at) VALUES(?,?,?,?,?)',(str(uuid.uuid4()),customer_id,kind,normalized,utc_now()))
                if old_value:
                    old_normalized=ConversationStore.normalize_contact(kind,old_value)
                    c.execute('DELETE FROM contact_points WHERE customer_id=? AND contact_type=? AND value_normalized=?',(customer_id,kind,old_normalized))
                d[kind]=new_value
            d['updated_at']=utc_now()
            assignments=','.join(f'{key}=?' for key in d)
            c.execute(f'UPDATE crm_leads SET {assignments} WHERE customer_id=?',(*d.values(),customer_id))
            if d.get('full_name'):
                c.execute('UPDATE customers SET display_name=? WHERE id=?',(d['full_name'],customer_id))
        return self.get_lead(customer_id)

    def list_properties(self):
        with self.connect() as c:
            rows=c.execute('SELECT * FROM crm_properties ORDER BY locality,name').fetchall(); out=[]
            for p in rows:
                item=dict(p); item['units']=[dict(r) for r in c.execute('SELECT * FROM crm_units WHERE property_id=? ORDER BY unit_code',(p['id'],)).fetchall()]
                item['available_units']=sum(x['availability']=='available' for x in item['units']); out.append(item)
            return out

    def create_property(self, data):
        property_id = str(uuid.uuid4())
        now = utc_now()
        with self.connect() as c:
            c.execute(
                'INSERT INTO crm_properties(id,name,locality,address,property_type,total_units,description,created_at) VALUES(?,?,?,?,?,0,?,?)',
                (property_id, data['name'].strip(), data['locality'].strip(), data['address'].strip(),
                 data.get('property_type', 'Residential'), (data.get('description') or '').strip() or None, now)
            )
        return next((item for item in self.list_properties() if item['id'] == property_id), None)

    def create_unit(self, property_id, data):
        unit_id = str(uuid.uuid4())
        with self.connect() as c:
            # RLS ensures this lookup can only see a property in the caller's organization.
            property_row = c.execute('SELECT id FROM crm_properties WHERE id=?', (property_id,)).fetchone()
            if not property_row:
                return None
            duplicate = c.execute(
                'SELECT id FROM crm_units WHERE property_id=? AND unit_code=?',
                (property_id, data['unit_code'].strip())
            ).fetchone()
            if duplicate:
                raise ValueError('A unit with this unit code already exists for the property')
            c.execute(
                'INSERT INTO crm_units(id,property_id,unit_code,bedrooms,bathrooms,area_sqft,monthly_rent,availability,floor_number) VALUES(?,?,?,?,?,?,?,?,?)',
                (unit_id, property_id, data['unit_code'].strip(), data['bedrooms'], data['bathrooms'],
                 data['area_sqft'], data['monthly_rent'], data.get('availability', 'available'), data.get('floor_number'))
            )
            total = c.execute('SELECT COUNT(*) AS count FROM crm_units WHERE property_id=?', (property_id,)).fetchone()['count']
            c.execute('UPDATE crm_properties SET total_units=? WHERE id=?', (total, property_id))
            row = c.execute('SELECT * FROM crm_units WHERE id=?', (unit_id,)).fetchone()
            return dict(row) if row else None

    def list_appointments(self, status=None):
        sql='''SELECT a.*,l.full_name,l.phone,l.email,p.name property_name,p.locality,u.unit_code FROM crm_appointments a JOIN crm_leads l ON l.customer_id=a.customer_id LEFT JOIN crm_properties p ON p.id=a.property_id LEFT JOIN crm_units u ON u.id=a.unit_id'''; params=()
        if status: sql+=' WHERE a.status=?'; params=(status,)
        sql+=' ORDER BY a.starts_at'
        with self.connect() as c: return [dict(r) for r in c.execute(sql,params).fetchall()]

    def list_tasks(self, status=None):
        sql='SELECT t.*,l.full_name FROM crm_tasks t LEFT JOIN crm_leads l ON l.customer_id=t.customer_id'; params=()
        if status: sql+=' WHERE t.status=?'; params=(status,)
        sql+=' ORDER BY t.due_at'
        with self.connect() as c: return [dict(r) for r in c.execute(sql,params).fetchall()]

    def record_interaction(self, customer_id, channel, direction, body, subject=None, sender=None):
        now=utc_now(); summary=body.strip().replace('\n',' ')[:240]
        with self.connect() as c:
            lead=c.execute('SELECT customer_id FROM crm_leads WHERE customer_id=?',(customer_id,)).fetchone()
            if not lead:
                customer=c.execute('SELECT display_name FROM customers WHERE id=?',(customer_id,)).fetchone()
                if not customer: return
                cp={r['contact_type']:r['value_normalized'] for r in c.execute('SELECT contact_type,value_normalized FROM contact_points WHERE customer_id=?',(customer_id,)).fetchall()}
                contact_email = sender if channel == 'email' else cp.get('email')
                contact_phone = sender if channel in ('sms', 'voice') else cp.get('phone')
                c.execute("INSERT INTO crm_leads(customer_id,full_name,email,phone,source,stage,priority,lead_score,assigned_to,created_at,updated_at,last_contacted_at) VALUES(?,?,?,?,?,'new','medium',35,'Unassigned',?,?,?)",(customer_id,customer['display_name'] or 'New inbound lead',contact_email,contact_phone,f'AI {channel.upper()} enquiry',now,now,now))
            elif direction == "inbound":
                # Store submitted contact details on the CRM lead, not in the
                # verified contact index; OTP verification can link them later.
                if channel == 'email':
                    c.execute("UPDATE crm_leads SET email=COALESCE(email, ?) WHERE customer_id=?", (sender, customer_id))
                elif channel in ('sms', 'voice'):
                    c.execute("UPDATE crm_leads SET phone=COALESCE(phone, ?) WHERE customer_id=?", (sender, customer_id))
            c.execute('INSERT INTO crm_activities(id,customer_id,channel,activity_type,subject,summary,created_at) VALUES(?,?,?,?,?,?,?)',(str(uuid.uuid4()),customer_id,channel,direction,subject or f'{direction.title()} {channel.upper()} interaction',summary,now))
            c.execute('UPDATE crm_leads SET last_contacted_at=?,updated_at=? WHERE customer_id=?',(now,now,customer_id))

    def sync_ai_appointment(self, booking, customer_id):
        booking_id=booking.get('appointment_id')
        if not booking_id: return
        now=utc_now()
        with self.connect() as c:
            c.execute("INSERT OR IGNORE INTO crm_appointments(id,booking_id,customer_id,starts_at,status,assigned_to,purpose,source,notes,created_at) VALUES(?,?,?,?,'confirmed','AI Leasing Assistant','Property tour','Elise AI','Created by AI channel workflow',?)",(str(uuid.uuid4()),booking_id,customer_id,booking['starts_at'],now))
            c.execute('INSERT INTO crm_activities(id,customer_id,channel,activity_type,subject,summary,created_at) VALUES(?,?,?,?,?,?,?)',(str(uuid.uuid4()),customer_id,'system','appointment_booked','Property tour booked by Elise AI',f"Appointment {booking_id} scheduled for {booking['starts_at']}.",now))

    def create_task(self, customer_id, title, due_at, priority='medium', assigned_to='Unassigned'):
        task_id,now=str(uuid.uuid4()),utc_now()
        with self.connect() as c:
            c.execute("INSERT INTO crm_tasks(id,customer_id,title,due_at,status,priority,assigned_to,created_at) VALUES(?,?,?,?,'open',?,?,?)",(task_id,customer_id,title,due_at,priority,assigned_to,now))
            row=c.execute('SELECT t.*,l.full_name FROM crm_tasks t LEFT JOIN crm_leads l ON l.customer_id=t.customer_id WHERE t.id=?',(task_id,)).fetchone()
        return dict(row)
