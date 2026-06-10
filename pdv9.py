"""
pd.py - ggCRM 신홈화면 독립 Flask 앱
v1.0.1 (2026-06-05) home DB read 라우트 추가
"""
from flask import Flask, render_template, session, jsonify, request
import sqlite3

def get_db():
    conn = sqlite3.connect('/home/ubuntu/ggcrm/pd.db', timeout=10)
    conn.row_factory = sqlite3.Row
    return conn
from pd_auth import pd_login, pd_callback, pd_logout, get_credentials, get_all_accounts, get_active_email
from pd_calendar import cal_bp
from pd_tasks import tasks_bp
from pd_email import email_bp
from pd_contacts import contacts_bp
from pd_search import search_bp
from pd_reg import reg_bp
from pd_emaillists import emaillists_bp
from pd_contactlists import contactlists_bp
from pd_project import project_bp
from pd_calendar import cal_bp
from pd_tasks import tasks_bp
import os
import pytz
from datetime import datetime, timedelta

KST = pytz.timezone('Asia/Seoul')
app = Flask(__name__)
app.register_blueprint(cal_bp)
app.register_blueprint(tasks_bp)
app.register_blueprint(email_bp)
app.register_blueprint(contacts_bp)
app.register_blueprint(search_bp)
app.register_blueprint(reg_bp)
app.register_blueprint(emaillists_bp)
app.register_blueprint(contactlists_bp)
app.register_blueprint(project_bp)
app.secret_key = 'ggcrm-secret-key-2026'
from datetime import timedelta
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=30)

@app.route('/')
def pd_home():
    auth_status = session.get('auth_status', '')
    return render_template('pd_home.html', auth_status=auth_status)

@app.route('/schedule')
def pd_schedule():
    """
    [HOME - 일정/할일 read]
    calendar_cache + tasks_cache → DB 직접 읽기
    - week: 주 오프셋 (0=금주, -1=전주, 1=익주)
    - 반환: {events:[...], tasks:[...]}
    """
    week = int(request.args.get('week', 0))
    now = datetime.now(KST)
    dow = now.weekday()  # 0=월 6=일
    mon = now - timedelta(days=dow) + timedelta(weeks=week)
    sun = mon + timedelta(days=6)
    date_from = mon.strftime('%Y-%m-%d')
    date_to   = sun.strftime('%Y-%m-%d') + 'T23:59:59'

    conn = get_db()
    # 일정
    events = conn.execute('''
        SELECT event_id, title, start_dt, end_dt, location, is_done, is_recurring,
               calendar_id, account_email
        FROM calendar_cache
        WHERE start_dt >= ? AND start_dt <= ?
        ORDER BY start_dt ASC
    ''', (date_from, date_to)).fetchall()
    # 할일
    if week == 0:
        tasks = conn.execute('''
            SELECT task_id, list_id, title, due_date, status, notes, account_email
            FROM tasks_cache
            WHERE (due_date >= ? AND due_date <= ? AND due_date != '')
               OR (due_date < ? AND due_date != '' AND status != 'completed')
            ORDER BY due_date ASC
        ''', (date_from, date_to[:10], date_from)).fetchall()
    else:
        tasks = conn.execute('''
            SELECT task_id, list_id, title, due_date, status, notes, account_email
            FROM tasks_cache
            WHERE due_date >= ? AND due_date <= ? AND due_date != ''
            ORDER BY due_date ASC
        ''', (date_from, date_to[:10])).fetchall()

    conn.close()

    return jsonify({
        'events': [dict(r) for r in events],
        'tasks':  [dict(r) for r in tasks],
        'week': week,
        'date_from': date_from,
        'date_to': date_to[:10]
    })

@app.route('/emails')
def pd_emails():
    """
    [HOME - 메일 read]
    google_emails → DB 직접 읽기
    - account: 계정 필터 (없으면 전체)
    - 반환: {emails:[...], stats:{...}}
    """
    account = request.args.get('account', '')
    conn = get_db()
    where = "mailbox_type='INBOX' AND is_closed=0"
    params = []
    if account:
        where += " AND account_email=?"
        params.append(account)
    emails = conn.execute(f'''
        SELECT mail_pk, message_id, subject, sender_name, sender_address,
               snippet, memo, scheduled_date, scheduled_time, received_time,
               web_link, account_email, label_ids, is_closed
        FROM google_emails
        WHERE {where}
        ORDER BY received_time DESC
    ''', params).fetchall()
    # 계정별 통계
    stats = conn.execute('''
        SELECT account_email,
               COUNT(*) as total,
               SUM(CASE WHEN label_ids LIKE '%UNREAD%' THEN 1 ELSE 0 END) as unread
        FROM google_emails
        WHERE mailbox_type='INBOX' AND is_closed=0
        GROUP BY account_email
    ''').fetchall()
    conn.close()

    stats_dict = {}
    for r in stats:
        short = r['account_email'].split('@')[0]
        stats_dict[r['account_email']] = {
            'short': short,
            'total': r['total'],
            'unread': r['unread'] or 0
        }

    return jsonify({
        'emails': [dict(r) for r in emails],
        'stats': stats_dict
    })

