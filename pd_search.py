"""
pd_search.py - 검색 모듈
v1.0.0 (2026-06-06) 신설 - pd.db 직접, 주소록/일정/할일 검색
"""
from flask import Blueprint, render_template, jsonify, request
import sqlite3, json as _json

search_bp = Blueprint('pd_search', __name__)

def get_db():
    conn = sqlite3.connect('/home/ubuntu/ggcrm/pd.db', timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

def parse_field(raw):
    if not raw: return []
    raw = raw.strip()
    if raw.startswith('[') or raw.startswith('{'):
        try:
            arr = _json.loads(raw if raw.startswith('[') else '['+raw+']')
            return [x.get('value','') if isinstance(x,dict) else x for x in arr if x]
        except: pass
    return [p.strip() for p in raw.split(',') if p.strip()]

def parse_addr(raw):
    if not raw: return ''
    raw = raw.strip()
    if raw.startswith('[') or raw.startswith('{'):
        try:
            arr = _json.loads(raw if raw.startswith('[') else '['+raw+']')
            return ' '.join([x.get('value','') if isinstance(x,dict) else x for x in arr if x])
        except: pass
    return raw

@search_bp.route('/search')
def search_page():
    q = request.args.get('q', '')
    return render_template('pd_search.html', q=q)

@search_bp.route('/search/api')
def search_api():
    q = request.args.get('q', '').strip()
    if not q:
        return jsonify({'contacts': [], 'events': [], 'tasks': []})

    conn = get_db()
    like = f'%{q}%'

    contacts = conn.execute('''
        SELECT cc.contact_id, cc.display_name, cc.company, cc.phones, cc.emails,
               cc.addresses, cc.memo, cc.account_email,
               ce.sales_status, ce.tags, ce.memo as extra_memo
        FROM contacts_cache cc
        LEFT JOIN contacts_extra ce ON cc.contact_id=ce.contact_id
        WHERE cc.display_name LIKE ? OR cc.company LIKE ?
           OR cc.phones LIKE ? OR cc.emails LIKE ? OR cc.memo LIKE ?
        ORDER BY cc.display_name ASC LIMIT 30
    ''', (like, like, like, like, like)).fetchall()

    events = conn.execute('''
        SELECT event_id, title, start_dt, end_dt, location, is_done,
               is_recurring, account_email, calendar_id
        FROM calendar_cache
        WHERE title LIKE ? OR location LIKE ? OR description LIKE ?
        ORDER BY start_dt DESC LIMIT 20
    ''', (like, like, like)).fetchall()

    tasks = conn.execute('''
        SELECT t.task_id, t.title, t.due_date, t.status, t.notes,
               t.account_email, t.list_id, tl.name as list_name
        FROM tasks_cache t
        LEFT JOIN task_lists tl ON t.list_id=tl.list_id AND t.account_email=tl.account_email
        WHERE t.title LIKE ? OR t.notes LIKE ?
        ORDER BY t.due_date DESC LIMIT 20
    ''', (like, like)).fetchall()

    conn.close()

    def fmt_contact(r):
        return {
            'contact_id': r['contact_id'],
            'name': r['display_name'] or '',
            'company': r['company'] or '',
            'phones': parse_field(r['phones'] or ''),
            'emails': parse_field(r['emails'] or ''),
            'memo': r['extra_memo'] or r['memo'] or '',
            'sales_status': r['sales_status'] or '',
            'account_email': r['account_email'] or '',
        }

    def fmt_event(r):
        dt = r['start_dt'] or ''
        return {
            'event_id': r['event_id'],
            'title': r['title'] or '',
            'date': dt[:10],
            'time': dt[11:16] if len(dt) > 10 else '',
            'location': r['location'] or '',
            'is_done': r['is_done'],
            'account_email': r['account_email'] or '',
        }

    def fmt_task(r):
        return {
            'task_id': r['task_id'],
            'title': r['title'] or '',
            'due_date': r['due_date'] or '',
            'status': r['status'] or '',
            'notes': r['notes'] or '',
            'list_name': r['list_name'] or '',
            'account_email': r['account_email'] or '',
        }

    return jsonify({
        'contacts': [fmt_contact(r) for r in contacts],
        'events': [fmt_event(r) for r in events],
        'tasks': [fmt_task(r) for r in tasks],
    })

@search_bp.route('/search/compare')
def search_compare():
    mode = request.args.get('mode', 'merge')
    ids = request.args.get('ids', '').split(',')
    conn = get_db()

    contacts = []
    for cid in ids:
        row = conn.execute('''
            SELECT cc.*, ce.sales_status, ce.tags, ce.memo as extra_memo, ce.group_id
            FROM contacts_cache cc
            LEFT JOIN contacts_extra ce ON cc.contact_id=ce.contact_id
            WHERE cc.contact_id=?
        ''', (cid.strip(),)).fetchone()
        if row:
            r = dict(row)
            contacts.append({
                'contact_id': r['contact_id'],
                'name': r['display_name'] or '',
                'company': r['company'] or '',
                'phones': parse_field(r.get('phones') or ''),
                'emails': parse_field(r.get('emails') or ''),
                'addresses': parse_addr(r.get('addresses') or ''),
                'memo': r.get('extra_memo') or r.get('memo') or '',
                'sales_status': r.get('sales_status') or '',
                'account_email': r.get('account_email') or '',
                'group_id': r.get('group_id') or '',
            })

    accounts = conn.execute('SELECT email FROM accounts ORDER BY added_at').fetchall()
    groups = conn.execute('SELECT group_id, name FROM contact_groups ORDER BY name').fetchall()
    conn.close()
    return render_template('pd_compare.html', mode=mode, contacts=contacts,
        accounts=[r['email'] for r in accounts],
        groups=[{'id': g['group_id'], 'name': g['name']} for g in groups],
        sales_options=['1.탐색','2.접촉','3.제안','4.협의','5.계약','6.완료','7.보류'])

# v1.0.0 (2026-06-06) 신설
