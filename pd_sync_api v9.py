"""
pd_sync_api.py - ggCRM 동기화 통합 모듈
============================================================
[SYNC 5대항]
  1) 4대분야: calendar / tasks / contacts / email
  2) 3종류: full(전체) / incr(증분) / one(개별)
  3) 3방향: pull(Google->DB) / push(DB->Google) / read(DB->화면)
  4) 분야별 특이영역
  5) 계정: N개 (get_all_accounts() 루프)

[설계원칙]
  - 각 함수가 독립적으로 DB 열고 닫음
  - pd_auth.py와 락 충돌 없음
  - 부분 저장 허용 (씽크에 적합)
============================================================
v1.0.0 (2026-06-05) 신설
v1.1.0 (2026-06-06) 독립 DB 방식으로 전환 (락 충돌 해결)
"""

import sqlite3
from contextlib import contextmanager
from pd_auth import get_credentials, get_all_accounts
from googleapiclient.discovery import build
from datetime import datetime, timedelta
import pytz, json, concurrent.futures

KST = pytz.timezone('Asia/Seoul')
DB_PATH = '/home/ubuntu/ggcrm/pd.db'

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

@contextmanager
def pd_sync_session():
    """더미 컨텍스트 매니저 - 하위호환용"""
    yield None

# ============================================================
# CALENDAR
# ============================================================

def pd_calendar_sync_full():
    accounts = get_all_accounts()
    now = datetime.now(KST)
    time_min = (now - timedelta(days=30)).strftime('%Y-%m-%dT%H:%M:%SZ')
    time_max = (now + timedelta(days=60)).strftime('%Y-%m-%dT%H:%M:%SZ')
    for acc in accounts:
        try:
            creds = get_credentials(acc['email'])
            if not creds: continue
            service = build('calendar', 'v3', credentials=creds)
            cal_list_res = service.calendarList().list().execute()
            calendars = []
            conn = get_db()
            for cal_item in cal_list_res.get('items', []):
                conn.execute(
                    "INSERT INTO calendar_list (account_email, calendar_id, name, color, is_primary, updated_at) "
                    "VALUES (?,?,?,?,?,datetime('now','localtime')) "
                    "ON CONFLICT(account_email, calendar_id) DO UPDATE SET "
                    "name=excluded.name, color=excluded.color, updated_at=excluded.updated_at",
                    (acc['email'], cal_item['id'], cal_item.get('summary',''),
                     cal_item.get('backgroundColor',''), 1 if cal_item.get('primary') else 0)
                )
                calendars.append(cal_item['id'])
            conn.execute('DELETE FROM calendar_cache WHERE account_email=?', (acc['email'],))
            conn.execute("DELETE FROM account_sync WHERE account_email=? AND service LIKE 'calendar_%'", (acc['email'],))
            conn.commit()
            for cal_id in calendars:
                try:
                    page_token = None
                    while True:
                        res = service.events().list(
                            calendarId=cal_id, timeMin=time_min, timeMax=time_max,
                            singleEvents=True, maxResults=250, pageToken=page_token
                        ).execute()
                        for e in res.get('items', []):
                            if e.get('status') == 'cancelled': continue
                            start_dt = e['start'].get('dateTime', e['start'].get('date', ''))
                            end_dt   = e['end'].get('dateTime', e['end'].get('date', ''))
                            is_done = 1 if e.get('transparency') == 'transparent' else 0
                            is_recurring = 1 if e.get('recurringEventId') else 0
                            description = e.get('description', '')
                            recurrence_rule = ','.join(e.get('recurrence', []))
                            conn.execute(
                                "INSERT INTO calendar_cache "
                                "(account_email, calendar_id, event_id, title, start_dt, end_dt, "
                                "location, description, recurrence_rule, is_recurring, is_done, data, updated_at) "
                                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,datetime('now','localtime')) "
                                "ON CONFLICT(account_email, calendar_id, event_id) DO UPDATE SET "
                                "title=excluded.title, start_dt=excluded.start_dt, end_dt=excluded.end_dt, "
                                "location=excluded.location, description=excluded.description, "
                                "recurrence_rule=excluded.recurrence_rule, is_recurring=excluded.is_recurring, "
                                "is_done=excluded.is_done, data=excluded.data, updated_at=excluded.updated_at",
                                (acc['email'], cal_id, e.get('id',''),
                                 e.get('summary','(제목없음)'), start_dt, end_dt,
                                 e.get('location',''), description, recurrence_rule,
                                 is_recurring, is_done, json.dumps(e, ensure_ascii=False))
                            )
                        conn.commit()
                        page_token = res.get('nextPageToken')
                        if not page_token: break
                except: pass
            conn.close()
        except: pass

