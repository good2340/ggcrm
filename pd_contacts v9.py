"""
pd_contacts.py - 연락처 상세 모듈
v1.0.0 (2026-06-06) 신설
v1.0.1 (2026-06-06) 계정/주소록 목록 추가
"""
from flask import Blueprint, render_template, jsonify, request
import sqlite3

contacts_bp = Blueprint('pd_contacts', __name__)

def get_db():
    conn = sqlite3.connect('/home/ubuntu/ggcrm/pd.db', timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

@contacts_bp.route('/contacts/<path:contact_id>')
def contact_detail(contact_id):
    conn = get_db()
    cache = conn.execute('''
        SELECT contact_id, display_name, company, phones, emails,
               addresses, group_ids, memo, account_email
        FROM contacts_cache WHERE contact_id=?
    ''', (contact_id,)).fetchone()
    if not cache:
        conn.close()
        return '연락처를 찾을 수 없습니다.', 404
    # phones/emails JSON 파싱
    import json as _json
    def parse_field(raw):
        if not raw: return []
        raw = raw.strip()
        if raw.startswith('[') or raw.startswith('{'):
            try:
                arr = _json.loads(raw if raw.startswith('[') else '['+raw+']')
                return [x.get('value','') if isinstance(x,dict) else x for x in arr if x]
            except: pass
        return [p.strip() for p in raw.split(',') if p.strip()]
    cache = dict(cache)
    cache['phones'] = ','.join(parse_field(cache.get('phones','')))
    cache['emails'] = ','.join(parse_field(cache.get('emails','')))
    extra = conn.execute('''
        SELECT sales_status, tags, last_contact, memo, default_account,
               group_id, phones, emails, account_email
        FROM contacts_extra WHERE contact_id=?
    ''', (contact_id,)).fetchone()
    events = conn.execute('''
        SELECT item_id, item_title, item_date, item_type
        FROM contacts_link WHERE contact_id=?
        ORDER BY item_date DESC LIMIT 20
    ''', (contact_id,)).fetchall()
    accounts = conn.execute('SELECT email FROM accounts ORDER BY added_at').fetchall()
    contact_lists = conn.execute('SELECT account_email, group_id as list_id, name FROM contact_groups ORDER BY account_email, name').fetchall()
    conn.close()
    return render_template('pd_contacts.html',
        contact=dict(cache),
        extra=dict(extra) if extra else {},
        events=[dict(e) for e in events],
        accounts=[dict(a) for a in accounts],
        contact_lists=[dict(l) for l in contact_lists])

@contacts_bp.route('/contacts/update', methods=['POST'])
def contacts_update():
    d = request.json
    contact_id = d.get('contact_id')
    conn = get_db()
    fields, vals = [], []
    for col in ['display_name','company','sales_status','tags','memo','last_contact','phones','emails','default_account','group_id']:
        if col in d:
            fields.append(f'{col}=?')
            vals.append(d[col])
    if fields:
        existing = conn.execute('SELECT contact_id FROM contacts_extra WHERE contact_id=?', (contact_id,)).fetchone()
        if existing:
            vals.append(contact_id)
            conn.execute(f"UPDATE contacts_extra SET {','.join(fields)},updated_at=datetime('now','localtime') WHERE contact_id=?", vals)
        else:
            conn.execute("INSERT INTO contacts_extra (contact_id) VALUES (?)", (contact_id,))
            vals.append(contact_id)
            conn.execute(f"UPDATE contacts_extra SET {','.join(fields)},updated_at=datetime('now','localtime') WHERE contact_id=?", vals)
        conn.commit()
    conn.close()
    return jsonify({'ok': True})


@contacts_bp.route('/input/contact')
def new_contact():
    conn = get_db()
    accounts = conn.execute('SELECT email FROM accounts ORDER BY added_at').fetchall()
    contact_lists = conn.execute('SELECT account_email, group_id as list_id, name FROM contact_groups ORDER BY account_email, name').fetchall()
    conn.close()
    contact = {'contact_id':'','display_name':'','company':'','phones':'','emails':'',
               'addresses':'','group_ids':'','memo':'','account_email':'center.csv@gmail.com'}
    return render_template('pd_contacts.html',
        contact=contact, extra={}, events=[],
        mode='new',
        accounts=[dict(a) for a in accounts],
        contact_lists=[dict(l) for l in contact_lists])

@contacts_bp.route('/contacts/create', methods=['POST'])
def contacts_create():
    import uuid
    d = request.json
    contact_id = 'people/'+str(uuid.uuid4())
    conn = get_db()
    conn.execute("""
        INSERT INTO contacts_cache (account_email, contact_id, display_name, company, phones, emails)
        VALUES (?,?,?,?,?,?)
    """, (d.get('account_email',''), contact_id,
          d.get('display_name',''), d.get('company',''),
          d.get('phones',''), d.get('emails','')))
    conn.commit()
    conn.close()
    return jsonify({'ok': True, 'contact_id': contact_id})
# v1.0.0 (2026-06-06) 신설
# v1.0.1 (2026-06-06) 계정/주소록 목록 추가