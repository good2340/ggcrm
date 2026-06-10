"""
pd_tasks.py - 할일 상세 모듈
v1.0.0 (2026-06-06) 신설
v1.0.1 (2026-06-06) 계정/목록 추가, 시간포함, 반복내용, 리마인더, 완료→홈
"""
from flask import Blueprint, render_template, jsonify, request
import sqlite3

tasks_bp = Blueprint('pd_tasks', __name__)

def get_db():
    conn = sqlite3.connect('/home/ubuntu/ggcrm/pd.db', timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

@tasks_bp.route('/tasks/<task_id>')
def task_detail(task_id):
    conn = get_db()
    row = conn.execute('''
        SELECT t.task_id, t.title, t.due_date, t.status, t.notes,
               t.recurrence_rule, t.parent_id, t.account_email, t.list_id,
               tl.name as list_name
        FROM tasks_cache t
        LEFT JOIN task_lists tl ON t.list_id=tl.list_id AND t.account_email=tl.account_email
        WHERE t.task_id=?
    ''', (task_id,)).fetchone()
    if not row:
        conn.close()
        return '할일을 찾을 수 없습니다.', 404
    accounts = conn.execute('SELECT email FROM accounts ORDER BY added_at').fetchall()
    task_lists = conn.execute('SELECT account_email, list_id, name FROM task_lists ORDER BY account_email, name').fetchall()
    conn.close()
    return render_template('pd_tasks.html',
        task=dict(row),
        accounts=[dict(a) for a in accounts],
        task_lists=[dict(t) for t in task_lists])

@tasks_bp.route('/tasks/update', methods=['POST'])
def tasks_update():
    d = request.json
    task_id = d.get('task_id')
    conn = get_db()
    fields, vals = [], []
    for col in ['title','due_date','status','notes','list_id','account_email']:
        if col in d:
            fields.append(f'{col}=?')
            vals.append(d[col])
    if fields:
        vals.append(task_id)
        conn.execute(f"UPDATE tasks_cache SET {','.join(fields)},updated_at=datetime('now','localtime') WHERE task_id=?", vals)
        conn.commit()
    row = conn.execute('SELECT * FROM tasks_cache WHERE task_id=?', (task_id,)).fetchone()
    conn.close()
    return jsonify({'ok': True, 'task': dict(row) if row else {}})

@tasks_bp.route('/tasks/toggle', methods=['POST'])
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

@tasks_bp.route('/tasks/delete', methods=['POST'])
def tasks_delete():
    d = request.json
    task_id = d.get('task_id')
    conn = get_db()
    conn.execute('DELETE FROM tasks_cache WHERE task_id=?', (task_id,))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})

@tasks_bp.route('/tasks/update-date', methods=['POST'])
def tasks_update_date():
    d = request.json
    task_id = d.get('task_id')
    date = d.get('date','')
    conn = get_db()
    conn.execute("UPDATE tasks_cache SET due_date=?,updated_at=datetime('now','localtime') WHERE task_id=?", (date, task_id))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})


@tasks_bp.route('/input/task')
def new_task():
    conn = get_db()
    accounts = conn.execute('SELECT email FROM accounts ORDER BY added_at').fetchall()
    task_lists = conn.execute('SELECT account_email, list_id, name FROM task_lists ORDER BY account_email, name').fetchall()
    conn.close()
    from datetime import date
    today = date.today().strftime('%Y-%m-%d')
    task = {'task_id':'','title':'','due_date':today,'status':'needsAction','notes':'',
            'recurrence_rule':'','parent_id':'','account_email':'good2340@gmail.com',
            'list_id':'','list_name':'할일'}
    return render_template('pd_tasks.html',
        task=task, mode='new',
        accounts=[dict(a) for a in accounts],
        task_lists=[dict(t) for t in task_lists],
        today=today)

@tasks_bp.route('/tasks/create', methods=['POST'])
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
# v1.0.0 (2026-06-06) 신설
# v1.0.1 (2026-06-06) 계정/목록 추가