def pd_calendar_sync_incr():
    accounts = get_all_accounts()

    def sync_account(acc):
        try:
            creds = get_credentials(acc['email'])
            if not creds: return
            service = build('calendar', 'v3', credentials=creds)
            conn = get_db()
            cal_rows = conn.execute(
                'SELECT calendar_id FROM calendar_list WHERE account_email=?', (acc['email'],)
            ).fetchall()
            if not cal_rows:
                conn.close()
                pd_calendar_sync_full()
                return
            for cal in cal_rows:
                try:
                    row = conn.execute(
                        "SELECT sync_token FROM account_sync WHERE account_email=? AND service=?",
                        (acc['email'], 'calendar_'+cal['calendar_id'])
                    ).fetchone()
                    kwargs = {'calendarId': cal['calendar_id'], 'singleEvents': True, 'maxResults': 250}
                    if row and row['sync_token']:
                        kwargs['syncToken'] = row['sync_token']
                    else:
                        kwargs['timeMin'] = (datetime.now(KST) - timedelta(days=90)).strftime('%Y-%m-%dT%H:%M:%SZ')
                    new_token = None
                    while True:
                        res = service.events().list(**kwargs).execute()
                        for e in res.get('items', []):
                            if e.get('status') == 'cancelled':
                                conn.execute('DELETE FROM calendar_cache WHERE account_email=? AND event_id=?',
                                             (acc['email'], e['id']))
                            else:
                                start_dt = e['start'].get('dateTime', e['start'].get('date', ''))
                                end_dt   = e['end'].get('dateTime', e['end'].get('date', ''))
                                is_done = 1 if e.get('transparency') == 'transparent' else 0
                                is_recurring = 1 if e.get('recurringEventId') else 0
                                conn.execute(
                                    "INSERT INTO calendar_cache "
                                    "(account_email, calendar_id, event_id, title, start_dt, end_dt, "
                                    "location, description, recurrence_rule, is_recurring, is_done, data, updated_at) "
                                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,datetime('now','localtime')) "
                                    "ON CONFLICT(account_email, calendar_id, event_id) DO UPDATE SET "
                                    "title=excluded.title, start_dt=excluded.start_dt, end_dt=excluded.end_dt, "
                                    "location=excluded.location, description=excluded.description, "
                                    "recurrence_rule=excluded.recurrence_rule, is_recurring=excluded.is_recurring, "
                                    "is_done=excluded.is_done, data=excluded.data, updated_at=excluded.updated_at",
                                    (acc['email'], cal['calendar_id'], e.get('id',''),
                                     e.get('summary','(제목없음)'), start_dt, end_dt,
                                     e.get('location',''), e.get('description',''),
                                     ','.join(e.get('recurrence',[])),
                                     1 if e.get('recurringEventId') else 0, is_done,
                                     json.dumps(e, ensure_ascii=False))
                                )
                        conn.commit()
                        if res.get('nextPageToken'):
                            kwargs['pageToken'] = res['nextPageToken']
                            kwargs.pop('syncToken', None)
                        else:
                            new_token = res.get('nextSyncToken')
                            break
                    if new_token:
                        conn.execute(
                            "INSERT INTO account_sync (account_email, service, sync_token, synced_at) "
                            "VALUES (?,?,?,datetime('now','localtime')) "
                            "ON CONFLICT(account_email, service) DO UPDATE SET "
                            "sync_token=excluded.sync_token, synced_at=excluded.synced_at",
                            (acc['email'], 'calendar_'+cal['calendar_id'], new_token)
                        )
                        conn.commit()
                except Exception as ex:
                    if '410' in str(ex) or 'Sync token' in str(ex):
                        conn.execute("DELETE FROM account_sync WHERE account_email=? AND service=?",
                                     (acc['email'], 'calendar_'+cal['calendar_id']))
                        conn.commit()
            conn.close()
        except: pass

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        executor.map(sync_account, accounts)

