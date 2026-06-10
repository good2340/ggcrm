"""
pd_reg.py - 등록/비교 모듈 (구 PDMS)
v1.0.0 (2026-06-06) 신설 - pd.db 기반, 주소록/일정/할일 등록+검색+비교
"""
from flask import Blueprint, render_template, jsonify, request
import sqlite3, json
from datetime import datetime

reg_bp = Blueprint('pd_reg', __name__)

def get_db():
    conn = sqlite3.connect('/home/ubuntu/ggcrm/pd.db', timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

@reg_bp.route('/reg')
def reg_page():
    conn = get_db()
    accounts = conn.execute('SELECT email FROM accounts ORDER BY added_at').fetchall()
    calendars = conn.execute('SELECT account_email, calendar_id, name, color, is_primary FROM calendar_list ORDER BY account_email, is_primary DESC, name').fetchall()
    task_lists = conn.execute('SELECT account_email, list_id, name FROM task_lists ORDER BY account_email, name').fetchall()
    contact_groups = conn.execute('SELECT account_email, group_id, name FROM contact_groups ORDER BY account_email, name').fetchall()
    conn.close()

    # 계정별 그룹핑
    cals_by_acct = {}
    for c in calendars:
        a = c['account_email']
        if a not in cals_by_acct: cals_by_acct[a] = []
        cals_by_acct[a].append({'id': c['calendar_id'], 'name': c['name'], 'color': c['color'] or '', 'primary': bool(c['is_primary'])})

    tasks_by_acct = {}
    for t in task_lists:
        a = t['account_email']
        if a not in tasks_by_acct: tasks_by_acct[a] = []
        tasks_by_acct[a].append({'id': t['list_id'], 'name': t['name']})

    contacts_by_acct = {}
    for g in contact_groups:
        a = g['account_email']
        if a not in contacts_by_acct: contacts_by_acct[a] = []
        contacts_by_acct[a].append({'id': g['group_id'], 'name': g['name']})

    from datetime import date
    return render_template('pd_reg.html',
        accounts=[r['email'] for r in accounts],
        calendars_by_account=json.dumps(cals_by_acct),
        tasklists_by_account=json.dumps(tasks_by_acct),
        contactlists_by_account=json.dumps(contacts_by_acct),
        today=date.today().strftime('%Y-%m-%d'))

@reg_bp.route('/reg/save', methods=['POST'])
def reg_save():
    import uuid
    d = request.json
    results = {}

    # 주소록 저장
    if 'addressbook' in d:
        try:
            ab = d['addressbook']
            contact_id = 'people/' + str(uuid.uuid4())
            name = ab.get('name', '')
            company = ab.get('company', '')
            phones = ','.join([p['value'] for p in ab.get('phones', []) if p.get('value')])
            emails = ','.join([e['value'] for e in ab.get('emails', []) if e.get('value')])
            addr_raw = ab.get('address', '')
            if isinstance(addr_raw, list):
                addresses = ','.join([a.get('value','') if isinstance(a,dict) else a for a in addr_raw if a])
            else:
                addresses = addr_raw or ''
            memo = ab.get('memo', '')
            account = ab.get('account', '')
            conn = get_db()
            conn.execute("""
                INSERT INTO contacts_cache (account_email, contact_id, display_name, company, phones, emails, addresses, memo, updated_at)
                VALUES (?,?,?,?,?,?,?,?,datetime('now','localtime'))
            """, (account, contact_id, name, company, phones, emails, addresses, memo))
            conn.commit()
            conn.close()
            results['addressbook'] = {'ok': True, 'contact_id': contact_id}
        except Exception as e:
            results['addressbook'] = {'ok': False, 'error': str(e)}

    # 일정 저장
    if 'schedule' in d:
        try:
            sc = d['schedule']
            event_id = str(uuid.uuid4())
            start_dt = sc.get('date', '') + 'T' + sc.get('time', '09:00') + ':00'
            end_dt = sc.get('date', '') + 'T' + sc.get('end_time', sc.get('time', '10:00')) + ':00'
            conn = get_db()
            conn.execute("""
                INSERT INTO calendar_cache (account_email, calendar_id, event_id, title, start_dt, end_dt, location, description, is_done, is_recurring, updated_at)
                VALUES (?,?,?,?,?,?,?,?,0,0,datetime('now','localtime'))
            """, (sc.get('account', ''), sc.get('calendar', ''), event_id,
                  sc.get('title', ''), start_dt, end_dt,
                  sc.get('location', ''), sc.get('detail', '')))
            conn.commit()
            conn.close()
            results['schedule'] = {'ok': True, 'event_id': event_id}
        except Exception as e:
            results['schedule'] = {'ok': False, 'error': str(e)}

    # 할일 저장
    if 'todo' in d:
        try:
            td = d['todo']
            task_id = str(uuid.uuid4())
            conn = get_db()
            conn.execute("""
                INSERT INTO tasks_cache (account_email, list_id, task_id, title, due_date, notes, status, updated_at)
                VALUES (?,?,?,?,?,?,'needsAction',datetime('now','localtime'))
            """, (td.get('account', ''), td.get('project', ''), task_id,
                  td.get('title', ''), td.get('date', ''), td.get('detail', '')))
            conn.commit()
            conn.close()
            results['todo'] = {'ok': True, 'task_id': task_id}
        except Exception as e:
            results['todo'] = {'ok': False, 'error': str(e)}

    # 백그라운드 sync
    try:
        from pd_sync_api import pd_sync_session, pd_sync_all_incr
        import threading
        def _sync():
            with pd_sync_session() as c:
                pd_sync_all_incr(c)
        threading.Thread(target=_sync, daemon=True).start()
    except: pass

    return jsonify({'ok': True, 'results': results})

@reg_bp.route('/reg/search')
def reg_search():
    q = request.args.get('q', '').strip()
    if not q:
        return jsonify({'contacts': []})
    conn = get_db()
    like = f'%{q}%'
    rows = conn.execute('''
        SELECT cc.contact_id, cc.display_name, cc.company, cc.phones, cc.emails,
               cc.addresses, cc.memo, cc.account_email,
               ce.sales_status, ce.memo as extra_memo
        FROM contacts_cache cc
        LEFT JOIN contacts_extra ce ON cc.contact_id=ce.contact_id
        WHERE cc.display_name LIKE ? OR cc.company LIKE ?
           OR cc.phones LIKE ? OR cc.emails LIKE ? 
        ORDER BY cc.display_name ASC LIMIT 20
    ''', (like, like, like, like, like)).fetchall()
    conn.close()

    contacts = []
    for r in rows:
        phones = [p.strip() for p in (r['phones'] or '').split(',') if p.strip()]
        emails = [e.strip() for e in (r['emails'] or '').split(',') if e.strip()]
        contacts.append({
            'contact_id': r['contact_id'],
            'name': r['display_name'] or '',
            'company': r['company'] or '',
            'phones': phones,
            'emails': emails,
            'memo': r['extra_memo'] or r['memo'] or '',
            'sales_status': r['sales_status'] or '',
            'account_email': r['account_email'] or '',
        })
    return jsonify({'contacts': contacts})

@reg_bp.route('/reg/compare')
def reg_compare():
    mode = request.args.get('mode', 'merge')
    ids = request.args.get('ids', '').split(',')
    conn = get_db()
    contacts = []
    for cid in ids:
        row = conn.execute('''
            SELECT cc.*, ce.sales_status, ce.tags, ce.memo as extra_memo
            FROM contacts_cache cc
            LEFT JOIN contacts_extra ce ON cc.contact_id=ce.contact_id
            WHERE cc.contact_id=?
        ''', (cid.strip(),)).fetchone()
        if row:
            r = dict(row)
            phones = [p.strip() for p in (r.get('phones') or '').split(',') if p.strip()]
            emails = [e.strip() for e in (r.get('emails') or '').split(',') if e.strip()]
            contacts.append({
                'contact_id': r['contact_id'],
                'name': r['display_name'] or '',
                'company': r['company'] or '',
                'phones': phones,
                'emails': emails,
                'addresses': r.get('addresses') or '',
                'memo': r.get('extra_memo') or r.get('memo') or '',
                'sales_status': r.get('sales_status') or '',
                'account_email': r.get('account_email') or '',
            })
    accounts = conn.execute('SELECT email FROM accounts ORDER BY added_at').fetchall()
    groups = conn.execute('SELECT group_id, name FROM contact_groups ORDER BY name').fetchall()
    conn.close()
    return render_template('pd_compare.html', mode=mode, contacts=contacts,
        accounts=[r['email'] for r in accounts],
        groups=[{'id': g['group_id'], 'name': g['name']} for g in groups],
        sales_options=['1.탐색','2.접촉','3.제안','4.협의','5.계약','6.완료','7.보류'])

@reg_bp.route('/reg/contact/merge', methods=['POST'])
def reg_merge():
    d = request.json
    keep_id = d.get('keep_id')
    delete_ids = d.get('delete_ids', [])
    merged = d.get('merged_data', {})
    conn = get_db()
    try:
        raw_phones = merged.get('phones', [])
        raw_emails = merged.get('emails', [])
        phones = ','.join([p.get('value','') if isinstance(p,dict) else p for p in raw_phones if p])
        emails = ','.join([e.get('value','') if isinstance(e,dict) else e for e in raw_emails if e])
        conn.execute("""
            UPDATE contacts_cache SET display_name=?, company=?, phones=?, emails=?,
            updated_at=datetime('now','localtime') WHERE contact_id=?
        """, (merged.get('name',''), merged.get('company',''), phones, emails, keep_id))
        for did in delete_ids:
            conn.execute('DELETE FROM contacts_cache WHERE contact_id=?', (did,))
            conn.execute('DELETE FROM contacts_extra WHERE contact_id=?', (did,))
        conn.commit()
        conn.close()
        return jsonify({'ok': True})
    except Exception as e:
        conn.close()
        return jsonify({'ok': False, 'error': str(e)})

@reg_bp.route('/reg/contact/delete', methods=['POST'])
def reg_delete():
    d = request.json
    ids = d.get('ids', [])
    conn = get_db()
    for cid in ids:
        conn.execute('DELETE FROM contacts_cache WHERE contact_id=?', (cid,))
        conn.execute('DELETE FROM contacts_extra WHERE contact_id=?', (cid,))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})

# v1.0.0 (2026-06-06) 신설