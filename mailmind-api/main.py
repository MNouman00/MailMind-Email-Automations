import os
import re
import base64
from datetime import datetime
from typing import List, Optional
from email.mime.text import MIMEText
from agent import mail_agent, draft_agent, task_agent
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from gmail_auth import get_flow, save_token, get_gmail_service

app = FastAPI(title="MailMind API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Models ---
class Triage(BaseModel):
    category: str
    priority: int
    sentiment: str
    requires_human: bool
    rationale: str

class Email(BaseModel):
    id: str
    from_: str = Field(alias="from")
    to: List[str]
    subject: str
    body: str
    received_at: str
    triage: Optional[Triage] = None
    summary: Optional[str] = None
    draft: Optional[dict] = None

    class Config:
        populate_by_name = True

# --- In-Memory cache for AI results ---
AI_CACHE = {}

# --- Auth Endpoints ---
@app.get("/auth/google")
def auth_google():
    flow = get_flow()
    auth_url, _ = flow.authorization_url(prompt='consent')
    return RedirectResponse(auth_url)

@app.get("/auth/google/callback")
def auth_callback(error: str = None, code: str = None):
    if error:
        print(f"Authentication failed: {error}")
        return RedirectResponse("http://localhost:3000/inbox")
        
    if not code:
        return RedirectResponse("http://localhost:3000/inbox")

    flow = get_flow()
    flow.fetch_token(code=code)
    save_token(flow.credentials)
    return RedirectResponse("http://localhost:3000/inbox")

@app.post("/auth/disconnect")
def disconnect_gmail():
    if os.path.exists("token.json"):
        os.remove("token.json")
    return {"message": "Disconnected successfully"}

# --- Helper to extract email body ---
def extract_body(payload):
    body = ""
    if 'parts' in payload:
        for part in payload['parts']:
            mime = part.get('mimeType', '')
            if mime == 'text/plain' and 'data' in part.get('body', {}):
                return base64.urlsafe_b64decode(part['body']['data']).decode('utf-8')
            elif mime == 'text/html' and 'data' in part.get('body', {}):
                html = base64.urlsafe_b64decode(part['body']['data']).decode('utf-8')
                # Simple HTML tag stripper
                body = re.sub('<[^<]+?>', '', html)
            elif mime.startswith('multipart/'):
                body = extract_body(part)
                if body: return body
    elif 'body' in payload and 'data' in payload['body']:
        body = base64.urlsafe_b64decode(payload['body']['data']).decode('utf-8')
    return body

# --- Email Endpoints ---
@app.get("/emails")
def list_emails():
    try:
        service = get_gmail_service()
        # Fetch 50 emails to give a fuller list
        results = service.users().messages().list(userId='me', maxResults=50).execute()
        messages = results.get('messages', [])
        
        emails = []
        for msg in messages:
            m = service.users().messages().get(userId='me', id=msg['id'], format='full').execute()
            headers = {h['name']: h['value'] for h in m['payload']['headers']}
            
            body = extract_body(m['payload'])
            if not body:
                body = m.get('snippet', '')

            email_obj = Email(
                id=m['id'], 
                from_=headers.get('From', 'Unknown'), 
                to=[headers.get('To', '')],
                subject=headers.get('Subject', 'No Subject'), 
                body=body,
                received_at=datetime.fromtimestamp(int(m['internalDate'])/1000).isoformat(),
            )
            
            if m['id'] in AI_CACHE:
                if "summary" in AI_CACHE[m['id']]: email_obj.summary = AI_CACHE[m['id']]["summary"]
                if "draft" in AI_CACHE[m['id']]: email_obj.draft = AI_CACHE[m['id']]["draft"]

            emails.append(email_obj)
            
        # SORT: Newest first
        emails.sort(key=lambda x: x.received_at, reverse=True)
            
        return {"items": emails, "total": len(emails)}
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Gmail Auth Error: {str(e)}")
@app.get("/emails/{email_id}")
def get_email(email_id: str):
    try:
        service = get_gmail_service()
        m = service.users().messages().get(userId='me', id=email_id, format='full').execute()
        headers = {h['name']: h['value'] for h in m['payload']['headers']}
        
        body = extract_body(m['payload'])
        if not body:
            body = m.get('snippet', '')

        email_obj = Email(
            id=m['id'], from_=headers.get('From', 'Unknown'), to=[headers.get('To', '')],
            subject=headers.get('Subject', 'No Subject'), body=body,
            received_at=datetime.fromtimestamp(int(m['internalDate'])/1000).isoformat(),
        )
        
        if email_id in AI_CACHE:
             if "summary" in AI_CACHE[email_id]: email_obj.summary = AI_CACHE[email_id]["summary"]
             if "draft" in AI_CACHE[email_id]: email_obj.draft = AI_CACHE[email_id]["draft"]
                 
        return email_obj
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))