def pd_calendar_sync_one(account_email, calendar_id, event_id):
    try:
        creds = get_credentials(account_email)
        if not creds: return False
        service = build('calendar', 'v3', credentials=creds)
        e = service.events().get(calendarId=calendar_id, eventId=event_id).execute()
        start_dt = e['start'].get('dateTime', e['start'].get('date', ''))
        end_dt   = e['end'].get('dateTime', e['end'].get('date', ''))
        is_done = 1 if e.get('transparency') == 'transparent' else 0
        is_recurring = 1 if e.get('recurringEventId') else 0
        description = e.get('description', '')
        recurrence_rule = ','.join(e.get('recurrence', []))
        conn = get_db()
        conn.execute(
            "INSERT INTO calendar_cache "
            "(account_email, calendar_id, event_id, title, start_dt, end_dt, "
            "location, description, recurrence_rule, is_recurring, is_done, data, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,datetime('now','localtime')) "
            "ON CONFLICT(account_email, calendar_id, event_id) DO UPDATE SET "
            "title=excluded.title, start_dt=excluded.start_dt, end_dt=excluded.end_dt, "
            "location=excluded.location, description=excluded.description, "
            "recurrence_rule=excluded.recurrence_rule, is_recurring=excluded.is_recurring, "
            "is_done=excluded.is_done, data=excluded.data, updated_at=excluded.updated_at",
            (account_email, calendar_id, e.get('id',''),
             e.get('summary','(제목없음)'), start_dt, end_dt,
             e.get('location',''), description, recurrence_rule,
             is_recurring, is_done, json.dumps(e, ensure_ascii=False))
        )
        conn.commit()
        conn.close()
        return True
    except: return False

def pd_calendar_push_one(account_email, calendar_id, event_data, action='insert'):
    try:
        creds = get_credentials(account_email)
        if not creds: return False, '인증 필요'
        service = build('calendar', 'v3', credentials=creds)
        if action == 'insert':
            result = service.events().insert(calendarId=calendar_id, body=event_data).execute()
            pd_calendar_sync_one(account_email, calendar_id, result['id'])
            return True, result['id']
        elif action == 'update':
            event_id = event_data.get('id')
            service.events().patch(calendarId=calendar_id, eventId=event_id, body=event_data).execute()
            pd_calendar_sync_one(account_email, calendar_id, event_id)
            return True, event_id
        elif action == 'delete':
            event_id = event_data.get('id')
            service.events().delete(calendarId=calendar_id, eventId=event_id).execute()
            conn = get_db()
            conn.execute('DELETE FROM calendar_cache WHERE account_email=? AND event_id=?',
                         (account_email, event_id))
            conn.commit()
            conn.close()
            return True, event_id
    except Exception as ex:
        return False, str(ex)

def pd_calendar_read(account_email=None, date_from=None, date_to=None):
    conn = get_db()
    sql = "SELECT * FROM calendar_cache WHERE 1=1"
    params = []
    if account_email:
        sql += " AND account_email=?"; params.append(account_email)
    if date_from:
        sql += " AND start_dt >= ?"; params.append(date_from)
    if date_to:
        sql += " AND start_dt <= ?"; params.append(date_to)
    sql += " ORDER BY start_dt ASC"
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]

# ============================================================
# TASKS
# ============================================================

def pd_tasks_sync_full():
    accounts = get_all_accounts()
    for acc in accounts:
        try:
            creds = get_credentials(acc['email'])
            if not creds: continue
            svc = build('tasks', 'v1', credentials=creds)
            lists_res = svc.tasklists().list(maxResults=20).execute()
            conn = get_db()
            for tl in lists_res.get('items', []):
                conn.execute(
                    "INSERT INTO task_lists (account_email, list_id, name, updated_at) "
                    "VALUES (?,?,?,datetime('now','localtime')) "
                    "ON CONFLICT(account_email, list_id) DO UPDATE SET "
                    "name=excluded.name, updated_at=excluded.updated_at",
                    (acc['email'], tl['id'], tl.get('title',''))
                )
                page_token = None
                while True:
                    res = svc.tasks().list(
                        tasklist=tl['id'], showCompleted=True,
                        showHidden=True, maxResults=100, pageToken=page_token
                    ).execute()
                    for t in res.get('items', []):
                        due_date = t.get('due','')[:10] if t.get('due') else ''
                        recurrence_rule = ','.join(t.get('recurrence', []))
                        conn.execute(
                            "INSERT INTO tasks_cache "
                            "(account_email, list_id, task_id, title, due_date, status, parent_id, notes, recurrence_rule, updated_at) "
                            "VALUES (?,?,?,?,?,?,?,?,?,datetime('now','localtime')) "
                            "ON CONFLICT(account_email, list_id, task_id) DO UPDATE SET "
                            "title=excluded.title, due_date=excluded.due_date, status=excluded.status, "
                            "parent_id=excluded.parent_id, notes=excluded.notes, "
                            "recurrence_rule=excluded.recurrence_rule, updated_at=excluded.updated_at",
                            (acc['email'], tl['id'], t.get('id',''), t.get('title',''), due_date,
                             t.get('status','needsAction'), t.get('parent',''), t.get('notes',''), recurrence_rule)
                        )
                    conn.commit()
                    page_token = res.get('nextPageToken')
                    if not page_token: break
            conn.execute(
                "INSERT INTO sync_log(account_email,sync_type,date_str,synced_at) "
                "VALUES(?,'tasks','all',datetime('now','localtime')) "
                "ON CONFLICT(account_email,sync_type,date_str) DO UPDATE SET synced_at=excluded.synced_at",
                (acc['email'],)
            )
            conn.commit()
            conn.close()
        except: pass

