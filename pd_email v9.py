"""
pd_email.py - 메일 상세 모듈
v1.0.0 (2026-06-06) 신설
v1.0.1 (2026-06-06) 계정/라벨 다중선택, 메모2줄, 본문표시
"""
from flask import Blueprint, render_template, jsonify, request
import sqlite3

email_bp = Blueprint('pd_email', __name__)

def get_db():
    conn = sqlite3.connect('/home/ubuntu/ggcrm/pd.db', timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

@email_bp.route('/email/<int:mail_pk>')
def email_detail(mail_pk):
    conn = get_db()
    row = conn.execute('''
        SELECT mail_pk, message_id, thread_id, subject, sender_name, sender_address,
               snippet, memo, simple_notes, label_ids, web_link, received_time,
               scheduled_date, scheduled_time, is_closed, contact_id,
               account_email, calendar_event_id, grade, class1, priority
        FROM google_emails WHERE mail_pk=?
    ''', (mail_pk,)).fetchone()
    if not row:
        conn.close()
        return '메일을 찾을 수 없습니다.', 404
    accounts = conn.execute('SELECT email FROM accounts ORDER BY added_at').fetchall()
    labels = conn.execute('SELECT account_email, label_id, name, label_type FROM email_labels ORDER BY account_email, name').fetchall()
    conn.close()
    # 현재 라벨 파싱
    current_labels = [l.strip() for l in (row['label_ids'] or '').split(',') if l.strip()]
    return render_template('pd_email.html',
        mail=dict(row),
        accounts=[dict(a) for a in accounts],
        labels=[dict(l) for l in labels],
        current_labels=current_labels)

@email_bp.route('/emails/update', methods=['POST'])
def emails_update():
    d = request.json
    mail_pk = d.get('mail_pk')
    conn = get_db()
    fields, vals = [], []
    for col in ['memo','simple_notes','scheduled_date','scheduled_time','is_closed','label_ids','account_email']:
        if col in d:
            fields.append(f'{col}=?')
            vals.append(d[col])
    if fields:
        vals.append(mail_pk)
        conn.execute(f"UPDATE google_emails SET {','.join(fields)} WHERE mail_pk=?", vals)
        conn.commit()
    conn.close()
    return jsonify({'ok': True})

@email_bp.route('/emails/archive', methods=['POST'])
def emails_archive():
    d = request.json
    mail_pk = d.get('mail_pk')
    conn = get_db()
    conn.execute("UPDATE google_emails SET is_closed=1 WHERE mail_pk=?", (mail_pk,))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})

@email_bp.route('/emails/read', methods=['POST'])
def emails_read():
    d = request.json
    message_id = d.get('message_id')
    conn = get_db()
    conn.execute("UPDATE google_emails SET label_ids=REPLACE(label_ids,'UNREAD,','') WHERE message_id=?", (message_id,))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})

@email_bp.route('/emails/delete', methods=['POST'])
def emails_delete():
    d = request.json
    mail_pk = d.get('mail_pk')
    conn = get_db()
    conn.execute("DELETE FROM google_emails WHERE mail_pk=?", (mail_pk,))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})

@email_bp.route('/emails/remind', methods=['POST'])
def emails_remind():
    d = request.json
    mail_pk = d.get('mail_pk')
    remind_date = d.get('remind_date')
    conn = get_db()
    conn.execute("UPDATE google_emails SET scheduled_date=? WHERE mail_pk=?", (remind_date, mail_pk))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})

# v1.0.0 (2026-06-06) 신설
# v1.0.1 (2026-06-06) 계정/라벨 다중선택 추가