# --- AI Endpoints ---
@app.post("/emails/{email_id}/summary")
def generate_summary(email_id: str):
    try:
        service = get_gmail_service()
        m = service.users().messages().get(userId='me', id=email_id, format='full').execute()
        body = extract_body(m['payload'])
        if not body: body = m.get('snippet', '')
                    
        inputs = {"email_body": body}
        result = mail_agent.invoke(inputs)
        
        if email_id not in AI_CACHE: AI_CACHE[email_id] = {}
        AI_CACHE[email_id]["summary"] = result["summary"]
        
        return {"summary": result["summary"]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/emails/{email_id}/draft")
def generate_draft(email_id: str):
    try:
        service = get_gmail_service()
        m = service.users().messages().get(userId='me', id=email_id, format='full').execute()
        headers = {h['name']: h['value'] for h in m['payload']['headers']}
        subject = headers.get('Subject', 'No Subject')
        
        body = extract_body(m['payload'])
        if not body: body = m.get('snippet', '')
                    
        inputs = {"subject": subject, "incoming_email": body, "retrieved_style": ""}
        result = draft_agent.invoke(inputs)
        
        draft_data = {"subject": f"Re: {subject}", "body": result["draft_body"], "tone": "matched"}
        
        if email_id not in AI_CACHE: AI_CACHE[email_id] = {}
        AI_CACHE[email_id]["draft"] = draft_data
        
        return draft_data
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# --- Send Email Endpoint ---
@app.post("/emails/{email_id}/send")
def send_email(email_id: str, draft: dict):
    try:
        service = get_gmail_service()
        original = service.users().messages().get(userId='me', id=email_id, format='metadata').execute()
        headers = {h['name']: h['value'] for h in original['payload']['headers']}
        to = headers.get('From', '')
        subject = f"Re: {headers.get('Subject', '')}"
        
        message = MIMEText(draft['body'])
        message['to'] = to
        message['subject'] = subject
        
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
        service.users().messages().send(userId='me', body={'raw': raw}).execute()
        
        return {"ok": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/modules")
def list_modules():
    return [{"name": "triage", "enabled": True}]

@app.get("/analytics/overview")
def analytics_overview():
    return {"volume_by_day": [{"date": "2026-11-19", "count": 12}], "response_time_hours": {"p50": 2.5, "p90": 6.0}, "top_senders": [], "category_breakdown": []}
@app.post("/emails/{email_id}/tasks")
def extract_email_tasks(email_id: str):
    try:
        service = get_gmail_service()
        m = service.users().messages().get(userId='me', id=email_id, format='full').execute()
        
        body = extract_body(m['payload'])
        if not body: body = m.get('snippet', '')
                    
        inputs = {"email_body": body}
        result = task_agent.invoke(inputs)
        
        # Cache the tasks (optional, but good for keeping state)
        if email_id not in AI_CACHE: AI_CACHE[email_id] = {}
        AI_CACHE[email_id]["tasks"] = result["extracted_tasks"]
        
        return {"tasks": result["extracted_tasks"]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)