def pd_tasks_sync_incr():
    accounts = get_all_accounts()
    for acc in accounts:
        try:
            creds = get_credentials(acc['email'])
            if not creds: continue
            svc = build('tasks', 'v1', credentials=creds)
            conn = get_db()
            list_rows = conn.execute(
                'SELECT list_id FROM task_lists WHERE account_email=?', (acc['email'],)
            ).fetchall()
            if not list_rows:
                conn.close()
                pd_tasks_sync_full()
                continue
            for tl in list_rows:
                try:
                    row = conn.execute(
                        "SELECT sync_token FROM account_sync WHERE account_email=? AND service=?",
                        (acc['email'], 'tasks_'+tl['list_id'])
                    ).fetchone()
                    kwargs = {'tasklist': tl['list_id'], 'showCompleted': True, 'showHidden': True, 'maxResults': 100}
                    if row and row['sync_token']:
                        kwargs['updatedMin'] = row['sync_token']
                    res = svc.tasks().list(**kwargs).execute()
                    for t in res.get('items', []):
                        if t.get('deleted'):
                            conn.execute('DELETE FROM tasks_cache WHERE account_email=? AND task_id=?',
                                         (acc['email'], t['id']))
                        else:
                            due_date = t.get('due','')[:10] if t.get('due') else ''
                            recurrence_rule = ','.join(t.get('recurrence', []))
                            conn.execute(
                                "INSERT INTO tasks_cache "
                                "(account_email, list_id, task_id, title, due_date, status, parent_id, notes, recurrence_rule, updated_at) "
                                "VALUES (?,?,?,?,?,?,?,?,?,datetime('now','localtime')) "
                                "ON CONFLICT(account_email, list_id, task_id) DO UPDATE SET "
                                "title=excluded.title, due_date=excluded.due_date, status=excluded.status, "
                                "parent_id=excluded.parent_id, notes=excluded.notes, "
                                "recurrence_rule=excluded.recurrence_rule, updated_at=excluded.updated_at",
                                (acc['email'], tl['list_id'], t.get('id',''), t.get('title',''), due_date,
                                 t.get('status','needsAction'), t.get('parent',''), t.get('notes',''), recurrence_rule)
                            )
                    conn.execute(
                        "INSERT INTO account_sync (account_email, service, sync_token, synced_at) "
                        "VALUES (?,?,?,datetime('now','localtime')) "
                        "ON CONFLICT(account_email, service) DO UPDATE SET "
                        "sync_token=excluded.sync_token, synced_at=excluded.synced_at",
                        (acc['email'], 'tasks_'+tl['list_id'], datetime.now(KST).strftime('%Y-%m-%dT%H:%M:%SZ'))
                    )
                    conn.commit()
                except: pass
            conn.close()
        except: pass

def pd_tasks_sync_one(account_email, list_id, task_id):
    try:
        creds = get_credentials(account_email)
        if not creds: return False
        svc = build('tasks', 'v1', credentials=creds)
        t = svc.tasks().get(tasklist=list_id, task=task_id).execute()
        due_date = t.get('due','')[:10] if t.get('due') else ''
        recurrence_rule = ','.join(t.get('recurrence', []))
        conn = get_db()
        conn.execute(
            "INSERT INTO tasks_cache "
            "(account_email, list_id, task_id, title, due_date, status, parent_id, notes, recurrence_rule, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,datetime('now','localtime')) "
            "ON CONFLICT(account_email, list_id, task_id) DO UPDATE SET "
            "title=excluded.title, due_date=excluded.due_date, status=excluded.status, "
            "parent_id=excluded.parent_id, notes=excluded.notes, "
            "recurrence_rule=excluded.recurrence_rule, updated_at=excluded.updated_at",
            (account_email, list_id, t.get('id',''), t.get('title',''), due_date,
             t.get('status','needsAction'), t.get('parent',''), t.get('notes',''), recurrence_rule)
        )
        conn.commit()
        conn.close()
        return True
    except: return False