@app.route('/session_check')
def session_check():
    return jsonify(dict(session))

@app.route('/login')
def pd_login_route():
    return pd_login()

@app.route('/callback')
def pd_callback_route():
    return pd_callback()

@app.route('/logout')
def pd_logout_route():
    return pd_logout()

@app.route('/sync/clear')
def pd_sync_clear():
    try:
        conn = get_db()
        for t in ['calendar_cache','calendar_list','tasks_cache','task_lists',
                  'contacts_cache','contacts_extra','contacts_link',
                  'contact_groups','contact_lists','google_emails',
                  'email_labels','account_sync','sync_log','sqlite_sequence']:
            conn.execute(f'DELETE FROM {t}')
        conn.commit()
        conn.close()
        return jsonify({'ok': True, 'type': 'clear'})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)})

@app.route('/sync/clear_all')
def pd_sync_clear_all():
    try:
        conn = get_db()
        for t in ['accounts','calendar_cache','calendar_list','tasks_cache','task_lists',
                  'contacts_cache','contacts_extra','contacts_link',
                  'contact_groups','contact_lists','google_emails',
                  'email_labels','account_sync','sync_log','sqlite_sequence']:
            conn.execute(f'DELETE FROM {t}')
        conn.commit()
        conn.close()
        return jsonify({'ok': True, 'type': 'clear_all'})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)})

@app.route('/sync/<sync_type>')
def pd_sync(sync_type):
    try:
        from pd_sync_api import pd_sync_session, pd_sync_all_full, pd_sync_all_incr
        with pd_sync_session() as conn:
            if sync_type == 'full':
                pd_sync_all_full(conn)
            elif sync_type == 'incr':
                pd_sync_all_incr(conn)
        return jsonify({'ok': True, 'type': sync_type})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)})


@app.route('/schedule/update', methods=['POST'])
def schedule_update():
    d = request.json
    event_id = d.get('event_id')
    conn = get_db()
    fields, vals = [], []
    for col in ['title','start_dt','end_dt','location','description','is_done']:
        if col in d:
            fields.append(f'{col}=?')
            vals.append(d[col])
    if fields:
        vals.append(event_id)
        conn.execute(f"UPDATE calendar_cache SET {','.join(fields)},updated_at=datetime('now','localtime') WHERE event_id=?", vals)
        conn.commit()
    row = conn.execute('SELECT event_id,title,start_dt,end_dt,location,is_done,is_recurring,calendar_id,account_email FROM calendar_cache WHERE event_id=?', (event_id,)).fetchone()
    conn.close()
    return jsonify({'ok': True, 'event': dict(row) if row else {}})

@app.route('/tasks/update', methods=['POST'])
def tasks_update():
    d = request.json
    task_id = d.get('task_id')
    conn = get_db()
    fields, vals = [], []
    for col in ['title','due_date','status','notes']:
        if col in d:
            fields.append(f'{col}=?')
            vals.append(d[col])
    if fields:
        vals.append(task_id)
        conn.execute(f"UPDATE tasks_cache SET {','.join(fields)},updated_at=datetime('now','localtime') WHERE task_id=?", vals)
        conn.commit()
    row = conn.execute('SELECT task_id,list_id,title,due_date,status,notes,account_email FROM tasks_cache WHERE task_id=?', (task_id,)).fetchone()
    conn.close()
    return jsonify({'ok': True, 'task': dict(row) if row else {}})

@app.route('/emails/update', methods=['POST'])
def emails_update():
    d = request.json
    mail_pk = d.get('mail_pk')
    conn = get_db()
    fields, vals = [], []
    for col in ['memo','simple_notes','scheduled_date','scheduled_time','is_closed']:
        if col in d:
            fields.append(f'{col}=?')
            vals.append(d[col])
    if fields:
        vals.append(mail_pk)
        conn.execute(f"UPDATE google_emails SET {','.join(fields)} WHERE mail_pk=?", vals)
        conn.commit()
    row = conn.execute('SELECT mail_pk,subject,memo,scheduled_date,scheduled_time,is_closed,account_email FROM google_emails WHERE mail_pk=?', (mail_pk,)).fetchone()
    conn.close()
    return jsonify({'ok': True, 'email': dict(row) if row else {}})

