"""
pd_emaillists.py - 메일 목록 모듈
v1.0.0 (2026-06-09) 신설
"""
from flask import Blueprint, render_template
import sqlite3

emaillists_bp = Blueprint('pd_emaillists', __name__)

def get_db():
    conn = sqlite3.connect('/home/ubuntu/ggcrm/pd.db', timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

@emaillists_bp.route('/email')
def email_list():
    conn = get_db()
    emails = conn.execute('''
        SELECT mail_pk, message_id, subject, sender_name, sender_address,
               snippet, memo, scheduled_date, scheduled_time, received_time,
               web_link, account_email, label_ids, is_closed
        FROM google_emails
        WHERE mailbox_type='INBOX' AND is_closed=0
        ORDER BY received_time DESC
    ''').fetchall()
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
        stats_dict[r['account_email']] = {'total': r['total'], 'unread': r['unread'] or 0}
    return render_template('pd_emaillists.html',
        emails=[dict(e) for e in emails],
        stats=stats_dict)

# v1.0.0 (2026-06-09) 신설