def pd_tasks_push_one(account_email, list_id, task_data, action='insert'):
    try:
        creds = get_credentials(account_email)
        if not creds: return False, '인증 필요'
        svc = build('tasks', 'v1', credentials=creds)
        if action == 'insert':
            result = svc.tasks().insert(tasklist=list_id, body=task_data).execute()
            pd_tasks_sync_one(account_email, list_id, result['id'])
        elif action == 'update':
            result = svc.tasks().patch(tasklist=list_id, task=task_data['id'], body=task_data).execute()
            pd_tasks_sync_one(account_email, list_id, result['id'])
        elif action == 'delete':
            svc.tasks().delete(tasklist=list_id, task=task_data['id']).execute()
            conn = get_db()
            conn.execute('DELETE FROM tasks_cache WHERE account_email=? AND task_id=?',
                         (account_email, task_data['id']))
            conn.commit()
            conn.close()
        elif action == 'complete':
            task_data['status'] = 'completed'
            result = svc.tasks().patch(tasklist=list_id, task=task_data['id'], body=task_data).execute()
            pd_tasks_sync_one(account_email, list_id, result['id'])
        return True, None
    except Exception as ex:
        return False, str(ex)

def pd_tasks_read(account_email=None, date=None):
    conn = get_db()
    sql = "SELECT * FROM tasks_cache WHERE status != 'completed'"
    params = []
    if account_email:
        sql += " AND account_email=?"; params.append(account_email)
    if date:
        sql += " AND due_date=?"; params.append(date)
    sql += " ORDER BY due_date ASC"
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]

# ============================================================
# CONTACTS
# ============================================================

def _pd_upsert_contact(conn, account_email, p):
    resource_name = p.get('resourceName','')
    names = p.get('names',[{}])
    orgs  = p.get('organizations',[{}])
    display_name = names[0].get('displayName','') if names else ''
    company      = orgs[0].get('name','') if orgs else ''
    phones = json.dumps([{'value':ph.get('value',''),'type':ph.get('type','')} for ph in p.get('phoneNumbers',[])], ensure_ascii=False)
    emails = json.dumps([{'value':em.get('value',''),'type':em.get('type','')} for em in p.get('emailAddresses',[])], ensure_ascii=False)
    addresses = json.dumps([{'value':ad.get('formattedValue',ad.get('streetAddress','')),'type':ad.get('type','')} for ad in p.get('addresses',[])], ensure_ascii=False)
    memberships = p.get('memberships',[])
    group_ids = json.dumps([m.get('contactGroupMembership',{}).get('contactGroupResourceName','') for m in memberships], ensure_ascii=False)
    bios = p.get('biographies',[{}])
    memo = bios[0].get('value','') if bios else ''
    conn.execute(
        "INSERT INTO contacts_cache "
        "(account_email, contact_id, display_name, company, phones, emails, addresses, group_ids, memo, etag, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,datetime('now','localtime')) "
        "ON CONFLICT(account_email, contact_id) DO UPDATE SET "
        "display_name=excluded.display_name, company=excluded.company, "
        "phones=excluded.phones, emails=excluded.emails, addresses=excluded.addresses, "
        "group_ids=excluded.group_ids, memo=excluded.memo, etag=excluded.etag, updated_at=excluded.updated_at",
        (account_email, resource_name, display_name, company, phones, emails, addresses, group_ids, memo, p.get('etag',''))
    )

def pd_contacts_sync_full():
    accounts = get_all_accounts()
    for acc in accounts:
        try:
            creds = get_credentials(acc['email'])
            if not creds: continue
            svc = build('people', 'v1', credentials=creds)
            conn = get_db()
            # contact_groups 가져오기
            try:
                groups_res = svc.contactGroups().list().execute()
                for g in groups_res.get('contactGroups', []):
                    conn.execute(
                        "INSERT INTO contact_groups (account_email, group_id, name, member_count, updated_at) "
                        "VALUES (?,?,?,?,datetime('now','localtime')) "
                        "ON CONFLICT(account_email, group_id) DO UPDATE SET "
                        "name=excluded.name, member_count=excluded.member_count, updated_at=excluded.updated_at",
                        (acc['email'], g.get('resourceName',''), g.get('name',''),
                         g.get('memberCount', 0))
                    )
                conn.commit()
            except: pass
            conn.execute('DELETE FROM contacts_cache WHERE account_email=?', (acc['email'],))
            conn.execute("DELETE FROM account_sync WHERE account_email=? AND service='contacts'", (acc['email'],))
            conn.commit()
            page_token = None
            while True:
                kwargs = {
                    'resourceName': 'people/me', 'pageSize': 1000,
                    'personFields': 'names,phoneNumbers,emailAddresses,organizations,addresses,biographies,memberships,metadata',
                    'requestSyncToken': True
                }
                if page_token: kwargs['pageToken'] = page_token
                res = svc.people().connections().list(**kwargs).execute()
                for p in res.get('connections', []):
                    _pd_upsert_contact(conn, acc['email'], p)
                conn.commit()
                new_token = res.get('nextSyncToken')
                page_token = res.get('nextPageToken')
                if not page_token:
                    if new_token:
                        conn.execute(
                            "INSERT INTO account_sync (account_email, service, sync_token, synced_at) "
                            "VALUES (?,?,?,datetime('now','localtime')) "
                            "ON CONFLICT(account_email, service) DO UPDATE SET "
                            "sync_token=excluded.sync_token, synced_at=excluded.synced_at",
                            (acc['email'], 'contacts', new_token)
                        )
                        conn.commit()
                    break
            conn.close()
        except: pass

