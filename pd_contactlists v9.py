"""
pd_contactlists.py - 주소록 목록 모듈
v1.0.0 (2026-06-09) 신설
"""
from flask import Blueprint, render_template
import sqlite3, json

contactlists_bp = Blueprint('pd_contactlists', __name__)

def get_db():
    conn = sqlite3.connect('/home/ubuntu/ggcrm/pd.db', timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

@contactlists_bp.route('/contactlists')
def contact_list():
    conn = get_db()
    accounts = conn.execute('SELECT email FROM accounts ORDER BY added_at').fetchall()
    groups = conn.execute('SELECT account_email, group_id, name FROM contact_groups ORDER BY account_email, name').fetchall()
    total = conn.execute('SELECT COUNT(*) as cnt FROM contacts_cache').fetchone()['cnt']
    contacts = conn.execute('''
        SELECT cc.contact_id, cc.display_name, cc.company, cc.phones, cc.emails,
               cc.addresses, cc.group_ids, cc.account_email,
               ce.sales_status
        FROM contacts_cache cc
        LEFT JOIN contacts_extra ce ON cc.contact_id=ce.contact_id
        ORDER BY cc.display_name
    ''').fetchall()
    conn.close()

    contacts_list = []
    for c in contacts:
        # phones/emails 파싱
        def parse_field(raw):
            if not raw: return []
            raw = raw.strip()
            if raw.startswith('[') or raw.startswith('{'):
                try:
                    arr = json.loads(raw if raw.startswith('[') else '['+raw+']')
                    return [x.get('value','') if isinstance(x,dict) else x for x in arr if x]
                except: pass
            return [p.strip() for p in raw.split(',') if p.strip()]

        # group_ids 파싱
        gids = []
        try:
            raw_gids = c['group_ids'] or '[]'
            gids = json.loads(raw_gids) if raw_gids.startswith('[') else []
            gids = [g for g in gids if g]
        except: pass

        addr_raw = c['addresses'] or ''
        if addr_raw.startswith('[') or addr_raw.startswith('{'):
            try:
                arr = json.loads(addr_raw if addr_raw.startswith('[') else '['+addr_raw+']')
                addr = ' '.join([x.get('value','') if isinstance(x,dict) else x for x in arr if x])
            except: addr = addr_raw
        else:
            addr = addr_raw

        contacts_list.append({
            'contact_id': c['contact_id'],
            'name': c['display_name'] or '',
            'company': c['company'] or '',
            'phones': parse_field(c['phones']),
            'emails': parse_field(c['emails']),
            'addresses': addr,
            'account_email': c['account_email'] or '',
            'sales_status': c['sales_status'] or '',
            'tags': '',
            'last_contact': '',
            'memo': '',
            'group_ids': gids,
        })

    groups_list = [{'account_email': g['account_email'], 'group_id': g['group_id'], 'name': g['name']} for g in groups]

    return render_template('pd_contactlists.html',
        accounts=[r['email'] for r in accounts],
        contacts=contacts_list,
        groups=groups_list,
        total=total)

# v1.0.0 (2026-06-09) 신설