@app.route('/emails/archive', methods=['POST'])
def emails_archive():
    d = request.json
    mail_pk = d.get('mail_pk')
    conn = get_db()
    conn.execute("UPDATE google_emails SET is_closed=1 WHERE mail_pk=?", (mail_pk,))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})

@app.route('/emails/read', methods=['POST'])
def emails_read():
    d = request.json
    message_id = d.get('message_id')
    conn = get_db()
    conn.execute("UPDATE google_emails SET label_ids=REPLACE(label_ids,'UNREAD,','') WHERE message_id=?", (message_id,))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})

@app.route('/emails/delete', methods=['POST'])
def emails_delete():
    d = request.json
    mail_pk = d.get('mail_pk')
    conn = get_db()
    conn.execute("DELETE FROM google_emails WHERE mail_pk=?", (mail_pk,))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})

@app.route('/schedule/delete', methods=['POST'])
def schedule_delete():
    d = request.json
    event_id = d.get('event_id')
    conn = get_db()
    conn.execute('DELETE FROM calendar_cache WHERE event_id=?', (event_id,))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})

@app.route('/tasks/delete', methods=['POST'])
def tasks_delete():
    d = request.json
    task_id = d.get('task_id')
    conn = get_db()
    conn.execute('DELETE FROM tasks_cache WHERE task_id=?', (task_id,))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})

@app.route('/schedule/toggle-done', methods=['POST'])
def schedule_toggle_done():
    d = request.json
    event_id = d.get('event_id')
    done = d.get('done', False)
    conn = get_db()
    conn.execute("UPDATE calendar_cache SET is_done=?,updated_at=datetime('now','localtime') WHERE event_id=?",
                 (1 if done else 0, event_id))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})

@app.route('/tasks/toggle', methods=['POST'])
def tasks_toggle():
    d = request.json
    task_id = d.get('task_id')
    status = d.get('status', 'needsAction')
    conn = get_db()
    conn.execute("UPDATE tasks_cache SET status=?,updated_at=datetime('now','localtime') WHERE task_id=?",
                 (status, task_id))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})

@app.route('/input/event')
def new_event():
    conn = get_db()
    accounts = conn.execute('SELECT email FROM accounts ORDER BY added_at').fetchall()
    calendars = conn.execute('SELECT account_email, calendar_id, name, color, is_primary FROM calendar_list ORDER BY account_email, is_primary DESC, name').fetchall()
    conn.close()
    from datetime import date
    return render_template('pd_new_event.html',
        accounts=[dict(a) for a in accounts],
        calendars=[dict(c) for c in calendars],
        today=date.today().strftime('%Y-%m-%d'))

@app.route('/input/task')
def new_task():
    conn = get_db()
    accounts = conn.execute('SELECT email FROM accounts ORDER BY added_at').fetchall()
    task_lists = conn.execute('SELECT account_email, list_id, name FROM task_lists ORDER BY account_email, name').fetchall()
    conn.close()
    from datetime import date
    return render_template('pd_new_task.html',
        accounts=[dict(a) for a in accounts],
        task_lists=[dict(t) for t in task_lists],
        today=date.today().strftime('%Y-%m-%d'))

@app.route('/schedule/create', methods=['POST'])
def schedule_create():
    import uuid
    d = request.json
    event_id = str(uuid.uuid4())
    conn = get_db()
    conn.execute("""
        INSERT INTO calendar_cache (account_email, calendar_id, event_id, title, start_dt, end_dt, location, description, is_done, is_recurring)
        VALUES (?,?,?,?,?,?,?,?,0,0)
    """, (d.get('account_email',''), d.get('calendar_id',''), event_id,
          d.get('title',''), d.get('start_dt',''), d.get('end_dt',''),
          d.get('location',''), d.get('description','')))
    conn.commit()
    conn.close()
    return jsonify({'ok': True, 'event_id': event_id})

@app.route('/tasks/create', methods=['POST'])
def tasks_create():
    import uuid
    d = request.json
    task_id = str(uuid.uuid4())
    conn = get_db()
    conn.execute("""
        INSERT INTO tasks_cache (account_email, list_id, task_id, title, due_date, notes, status)
        VALUES (?,?,?,?,?,?,'needsAction')
    """, (d.get('account_email',''), d.get('list_id',''), task_id,
          d.get('title',''), d.get('due_date',''), d.get('notes','')))
    conn.commit()
    conn.close()
    return jsonify({'ok': True, 'task_id': task_id})
if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)

# v1.0.0 (2026-06-05) 신설 - 5001 포트 독립 실행
# v1.0.1 (2026-06-05) home DB read 라우트 추가 (schedule/emails)
# v1.0.2 (2026-06-05) clear/clear_all 초기화 라우트 추가
# v1.0.3 (2026-06-06) pd_auth 로그인/콜백/로그아웃 라우트 추가
