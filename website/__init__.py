import os
import json
import traceback
import uuid
import secrets
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from re import A
from flask import Flask, redirect, render_template, request, session, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, current_user, logout_user
from flask_caching import Cache
from sqlalchemy import text, func, inspect, create_engine
from werkzeug.exceptions import HTTPException

from urllib.parse import quote_plus

db = SQLAlchemy()
cache = Cache()

DB_NAME = "database.db"

ALLOW_SQLITE_FAILOVER = True
DB_CONNECT_RETRIES = 2
DB_RETRY_DELAY = 1

log = logging.getLogger(__name__)

def _load_local_env():
    env_path = Path(__file__).resolve().parent.parent / '.env'
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue

        key, value = line.split('=', 1)
        key = key.strip()
        if not key:
            continue

        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)



def _ensure_daily_ending_inventory_item_starlink_column():
    from sqlalchemy import inspect

    inspector = inspect(db.engine)
    if 'daily_ending_inventory_item' not in inspector.get_table_names():
        return
    existing_columns = {col['name'] for col in inspector.get_columns('daily_ending_inventory_item')}
    with db.engine.begin() as conn:
        for col_name in ('starlink_sold_qty', 'pre_end_qty', 'adq_qty', 'final_order_qty'):
            if col_name not in existing_columns:
                conn.execute(text(f"ALTER TABLE daily_ending_inventory_item ADD COLUMN {col_name} INTEGER DEFAULT 0"))


def _ensure_taf_transfer_live_lock_columns():
    from sqlalchemy import inspect

    inspector = inspect(db.engine)
    if 'taf_transfer' not in inspector.get_table_names():
        return
    existing_columns = {col['name'] for col in inspector.get_columns('taf_transfer')}
    with db.engine.begin() as conn:
        if 'receiver_live_user_id' not in existing_columns:
            conn.execute(text("ALTER TABLE taf_transfer ADD COLUMN receiver_live_user_id INTEGER"))
        if 'receiver_live_at' not in existing_columns:
            conn.execute(text("ALTER TABLE taf_transfer ADD COLUMN receiver_live_at DATETIME"))


def _ensure_mysql_double_precision_columns():
    """Upgrade 32-bit MySQL FLOAT money/sales columns to 64-bit DOUBLE.

    MySQL's 32-bit FLOAT only preserves ~6 significant digits (so e.g.
    68133.93 rounds back to 68133.90 on read), whereas SQLite always uses
    64-bit REAL. Upgrading existing MySQL FLOAT columns to DOUBLE fixes
    centavo precision loss in production.
    """
    if db.engine.dialect.name != 'mysql':
        return
    target_tables = (
        'daily_report',
        'pos_sold',
        'store_target',
        'taf_transfer',
        'taf_transfer_item',
        'daily_ending_inventory_item',
    )
    try:
        with db.engine.begin() as conn:
            rows = conn.execute(
                text(
                    "SELECT TABLE_NAME, COLUMN_NAME, IS_NULLABLE, COLUMN_DEFAULT "
                    "FROM INFORMATION_SCHEMA.COLUMNS "
                    "WHERE TABLE_SCHEMA = DATABASE() "
                    "AND DATA_TYPE = 'float' "
                    "AND TABLE_NAME IN ('daily_report', 'pos_sold', 'store_target', 'taf_transfer', 'taf_transfer_item', 'daily_ending_inventory_item')"
                )
            ).fetchall()
            if not rows:
                return
            by_table = {}
            for table_name, col_name, is_nullable, col_default in rows:
                by_table.setdefault(table_name, []).append((col_name, is_nullable, col_default))
            for table_name in target_tables:
                cols = by_table.get(table_name)
                if not cols:
                    continue
                clauses = []
                for col_name, is_nullable, col_default in cols:
                    null_sql = 'NULL' if str(is_nullable).upper() == 'YES' else 'NOT NULL'
                    default_sql = ''
                    if col_default is not None:
                        try:
                            default_sql = f' DEFAULT {float(col_default)}'
                        except (TypeError, ValueError):
                            default_sql = ''
                    clauses.append(f"MODIFY COLUMN `{col_name}` DOUBLE {null_sql}{default_sql}")
                if clauses:
                    conn.execute(text(f"ALTER TABLE `{table_name}` " + ", ".join(clauses)))
                    log.info("Upgraded %d FLOAT column(s) to DOUBLE on MySQL table %s", len(clauses), table_name)
    except Exception as exc:
        log.warning("MySQL DOUBLE precision upgrade skipped/failed: %s", exc)


