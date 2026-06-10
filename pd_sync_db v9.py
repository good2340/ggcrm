"""
pd_sync_db.py - ggCRM 동기화 공통 모듈
============================================================
Home/Search/Input/Compare 4개 프로그램 공통 사용

[기능]
  sync_full()  - 전체연동 (Google → pd.db 전체)
  sync_incr()  - 변동연동 (Google → pd.db 변경분만)
  sync_one()   - 단일연동 (특정 항목 1개)

[사용법]
  from pd_sync_db import sync_full, sync_incr, sync_one
  sync_incr()  # 변동연동

============================================================
v1.0.0 (2026-06-05) 신설 - 4개 프로그램 공통 sync 모듈
"""

import sqlite3
from pd_auth import get_credentials, get_all_accounts

def get_db():
    conn = sqlite3.connect('/home/ubuntu/ggcrm/pd.db', timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

def sync_full():
    """전체연동 - Google → pd.db 전체 동기화"""
    from pd_sync_api import pd_sync_session, pd_sync_all_full
    with pd_sync_session() as conn:
        pd_sync_all_full(conn)

def sync_incr():
    """변동연동 - Google → pd.db 변경분만 동기화"""
    from pd_sync_api import pd_sync_session, pd_sync_all_incr
    with pd_sync_session() as conn:
        pd_sync_all_incr(conn)

def sync_one(domain, account_email, **kwargs):
    """
    단일연동 - 특정 항목 1개 동기화
    - domain: calendar/tasks/contacts/email
    - account_email: 계정
    - kwargs: domain별 추가 파라미터
      calendar: calendar_id, event_id
      tasks: list_id, task_id
      contacts: resource_name
      email: message_id, action
    """
    from pd_sync_api import pd_sync_session
    with pd_sync_session() as conn:
        if domain == 'calendar':
            from pd_sync_api import pd_calendar_sync_one
            pd_calendar_sync_one(conn, account_email, kwargs.get('calendar_id'), kwargs.get('event_id'))
        elif domain == 'tasks':
            from pd_sync_api import pd_tasks_sync_one
            pd_tasks_sync_one(conn, account_email, kwargs.get('list_id'), kwargs.get('task_id'))
        elif domain == 'contacts':
            from pd_sync_api import pd_contacts_sync_one
            pd_contacts_sync_one(conn, account_email, kwargs.get('resource_name'))
        elif domain == 'email':
            from pd_sync_api import pd_email_push_one
            pd_email_push_one(conn, account_email, kwargs.get('message_id'), kwargs.get('action'))

# ============================================================
# v1.0.0 (2026-06-05) 신설 - 4개 프로그램 공통 sync 모듈
# ============================================================
