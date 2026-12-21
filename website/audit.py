import hashlib
import json
from datetime import datetime

import threading, time
from datetime import datetime, timezone

from flask import request, current_app
from flask_login import current_user

from . import db
from .models import AuditLog, AuditChainHead
from sqlalchemy import bindparam, func, select, update

def _request_ip():
    forwarded_for = request.headers.get('X-Forwarded-For', '').strip()
    if forwarded_for:
        return forwarded_for.split(',')[0].strip()
    return request.remote_addr


def _normalize_details(details):
    if details is None:
        return {}
    if isinstance(details, (dict, list)):
        return details
    return {'value': str(details)}


def _details_to_text(details):
    return json.dumps(_normalize_details(details), sort_keys=True, default=str)


def _event_payload(
    *,
    event_time,
    actor_user_id,
    actor_username,
    action,
    entity_type,
    entity_id,
    reason,
    ip_address,
    endpoint,
    http_method,
    details_text,
    previous_hash,
):
    return {
        'event_time': event_time.strftime('%Y-%m-%dT%H:%M:%S.%fZ'),
        'actor_user_id': actor_user_id,
        'actor_username': actor_username,
        'action': action,
        'entity_type': entity_type,
        'entity_id': entity_id,
        'reason': reason,
        'ip_address': ip_address,
        'endpoint': endpoint,
        'http_method': http_method,
        'details': details_text,
        'previous_hash': previous_hash,
    }


def _compute_hash(payload):
    canonical = json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def log_audit_event_(action, entity_type=None, entity_id=None, reason=None, details=None, actor_user=None, commit=False):
    if not action:
        raise ValueError('Audit action is required')

    event_time = datetime.utcnow()
    actor = actor_user
    if actor is None and getattr(current_user, 'is_authenticated', False):
        actor = current_user

    actor_user_id = getattr(actor, 'id', None)
    actor_username = getattr(actor, 'username', None)
    details_text = _details_to_text(details)

    previous_entry = AuditLog.query.order_by(AuditLog.id.desc()).first()
    previous_hash = previous_entry.current_hash if previous_entry else None

    payload = _event_payload(
        event_time=event_time,
        actor_user_id=actor_user_id,
        actor_username=actor_username,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        reason=reason,
        ip_address=_request_ip(),
        endpoint=request.path,
        http_method=request.method,
        details_text=details_text,
        previous_hash=previous_hash,
    )

    entry = AuditLog(
        event_time=event_time,
        actor_user_id=actor_user_id,
        actor_username=actor_username,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        reason=reason,
        ip_address=payload['ip_address'],
        endpoint=payload['endpoint'],
        http_method=payload['http_method'],
        details=details_text,
        previous_hash=previous_hash,
        current_hash=_compute_hash(payload),
    )
    db.session.add(entry)
    if commit:
        db.session.commit()
    return entry


def verify_audit_chain_(logs=None):
    if logs is None:
        logs = AuditLog.query.order_by(AuditLog.id.asc()).all()
    else:
        logs = sorted(list(logs), key=lambda item: item.id)

    tampered_ids = set()
    expected_previous_hash = None

    for log in logs:
        payload = _event_payload(
            event_time=log.event_time,
            actor_user_id=log.actor_user_id,
            actor_username=log.actor_username,
            action=log.action,
            entity_type=log.entity_type,
            entity_id=log.entity_id,
            reason=log.reason,
            ip_address=log.ip_address,
            endpoint=log.endpoint,
            http_method=log.http_method,
            details_text=log.details or '{}',
            previous_hash=expected_previous_hash,
        )
        expected_hash = _compute_hash(payload)
        if log.previous_hash != expected_previous_hash or log.current_hash != expected_hash:
            tampered_ids.add(log.id)
        expected_previous_hash = log.current_hash

    return tampered_ids




#Audit Logs v2 =====


AUDIT_FULL_RESCAN_SECONDS = 300
_audit_cache = {'last_id': 0, 'last_hash': None, 'tampered': set(), 'full_at': None}
_audit_cache_lock = threading.Lock()


