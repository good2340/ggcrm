"""
pd_calendar.py - 일정 상세 모듈
v1.0.0 (2026-06-06) 신설
v1.0.1 (2026-06-06) 계정/달력 목록 추가, 날짜단순화, 60분기본, 반복내용, 리마인더, 완료→홈
"""
from flask import Blueprint, render_template, jsonify, request
import sqlite3

cal_bp = Blueprint('pd_calendar', __name__)

def get_db():
    conn = sqlite3.connect('/home/ubuntu/ggcrm/pd.db', timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

@cal_bp.route('/calendar/<event_id>')
def calendar_detail(event_id):
    conn = get_db()
    row = conn.execute('''
        SELECT event_id, title, start_dt, end_dt, location, description,
               is_recurring, recurrence_rule, is_done, calendar_id, account_email, data
        FROM calendar_cache WHERE event_id=?
    ''', (event_id,)).fetchone()
    if not row:
        conn.close()
        return '일정을 찾을 수 없습니다.', 404
    accounts = conn.execute('SELECT email FROM accounts ORDER BY added_at').fetchall()
    calendars = conn.execute('SELECT account_email, calendar_id, name, color FROM calendar_list ORDER BY account_email, is_primary DESC, name').fetchall()
    conn.close()
    return render_template('pd_calendar.html',
        ev=dict(row),
        accounts=[dict(a) for a in accounts],
        calendars=[dict(c) for c in calendars])

@cal_bp.route('/schedule/update', methods=['POST'])
def schedule_update():
    d = request.json
    event_id = d.get('event_id')
    conn = get_db()
    fields, vals = [], []
    for col in ['title','start_dt','end_dt','location','description','is_done','calendar_id','account_email']:
        if col in d:
            fields.append(f'{col}=?')
            vals.append(d[col])
    if fields:
        vals.append(event_id)
        conn.execute(f"UPDATE calendar_cache SET {','.join(fields)},updated_at=datetime('now','localtime') WHERE event_id=?", vals)
        conn.commit()
    row = conn.execute('SELECT * FROM calendar_cache WHERE event_id=?', (event_id,)).fetchone()
    conn.close()
    return jsonify({'ok': True, 'event': dict(row) if row else {}})

@cal_bp.route('/schedule/toggle-done', methods=['POST'])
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

@cal_bp.route('/schedule/delete', methods=['POST'])
def schedule_delete():
    d = request.json
    event_id = d.get('event_id')
    conn = get_db()
    conn.execute('DELETE FROM calendar_cache WHERE event_id=?', (event_id,))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})


@cal_bp.route('/input/event')
def new_event():
    conn = get_db()
    accounts = conn.execute('SELECT email FROM accounts ORDER BY added_at').fetchall()
    calendars = conn.execute('SELECT account_email, calendar_id, name, color, is_primary FROM calendar_list ORDER BY account_email, is_primary DESC, name').fetchall()
    conn.close()
    from datetime import date
    today = date.today().strftime('%Y-%m-%d')
    ev = {'event_id':'','title':'','start_dt':today+'T09:00:00','end_dt':today+'T10:00:00',
          'location':'','description':'','is_recurring':0,'recurrence_rule':'','is_done':0,
          'calendar_id':'','account_email':'good2340@gmail.com'}
    return render_template('pd_calendar.html',
        ev=ev, mode='new',
        accounts=[dict(a) for a in accounts],
        calendars=[dict(c) for c in calendars],
        today=today)

@cal_bp.route('/schedule/create', methods=['POST'])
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
# v1.0.0 (2026-06-06) 신설
# v1.0.1 (2026-06-06) 계정/달력 목록 추가