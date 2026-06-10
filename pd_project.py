"""
pd_project.py - 프로젝트/할일 목록 모듈
v1.0.0 (2026-06-06) 신설 - task_lists=프로젝트, tasks_cache=할일, subtask 지원
"""
from flask import Blueprint, render_template, jsonify, request
import sqlite3

project_bp = Blueprint('pd_project', __name__)

def get_db():
    conn = sqlite3.connect('/home/ubuntu/ggcrm/pd.db', timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

@project_bp.route('/project')
def project_page():
    conn = get_db()
    accounts = conn.execute('SELECT email FROM accounts ORDER BY added_at').fetchall()
    conn.close()
    return render_template('pd_project.html',
        accounts=[r['email'] for r in accounts])

@project_bp.route('/project/data')
def project_data():
    account = request.args.get('account', '')
    conn = get_db()

    where = "AND t.account_email=?" if account else ""
    params = (account,) if account else ()

    # 프로젝트(task_lists)
    if account:
        projects = conn.execute(
            "SELECT list_id, name, account_email FROM task_lists WHERE account_email=? ORDER BY name",
            (account,)).fetchall()
    else:
        projects = conn.execute(
            "SELECT list_id, name, account_email FROM task_lists ORDER BY account_email, name").fetchall()

    # 전체 할일 (parent_id 포함)
    if account:
        tasks = conn.execute("""
            SELECT task_id, list_id, title, due_date, status, notes,
                   parent_id, account_email, recurrence_rule
            FROM tasks_cache
            WHERE account_email=?
            ORDER BY due_date ASC, title ASC
        """, (account,)).fetchall()
    else:
        tasks = conn.execute("""
            SELECT task_id, list_id, title, due_date, status, notes,
                   parent_id, account_email, recurrence_rule
            FROM tasks_cache
            ORDER BY account_email, due_date ASC, title ASC
        """).fetchall()

    conn.close()

    # 프로젝트별 할일 그룹핑
    task_map = {}  # task_id → task
    for t in tasks:
        task_map[t['task_id']] = dict(t)

    proj_list = []
    for p in projects:
        pid = p['list_id']
        # 이 프로젝트의 할일
        proj_tasks = [dict(t) for t in tasks if t['list_id'] == pid]

        # 주제(parent_id 없음) + 하위할일(parent_id 있음)
        top_tasks = [t for t in proj_tasks if not t.get('parent_id')]
        sub_tasks = [t for t in proj_tasks if t.get('parent_id')]

        # 주제별로 하위할일 연결
        for top in top_tasks:
            top['subtasks'] = [s for s in sub_tasks if s['parent_id'] == top['task_id']]

        # parent_id가 있지만 주제가 없는 고아 할일도 포함
        orphan_subs = [s for s in sub_tasks if not any(s['parent_id'] == t['task_id'] for t in top_tasks)]

        proj_list.append({
            'list_id': pid,
            'name': p['name'],
            'account_email': p['account_email'],
            'tasks': top_tasks,
            'orphans': orphan_subs,
            'total': len(proj_tasks),
            'done': len([t for t in proj_tasks if t['status'] == 'completed']),
        })

    return jsonify({'projects': proj_list})

# v1.0.0 (2026-06-06) 신설