def pd_contacts_sync_incr():
    accounts = get_all_accounts()
    for acc in accounts:
        try:
            creds = get_credentials(acc['email'])
            if not creds: continue
            conn = get_db()
            row = conn.execute(
                "SELECT sync_token FROM account_sync WHERE account_email=? AND service='contacts'",
                (acc['email'],)
            ).fetchone()
            if not row or not row['sync_token']:
                conn.close()
                pd_contacts_sync_full()
                continue
            svc = build('people', 'v1', credentials=creds)
            kwargs = {
                'resourceName': 'people/me', 'pageSize': 1000,
                'personFields': 'names,phoneNumbers,emailAddresses,organizations,addresses,biographies,memberships,metadata',
                'syncToken': row['sync_token'], 'requestSyncToken': True
            }
            res = svc.people().connections().list(**kwargs).execute()
            for p in res.get('connections', []):
                if p.get('metadata', {}).get('deleted'):
                    conn.execute('DELETE FROM contacts_cache WHERE contact_id=?', (p.get('resourceName',''),))
                else:
                    _pd_upsert_contact(conn, acc['email'], p)
            new_token = res.get('nextSyncToken')
            if new_token:
                conn.execute(
                    "INSERT INTO account_sync (account_email, service, sync_token, synced_at) "
                    "VALUES (?,?,?,datetime('now','localtime')) "
                    "ON CONFLICT(account_email, service) DO UPDATE SET "
                    "sync_token=excluded.sync_token, synced_at=excluded.synced_at",
                    (acc['email'], 'contacts', new_token)
                )
            conn.commit()
            conn.close()
        except Exception as ex:
            if '410' in str(ex) or 'Sync token' in str(ex):
                conn2 = get_db()
                conn2.execute("DELETE FROM account_sync WHERE account_email=? AND service='contacts'", (acc['email'],))
                conn2.commit()
                conn2.close()

def pd_contacts_sync_one(account_email, resource_name):
    try:
        creds = get_credentials(account_email)
        if not creds: return False
        svc = build('people', 'v1', credentials=creds)
        p = svc.people().get(
            resourceName=resource_name,
            personFields='names,phoneNumbers,emailAddresses,organizations,addresses,biographies,memberships,metadata'
        ).execute()
        conn = get_db()
        _pd_upsert_contact(conn, account_email, p)
        conn.commit()
        conn.close()
        return True
    except: return False

def pd_contacts_push_one(account_email, contact_data, action='insert'):
    try:
        creds = get_credentials(account_email)
        if not creds: return False, '인증 필요'
        svc = build('people', 'v1', credentials=creds)
        if action == 'insert':
            result = svc.people().createContact(body=contact_data).execute()
            pd_contacts_sync_one(account_email, result['resourceName'])
        elif action == 'update':
            result = svc.people().updateContact(
                resourceName=contact_data['resourceName'],
                updatePersonFields='names,phoneNumbers,emailAddresses,organizations,addresses,biographies,memberships',
                body=contact_data
            ).execute()
            pd_contacts_sync_one(account_email, result['resourceName'])
        elif action == 'delete':
            svc.people().deleteContact(resourceName=contact_data['resourceName']).execute()
            conn = get_db()
            conn.execute('DELETE FROM contacts_cache WHERE contact_id=?', (contact_data['resourceName'],))
            conn.commit()
            conn.close()
        return True, None
    except Exception as ex:
        return False, str(ex)

def pd_contacts_read(account_email=None, query=None):
    conn = get_db()
    sql = "SELECT * FROM contacts_cache WHERE 1=1"
    params = []
    if account_email:
        sql += " AND account_email=?"; params.append(account_email)
    if query:
        sql += " AND (display_name LIKE ? OR company LIKE ?)"; params.extend(['%'+query+'%','%'+query+'%'])
    sql += " ORDER BY display_name ASC"
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]

# ============================================================
# EMAIL
# ============================================================