def _audit_hash(log, previous_hash):
    event_time = log.event_time
    if event_time is not None and event_time.tzinfo is not None:
        event_time = event_time.astimezone(timezone.utc).replace(tzinfo=None)

    payload = [
        event_time.strftime('%Y-%m-%d %H:%M:%S') if event_time else None,
        log.actor_user_id,
        log.actor_username,
        log.action,
        log.entity_type,
        log.entity_id,
        log.reason,
        log.ip_address,
        log.endpoint,
        log.http_method,
        log.details or '{}',
        previous_hash,
    ]
    message = json.dumps(payload, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(message).hexdigest()
    
    

def _audit_text(value):
    return None if value is None else str(value)


def _lock_audit_head():
    db.session.execute(
        update(AuditChainHead).where(AuditChainHead.id == 1).values(version=AuditChainHead.version + 1)
    )
    head = db.session.execute(
        select(AuditChainHead).where(AuditChainHead.id == 1)
        .with_for_update().execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if head is None:
        raise RuntimeError('Run setup_audit_chain() first')
    return head


def log_audit_event(action, entity_type=None, entity_id=None, reason=None, details=None, actor_user=None, commit=False):
    if not action:
        raise ValueError('Audit action is required')

    actor = actor_user
    if actor is None and getattr(current_user, 'is_authenticated', False):
        actor = current_user

    entry = AuditLog(
        event_time=datetime.utcnow().replace(microsecond=0),
        actor_user_id=getattr(actor, 'id', None),
        actor_username=_audit_text(getattr(actor, 'username', None)),
        action=str(action),
        entity_type=_audit_text(entity_type),
        entity_id=_audit_text(entity_id),
        reason=_audit_text(reason),
        ip_address=_request_ip(),
        endpoint=request.path,
        http_method=request.method,
        details=_details_to_text(details) or '{}',
    )

    head = _lock_audit_head()
    entry.previous_hash = head.last_hash
    entry.current_hash = _audit_hash(entry, head.last_hash)
    head.last_hash = entry.current_hash
    db.session.add(entry)
    db.session.flush()

    if commit:
        db.session.commit()
    return entry


def _check_audit_rows(rows, previous_hash, tampered_ids):
    last_id = None
    for row in rows:
        if row.previous_hash != previous_hash or row.current_hash != _audit_hash(row, previous_hash):
            tampered_ids.add(row.id)
        previous_hash = row.current_hash
        last_id = row.id
    return last_id, previous_hash


def verify_audit_chain(logs=None, full=False):
    if logs is not None:
        tampered_ids = set()
        _check_audit_rows(sorted(logs, key=lambda item: item.id), None, tampered_ids)
        return tampered_ids

    with _audit_cache_lock:
        now = time.monotonic()
        full_at = _audit_cache['full_at']
        if full or full_at is None or now - full_at > AUDIT_FULL_RESCAN_SECONDS:
            _audit_cache.update(last_id=0, last_hash=None, tampered=set(), full_at=now)

        rows = db.session.execute(
            select(*AuditLog.__table__.columns)
            .where(AuditLog.id > _audit_cache['last_id'])
            .order_by(AuditLog.id.asc())
            .execution_options(yield_per=2000)
        )
        tampered_ids = set(_audit_cache['tampered'])
        last_id, last_hash = _check_audit_rows(rows, _audit_cache['last_hash'], tampered_ids)
        if last_id is not None:
            _audit_cache.update(last_id=last_id, last_hash=last_hash, tampered=tampered_ids)
        return set(tampered_ids)


def setup_audit_chain():
    AuditChainHead.__table__.create(db.engine, checkfirst=True)
    if db.session.get(AuditChainHead, 1) is None:
        last = AuditLog.query.order_by(AuditLog.id.desc()).first()
        db.session.add(AuditChainHead(id=1, version=0, last_hash=last.current_hash if last else None))
        db.session.commit()


def reseal_audit_chain():
    setup_audit_chain()
    head = _lock_audit_head()
    previous_hash = None
    for log in AuditLog.query.order_by(AuditLog.id.asc()).all():
        log.previous_hash = previous_hash
        log.current_hash = _audit_hash(log, previous_hash)
        previous_hash = log.current_hash
        db.session.flush()
    head.last_hash = previous_hash
    db.session.commit()
    _audit_cache['full_at'] = None
