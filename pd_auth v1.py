"""
pd_auth.py - PD 독립앱 인증 모듈
v1.0.0 (2026-06-06) 신설 - pd.db 사용, /pd 리다이렉트=> / 리다이렉트
"""
import os, json
from flask import redirect, session, request
from google_auth_oauthlib.flow import Flow
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
import sqlite3

os.environ['OAUTHLIB_INSECURE_TRANSPORT'] = '1'

CLIENT_SECRETS_FILE = os.path.expanduser('~/ggcrm/client_secret.json')
SCOPES = [
    'openid',
    'https://www.googleapis.com/auth/userinfo.email',
    'https://www.googleapis.com/auth/contacts',
    'https://www.googleapis.com/auth/contacts.other.readonly',
    'https://www.googleapis.com/auth/calendar',
    'https://www.googleapis.com/auth/tasks',
    'https://www.googleapis.com/auth/gmail.modify'
]
REDIRECT_URI = 'https://ggcrm.duckdns.org/callback'

def get_db():
    conn = sqlite3.connect('/home/ubuntu/ggcrm/pd.db', timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

def save_credentials(email, creds):
    creds_dict = {
        'token': creds.token,
        'refresh_token': creds.refresh_token,
        'token_uri': creds.token_uri,
        'client_id': creds.client_id,
        'client_secret': creds.client_secret,
        'scopes': list(creds.scopes) if creds.scopes else []
    }
    conn = get_db()
    conn.execute(
        "INSERT INTO accounts (email, creds_json, is_active) VALUES (?,?,1) "
        "ON CONFLICT(email) DO UPDATE SET creds_json=?, is_active=1",
        (email, json.dumps(creds_dict), json.dumps(creds_dict))
    )
    conn.execute('UPDATE accounts SET is_active=0 WHERE email!=?', (email,))
    conn.commit()
    conn.close()

def get_credentials(email=None):
    conn = get_db()
    if email:
        row = conn.execute('SELECT * FROM accounts WHERE email=?', (email,)).fetchone()
    else:
        row = conn.execute('SELECT * FROM accounts WHERE is_active=1').fetchone()
        if not row:
            row = conn.execute('SELECT * FROM accounts ORDER BY added_at DESC').fetchone()
    conn.close()

    if not row or not row['creds_json']:
        if 'credentials' in session:
            return Credentials(**session['credentials'])
        return None

    creds_dict = json.loads(row['creds_json'])
    creds = Credentials(**creds_dict)

    if creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            save_credentials(row['email'], creds)
        except Exception:
            return None
    return creds

def get_all_accounts():
    conn = get_db()
    rows = conn.execute('SELECT email, nickname, is_active FROM accounts ORDER BY added_at').fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_active_email():
    conn = get_db()
    row = conn.execute('SELECT email FROM accounts WHERE is_active=1').fetchone()
    conn.close()
    if row: return row['email']
    return session.get('email', '')

def set_active_account(email):
    conn = get_db()
    conn.execute('UPDATE accounts SET is_active=0')
    conn.execute('UPDATE accounts SET is_active=1 WHERE email=?', (email,))
    conn.commit()
    conn.close()
    session['email'] = email

def pd_login():
    login_hint = request.args.get('hint', '')
    flow = Flow.from_client_secrets_file(CLIENT_SECRETS_FILE, scopes=SCOPES)
    flow.redirect_uri = REDIRECT_URI
    kwargs = {'access_type': 'offline', 'include_granted_scopes': 'true', 'prompt': 'consent'}
    if login_hint:
        kwargs['login_hint'] = login_hint
        session['login_hint'] = login_hint
    auth_url, state = flow.authorization_url(**kwargs)
    if hasattr(flow, 'code_verifier'):
        session['code_verifier'] = flow.code_verifier
    session['state'] = state
    session['pd_login'] = True
    return redirect(auth_url)

def pd_callback():
    flow = Flow.from_client_secrets_file(CLIENT_SECRETS_FILE, scopes=SCOPES, state=session['state'])
    flow.redirect_uri = REDIRECT_URI
    if 'code_verifier' in session:
        flow.code_verifier = session['code_verifier']
    os.environ['OAUTHLIB_RELAX_TOKEN_SCOPE'] = '1'
    flow.fetch_token(authorization_response=request.url)
    credentials = flow.credentials
    svc = build('oauth2', 'v2', credentials=credentials)
    user_info = svc.userinfo().get().execute()
    email = user_info.get('email')
    save_credentials(email, credentials)
    session.permanent = True
    session['email'] = email
    session['auth_status'] = '인증 완료'
    session['credentials'] = {
        'token': credentials.token,
        'refresh_token': credentials.refresh_token,
        'token_uri': credentials.token_uri,
        'client_id': credentials.client_id,
        'client_secret': credentials.client_secret,
        'scopes': credentials.scopes
    }
    return redirect('/')

def pd_logout():
    session.clear()
    return redirect('/')

# v1.0.0 (2026-06-06) 신설 - pd.db 사용, / 리다이렉트