def pd_email_sync_full():
    import re
    from email.utils import parsedate_to_datetime
    accounts = get_all_accounts()
    for acc in accounts:
        try:
            creds = get_credentials(acc['email'])
            if not creds: continue
            service = build('gmail', 'v1', credentials=creds)
            inbox_ids = set()
            page_token = None
            while True:
                res = service.users().messages().list(
                    userId='me', labelIds=['INBOX'], maxResults=500, pageToken=page_token
                ).execute()
                for m in res.get('messages', []): inbox_ids.add(m['id'])
                page_token = res.get('nextPageToken')
                if not page_token: break
            conn = get_db()
            # email_labels 가져오기
            try:
                labels_res = service.users().labels().list(userId='me').execute()
                for lbl in labels_res.get('labels', []):
                    conn.execute(
                        "INSERT INTO email_labels (account_email, label_id, name, label_type, updated_at) "
                        "VALUES (?,?,?,?,datetime('now','localtime')) "
                        "ON CONFLICT(account_email, label_id) DO UPDATE SET "
                        "name=excluded.name, label_type=excluded.label_type, updated_at=excluded.updated_at",
                        (acc['email'], lbl.get('id',''), lbl.get('name',''), lbl.get('type',''))
                    )
                conn.commit()
            except: pass
            for mid in inbox_ids:
                row = conn.execute('SELECT is_edited FROM google_emails WHERE message_id=?', (mid,)).fetchone()
                if row and row['is_edited'] == 1: continue
                try:
                    msg = service.users().messages().get(
                        userId='me', id=mid, format='metadata',
                        metadataHeaders=['Subject','From','Date']
                    ).execute()
                    headers = {h['name']: h['value'] for h in msg['payload']['headers']}
                    subject = headers.get('Subject', '(제목없음)')
                    sender_raw = headers.get('From', '')
                    m2 = re.match(r'^(.*?)\s*<(.+?)>\s*$', sender_raw or '')
                    sender_name = m2.group(1).strip().strip('"') if m2 else ''
                    sender_address = m2.group(2).strip() if m2 else sender_raw.strip()
                    label_ids = ','.join(msg.get('labelIds', []))
                    date_str = headers.get('Date', '')
                    try:
                        recv_dt = parsedate_to_datetime(date_str).astimezone(KST).strftime('%Y-%m-%d %H:%M:%S')
                    except: recv_dt = None
                    web_link = f"https://mail.google.com/mail/u/0/#inbox/{mid}"
                    conn.execute(
                        "INSERT INTO google_emails "
                        "(google_id, message_id, thread_id, subject, sender, sender_name, sender_address, "
                        "snippet, label_ids, mailbox_type, web_link, received_time, account_email) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) "
                        "ON CONFLICT(message_id) DO UPDATE SET "
                        "subject=excluded.subject, sender_name=excluded.sender_name, "
                        "sender_address=excluded.sender_address, snippet=excluded.snippet, "
                        "label_ids=excluded.label_ids, last_sync_time=datetime('now','localtime') "
                        "WHERE google_emails.is_edited=0",
                        (acc['email'], mid, msg.get('threadId',''), subject, sender_raw,
                         sender_name, sender_address, msg.get('snippet','')[:200],
                         label_ids, 'INBOX', web_link, recv_dt, acc['email'])
                    )
                except: pass
            conn.commit()
            if inbox_ids:
                placeholders = ','.join(['?']*len(inbox_ids))
                conn.execute(
                    f"UPDATE google_emails SET is_closed=1 "
                    f"WHERE account_email=? AND mailbox_type='INBOX' AND is_closed=0 "
                    f"AND message_id NOT IN ({placeholders})",
                    [acc['email']] + list(inbox_ids)
                )
            conn.commit()
            conn.close()
        except: pass