#This is a template sample

# def _ensure_oracle_order_review_columns():
    # columns = {column['name'] for column in inspect(db.engine).get_columns('oracle_order')}
    # with db.engine.begin() as conn:
        # if 'reviewed_by' not in columns:
            # conn.execute(text('ALTER TABLE oracle_order ADD COLUMN reviewed_by INTEGER'))
        # if 'reviewed_at' not in columns:
            # conn.execute(text('ALTER TABLE oracle_order ADD COLUMN reviewed_at DATETIME'))




# End if Ensure Querries ============




def get_mysql_uri():
    host = os.environ.get('CM_MYSQL_HOST')
    if not host:
        return None
    user = quote_plus(os.environ.get('CM_MYSQL_USER', 'server'))
    password = quote_plus(os.environ.get('CM_MYSQL_PASSWORD', ''))
    port = os.environ.get('CM_MYSQL_PORT', '3306')
    name = os.environ.get('CM_MYSQL_DB', 'cfi_icount')
    return f'mysql+pymysql://{user}:{password}@{host}:{port}/{name}?charset=utf8mb4'


def get_sqlite_uri():
    db_name = os.environ.get('CM_APP_DB_NAME', DB_NAME)
    return f'sqlite:///{db_name}'


def mysql_is_reachable(uri):
    for attempt in range(1, DB_CONNECT_RETRIES + 1):
        engine = create_engine(uri, connect_args={'connect_timeout': 5})
        try:
            with engine.connect() as conn:
                conn.execute(text('SELECT 1'))
            return True
        except Exception as exc:
            log.warning('MySQL check %d/%d failed: %s', attempt, DB_CONNECT_RETRIES, exc)
            time.sleep(DB_RETRY_DELAY)
        finally:
            engine.dispose()
    return False


def resolve_database():
    mysql_uri = get_mysql_uri()
    if mysql_uri is None:
        return get_sqlite_uri(), 'sqlite'
    if mysql_is_reachable(mysql_uri):
        return mysql_uri, 'mysql'
    if ALLOW_SQLITE_FAILOVER:
        log.error('MySQL unreachable, FALLING BACK TO SQLITE. Data written now will not reach MySQL.')
        return get_sqlite_uri(), 'sqlite'
    raise RuntimeError('MySQL is unreachable and SQLite failover is disabled.')