def pd_email_sync_incr():
    import re
    from email.utils import parsedate_to_datetime
    accounts = get_all_accounts()
    for acc in accounts:
        try:
            creds = get_credentials(acc['email'])
            if not creds: continue
            service = build('gmail', 'v1', credentials=creds)
            inbox_ids = set()
            page_token = None
            while True:
                res = service.users().messages().list(
                    userId='me', labelIds=['INBOX'], maxResults=500, pageToken=page_token
                ).execute()
                for m in res.get('messages', []): inbox_ids.add(m['id'])
                page_token = res.get('nextPageToken')
                if not page_token: break
            conn = get_db()
            for mid in inbox_ids:
                row = conn.execute('SELECT is_edited, label_ids FROM google_emails WHERE message_id=?', (mid,)).fetchone()
                if row:
                    try:
                        msg = service.users().messages().get(userId='me', id=mid, format='minimal').execute()
                        new_labels = ','.join(msg.get('labelIds', []))
                        if row['label_ids'] != new_labels and row['is_edited'] == 0:
                            conn.execute('UPDATE google_emails SET label_ids=? WHERE message_id=?', (new_labels, mid))
                    except: pass
                    continue
                try:
                    msg = service.users().messages().get(
                        userId='me', id=mid, format='metadata',
                        metadataHeaders=['Subject','From','Date']
                    ).execute()
                    headers = {h['name']: h['value'] for h in msg['payload']['headers']}
                    subject = headers.get('Subject', '(제목없음)')
                    sender_raw = headers.get('From', '')
                    m2 = re.match(r'^(.*?)\s*<(.+?)>\s*$', sender_raw or '')
                    sender_name = m2.group(1).strip().strip('"') if m2 else ''
                    sender_address = m2.group(2).strip() if m2 else sender_raw.strip()
                    label_ids = ','.join(msg.get('labelIds', []))
                    date_str = headers.get('Date', '')
                    try:
                        recv_dt = parsedate_to_datetime(date_str).astimezone(KST).strftime('%Y-%m-%d %H:%M:%S')
                    except: recv_dt = None
                    web_link = f"https://mail.google.com/mail/u/0/#inbox/{mid}"
                    conn.execute(
                        "INSERT INTO google_emails "
                        "(google_id, message_id, thread_id, subject, sender, sender_name, sender_address, "
                        "snippet, label_ids, mailbox_type, web_link, received_time, account_email) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) "
                        "ON CONFLICT(message_id) DO NOTHING",
                        (acc['email'], mid, msg.get('threadId',''), subject, sender_raw,
                         sender_name, sender_address, msg.get('snippet','')[:200],
                         label_ids, 'INBOX', web_link, recv_dt, acc['email'])
                    )
                except: pass
            conn.commit()
            if inbox_ids:
                placeholders = ','.join(['?']*len(inbox_ids))
                conn.execute(
                    f"UPDATE google_emails SET is_closed=1 "
                    f"WHERE account_email=? AND mailbox_type='INBOX' AND is_closed=0 "
                    f"AND message_id NOT IN ({placeholders})",
                    [acc['email']] + list(inbox_ids)
                )
            conn.commit()
            conn.close()
        except: pass

def pd_email_push_one(account_email, message_id, action):
    try:
        creds = get_credentials(account_email)
        if not creds: return False, '인증 필요'
        service = build('gmail', 'v1', credentials=creds)
        conn = get_db()
        if action == 'archive':
            service.users().messages().modify(userId='me', id=message_id, body={'removeLabelIds': ['INBOX']}).execute()
            conn.execute('UPDATE google_emails SET is_closed=1 WHERE message_id=? AND account_email=?', (message_id, account_email))
        elif action == 'delete':
            service.users().messages().trash(userId='me', id=message_id).execute()
            conn.execute('UPDATE google_emails SET is_closed=1 WHERE message_id=? AND account_email=?', (message_id, account_email))
        elif action == 'read':
            service.users().messages().modify(userId='me', id=message_id, body={'removeLabelIds': ['UNREAD']}).execute()
            conn.execute("UPDATE google_emails SET label_ids=REPLACE(label_ids,'UNREAD,','') WHERE message_id=? AND account_email=?", (message_id, account_email))
        elif action == 'unread':
            service.users().messages().modify(userId='me', id=message_id, body={'addLabelIds': ['UNREAD']}).execute()
        conn.commit()
        conn.close()
        return True, action
    except Exception as ex:
        return False, str(ex)

def pd_email_read(account_email=None, mailbox_type='INBOX'):
    conn = get_db()
    sql = "SELECT * FROM google_emails WHERE is_closed=0 AND mailbox_type=?"
    params = [mailbox_type]
    if account_email:
        sql += " AND account_email=?"; params.append(account_email)
    sql += " ORDER BY received_time DESC"
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]

# ============================================================
# 통합 sync
# ============================================================

def pd_sync_all_full(conn=None):
    pd_calendar_sync_full()
    pd_tasks_sync_full()
    pd_contacts_sync_full()
    pd_email_sync_full()

def pd_sync_all_incr(conn=None):
    pd_calendar_sync_incr()
    pd_tasks_sync_incr()
    pd_contacts_sync_incr()
    pd_email_sync_incr()

# ============================================================
# v1.0.0 (2026-06-05) 신설 - SYNC 5대항 기반 설계
# v1.1.0 (2026-06-06) 독립 DB 방식으로 전환 (락 충돌 해결)
# ============================================================