def create_app():
    _load_local_env()
    app = Flask(__name__)
    uri, backend = resolve_database()
    app.config['SQLALCHEMY_DATABASE_URI'] = uri
    app.config['DB_BACKEND'] = backend
    if backend == 'mysql':
        app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
            'pool_pre_ping': True,
            'pool_recycle': 280,
        }
        
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    configured_secret_key = os.environ.get('CM_SECRET_KEY')
    secret_key = configured_secret_key
    if not secret_key:
        secret_key = secrets.token_hex(32)
    app.config['SECRET_KEY'] = secret_key
    
    db.init_app(app)

    cache.init_app(app, config={
        'CACHE_TYPE': 'SimpleCache',
        'CACHE_DEFAULT_TIMEOUT': 300,
    })

    from .views import views
    from .auth import auth
    from .admin import admin
    from .api_handles import api_handles
    from .openrouter_chat import chat_bp

    app.register_blueprint(auth, url_prefix='/')
    app.register_blueprint(admin, url_prefix='/')
    app.register_blueprint(views, url_prefix='/')
    app.register_blueprint(api_handles, url_prefix='/apis')
    app.register_blueprint(chat_bp, url_prefix='/apis')
    

    @app.route('/sw.js')
    def service_worker():
        response = app.send_static_file('sw.js')
        response.headers['Content-Type'] = 'application/javascript; charset=utf-8'
        response.headers['Service-Worker-Allowed'] = '/'
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        return response

    from .models import (
        User,
        Store,
        Cluster,
        DailyReport,
        PosSold,
        PosSoldStaging,
        PosSoldDraft,
        RsoDelivery,
        TafTransfer,
        TafTransferItem,
        ProductMaster,
        ProductAlias,
        MenuInventoryItem,
        StoreTarget,
        AuditLog,
        GlobalInvenSyncConfig,
        SystemSecret,
        MaintenanceMode,
        DailyEndingInventory,
        DailyEndingInventoryItem,
        DeliveryReconciliation,
        OracleOrder,
    )

    with app.app_context():
        db.create_all()
        _ensure_taf_transfer_live_lock_columns()
        _ensure_daily_ending_inventory_item_starlink_column()
        _ensure_mysql_double_precision_columns()
        
        
        if not configured_secret_key:
            stored_secret = SystemSecret.query.order_by(SystemSecret.id.asc()).first()
            if not stored_secret:
                stored_secret = SystemSecret(secret_value=secrets.token_hex(32))
                db.session.add(stored_secret)
                db.session.commit()
            app.config['SECRET_KEY'] = stored_secret.secret_value


        print("Created database!")

    login_manager = LoginManager()
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Please login to access this page.'
    login_manager.login_message_category = 'info'
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(id):
        return User.query.get(int(id))

    @app.route('/maintenance')
    def maintenance():
        mode = MaintenanceMode.query.first()
        if not mode or not mode.is_enabled:
            return redirect(url_for('views.home') if current_user.is_authenticated else url_for('auth.login'))
        if current_user.is_authenticated and getattr(current_user, 'role', None) in ('Admin', 'Superadmin', 'General Manager', 'Auditor', 'Area Manager', 'Operations Manager'):
            if getattr(current_user, 'role', None) == 'Area Manager':
                return redirect(url_for('admin.area_manager_dashboard'))
            if getattr(current_user, 'role', None) in ('Operations Manager', 'Auditor'):
                return redirect(url_for('views.v2_main'))
            return redirect(url_for('admin.dashboard'))
        return render_template('maintenance.html', maintenance_mode=mode)


    @app.before_request
    def enforce_maintenance_mode():
        if request.endpoint in ('static', 'auth.login', 'auth.logout', 'maintenance', 'service_worker'):
            return None
        if not current_user.is_authenticated:
            return None
        if getattr(current_user, 'role', None) in ('Admin', 'Superadmin', 'General Manager', 'Auditor', 'Area Manager', 'Operations Manager'):
            return None
        mode = MaintenanceMode.query.first()
        if mode and mode.is_enabled:
            return redirect(url_for('maintenance'))
        return None

    @app.before_request
    def track_authenticated_user_presence():
        if request.endpoint in ('static', 'auth.login', 'auth.logout', 'service_worker'):
            return None
        if not current_user.is_authenticated:
            return None

        now = datetime.now(timezone.utc)
        last_touch = float(session.get('_presence_touch_epoch', 0) or 0)
        if now.timestamp() - last_touch < 60:
            return None

        current_user.last_activity_at = now
        session['_presence_touch_epoch'] = now.timestamp()
        db.session.commit()
        return None

    @app.context_processor
    def inject_maintenance_mode():
        mode = MaintenanceMode.query.first()
        return {'system_maintenance_mode': mode}

    @app.context_processor
    def inject_inventory_staff_store_context():
        if not current_user.is_authenticated or getattr(current_user, 'role', None) != 'Inventory Staff':
            return {}
        assigned_stores = list(getattr(current_user, 'assigned_stores', None) or [])
        legacy_store = getattr(current_user, 'assigned_store', None)
        if legacy_store and all(store.id != legacy_store.id for store in assigned_stores):
            assigned_stores.append(legacy_store)
        assigned_stores.sort(key=lambda store: (store.name or '').lower())
        assigned_ids = {store.id for store in assigned_stores}
        requested_id = request.args.get('store_id', type=int)
        if requested_id in assigned_ids:
            session['inventory_staff_store_id'] = requested_id
        selected_id = int(session.get('inventory_staff_store_id', 0) or 0)
        if selected_id not in assigned_ids:
            selected_id = assigned_stores[0].id if assigned_stores else None
            if selected_id:
                session['inventory_staff_store_id'] = selected_id
        return {
            'inventory_staff_stores': assigned_stores,
            'inventory_staff_selected_store_id': selected_id,
        }
    
    @app.context_processor
    def get_theme():
        def get_theme():
            if 'theme' in session:
                return session.get('theme')
            return ""
        return dict(get_theme=get_theme)
    
    
    @app.context_processor
    def inject_trans_in_pending_count():
        pending_trans_in_count = 0
        try:
            if current_user.is_authenticated and getattr(current_user, 'role', None) == 'Store Manager':
                from .models import Store, TafTransfer

                store = Store.query.filter_by(manager_id=current_user.id).first()
                if store:
                    normalized_store_name = str(store.name or '').strip().lower()
                    pending_trans_in_count = int(
                        db.session.query(func.count(TafTransfer.id))
                        .filter(func.lower(func.trim(TafTransfer.transfer_to)) == normalized_store_name)
                        .filter(TafTransfer.store_id != store.id)
                        .filter(
                            func.coalesce(
                                func.nullif(func.trim(TafTransfer.status), ''),
                                'Pending'
                            ) == 'Pending'
                        )
                        .scalar()
                        or 0
                    )
        except Exception:
            pending_trans_in_count = 0

        return {
            'pending_trans_in_count': pending_trans_in_count,
        }

    @app.context_processor
    def inject_cluster_sidebar_stores():
        try:
            path = request.path or ''
            if path.startswith('/static/') or path.startswith('/apis/') or path.startswith('/api/'):
                return {}
            if current_user.is_authenticated and (getattr(current_user, 'role', '') or '').strip() == 'Cluster Manager':
                from .models import Cluster, Store
                from .views import _apply_store_scope_filter, _build_cluster_sidebar_stores
                cluster = Cluster.query.filter_by(manager_id=current_user.id).first()
                if cluster:
                    stores = Store.query.filter_by(cluster_id=cluster.id).order_by(Store.name.asc()).all()
                    stores = _apply_store_scope_filter(stores, request)
                    return {'cluster_sidebar_stores': _build_cluster_sidebar_stores(stores)}
        except Exception:
            pass
        return {}

    def _safe_error_form_snapshot():
        sensitive_markers = ('password', 'secret', 'token', 'csrf')
        snapshot = {}
        try:
            for key in request.form.keys():
                normalized_key = str(key or '').lower()
                values = request.form.getlist(key)
                if any(marker in normalized_key for marker in sensitive_markers):
                    snapshot[key] = '[redacted]'
                elif len(values) > 1:
                    snapshot[key] = [str(value)[:300] for value in values[:20]]
                else:
                    snapshot[key] = str(values[0] if values else '')[:300]
        except Exception:
            return {'_error': 'Unable to read form payload.'}
        return snapshot

    def _log_application_error(error, status_code=None):
        error_id = uuid.uuid4().hex[:12]
        status = int(status_code or getattr(error, 'code', 500) or 500)
        error_type = type(error).__name__
        message = str(getattr(error, 'description', None) or error)
        details = {
            'error_id': error_id,
            'status_code': status,
            'exception_type': error_type,
            'message': message[:1000],
            'path': request.path,
            'full_path': request.full_path,
            'endpoint': request.endpoint,
            'blueprint': request.blueprint,
            'method': request.method,
            'query_args': request.args.to_dict(flat=False),
            'form': _safe_error_form_snapshot() if request.method in ('POST', 'PUT', 'PATCH', 'DELETE') else {},
            'user_agent': str(request.user_agent)[:500],
            'referrer': str(request.referrer or '')[:500],
            'is_json': request.is_json,
            'pythonanywhere_hint': 'Check PythonAnywhere error logs for the same timestamp and error_id.',
        }
        if status >= 500 and not isinstance(error, HTTPException):
            details['traceback'] = ''.join(
                traceback.format_exception(type(error), error, getattr(error, '__traceback__', None))
            )[-8000:]

        try:
            db.session.rollback()
            from .audit import log_audit_event

            log_audit_event(
                action='system.error',
                entity_type='ApplicationError',
                entity_id=error_id,
                reason=f'{status} {error_type} on {request.method} {request.path}',
                details=details,
                commit=True,
            )
        except Exception:
            db.session.rollback()
            app.logger.exception('Unable to write application error to audit log. error_id=%s', error_id)

        app.logger.error(
            'Application error captured. error_id=%s status=%s path=%s type=%s',
            error_id,
            status,
            request.path,
            error_type,
            exc_info=status >= 500 and not isinstance(error, HTTPException),
        )
        return error_id

    @app.errorhandler(HTTPException)
    def handle_http_exception(error):
        status = int(getattr(error, 'code', 500) or 500)
        if status >= 400:
            _log_application_error(error, status)
        return error

    @app.errorhandler(Exception)
    def handle_unexpected_exception(error):
        error_id = _log_application_error(error, 500)
        return (
            f'Internal Server Error. Error ID: {error_id}',
            500,
            {'Content-Type': 'text/plain; charset=utf-8'},
        )
    
    return app
