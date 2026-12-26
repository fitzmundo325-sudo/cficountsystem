import os, json, re, math
from operator import or_, and_
from typing import Union
from difflib import SequenceMatcher


from flask import Blueprint, render_template, request, flash, jsonify, Flask, url_for, session, current_app, send_from_directory, Response
from flask_login import login_required, current_user
from sqlalchemy import asc, desc, distinct, table, func, or_, case, cast, Integer, String, extract, bindparam, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from datetime import date as _date, datetime as _dt, timedelta as _timedelta
from types import SimpleNamespace

from sqlalchemy.orm import aliased, selectinload, joinedload
from werkzeug.security import generate_password_hash, check_password_hash
from collections import OrderedDict

import random, string, requests, threading
from math import ceil
import pytz
from werkzeug.utils import secure_filename
from decimal import Decimal

from difflib import get_close_matches
from pathlib import Path

LEET = str.maketrans('@$03457', 'asoeast')


manila_tz = pytz.timezone("Asia/Manila")
from dotenv import load_dotenv

from . import db, cache
from datetime import datetime, date, timedelta, timezone
from .models import User, ProductMaster, ProductAlias, ProductPriceChangeLog, Cluster, Store, StoreTarget, SupplyItem, SupplyRequest, SupplyRequestItem, PosSold, DailyReport, RsoDelivery, DailyEndingInventory, PosSoldStaging, DailyEndingInventoryItem, GlobalInvenSyncConfig, TafTransfer, TafTransferItem, AuditLog, StoreProductBuffer, RsoDeliveryDraft, OracleOrder

from .views import (
    _resolve_pos_sold_master_id_batch,
    _resolve_bitbit_6s_pos_sold_rule,
    _resolve_store_for_store_scope_user,
    _get_pos_sold_draft,
    
    
    _is_operational_day_finalized,
    _coalesce_numeric_fields_for_reports,
    _apply_ending_inventory_from_invensync,
    _aggregate_targets_by_day,
    _build_acc_targets_by_day,
    _build_acc_sales_by_day,
    _build_mtd_metrics_by_day,
    _attach_report_calc_fields,
    _build_cluster_manager_summary,
    _group_reports_by_date,
    _apply_pos_qty_from_pos_categories,
    _build_missing_report_dates,
    _is_grand_total_product_name,
    _build_drive_image_preview_url,
    
    
    _apply_pos_qty_from_pos_categories,
    _apply_ending_inventory_from_invensync,
    _apply_store_scope_filter,

    
    _get_rso_draft,
    _get_rso_draft_meta,
    _rso_source_filter,
    _split_rso_meta_and_items,
    _enrich_rso_items_with_product_code,
    
    
    _sanitize_rso_items,
    _extract_rso_items_from_excel,
    _set_rso_draft,
    _set_rso_draft_meta,
    _pop_rso_draft,
    _pop_rso_draft_meta,
    _sync_rso_delivery_to_inventory,
    _match_rso_to_inventory,
    _recalculate_inventory_item,

    
    _extract_pos_sold_items_from_excel,
    _set_pos_sold_draft,
    
    _get_pos_sold_staging,
    _get_staged_pos_sold_items,
    _build_motif_charge_payload_from_pos_items,

    _pop_pos_sold_draft,
    _validate_saved_motif_rows,
    _is_allowed_image_filename,
    _upload_z_reading_to_google_drive,
    _upload_z_reading_bytes_to_google_drive,
    _build_complete_pos_quantities,
    _ensure_invensync_inventory_for_pos_save,
    _reconcile_pos_sold_quantities_to_inventory,
    _ensure_daily_report_exists,
    _commit_pos_sold_from_staging_items,
    
        
    _get_area_manager_cluster_ids,
    _apply_taf_wastage_amounts,
    
    _get_team_name,
    _build_cluster_sidebar_stores,
    
    
    _get_area_manager_cluster_ids,
    _apply_store_scope_filter,
    _get_team_name,
    _build_wow_data,
    _build_wow_cluster_comparison,
    _build_wow_area_comparison,
    
    
    _sync_taf_wastage_inventory_for_store_date,
    _sync_taf_csi_inventory_for_store_date,
    _update_inventory_wastage_on_receive,
    _update_inventory_trans_quantities

    
    
)

from .admin import (
    _reverse_inventory_trans_quantities,
    _apply_inventory_trans_quantities
)

def clear_product_alias_cache():
    cache.delete_memoized(_get_product_alias_lookup)


from calendar import monthrange

from collections import defaultdict
from .audit import log_audit_event, verify_audit_chain


plt = ""  # empty this var when on live website
post_per_page = 100

api_handles = Blueprint('api_handles', __name__)

app = Flask(__name__)

CONFIG_DATA = {}  # Stores Global Config Data
load_dotenv()

#api Handles added by ItsAtomtech on 07-29-2026 v1.0


@api_handles.route('/dummy', methods=['GET', 'POST'])
def dum():
    return {"type": "success", "message": "Message test" } 
    page = 'home'

    
def manila_time():
    return datetime.now(pytz.timezone("Asia/Manila"))


def _can_manage_users():
    return hasattr(current_user, 'role') and current_user.role in ('Superadmin', 'Admin', 'General Manager')


# Utilities ==========================================================

def _is_grand_total_product_name(product_name):
    normalized = re.sub(r'[^a-z0-9]+', '', str(product_name or '').strip().lower())
    return normalized.startswith('grandtotal')



def _normalize_product_text(value):
    return re.sub(r'[^a-z0-9]+', '', str(value or '').strip().lower())


def _parse_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default




def _parse_int(value, default=0):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default



def _get_saved_motif_rows(raw_value):
    if isinstance(raw_value, str):
        try:
            raw_value = json.loads(raw_value or '[]')
        except (TypeError, ValueError):
            return []
    if isinstance(raw_value, dict):
        raw_value = raw_value.get('rows') or []
    return raw_value if isinstance(raw_value, list) else []


def _build_complete_pos_quantities(items, motif_rows=None, include_bitbit_details=False):
    result = _build_pos_sold_quantities_by_master_id(items, include_bitbit_details=include_bitbit_details)
    if include_bitbit_details:
        quantities, bitbit_details = result
    else:
        quantities, bitbit_details = result, None
    for row in motif_rows or []:
        if not isinstance(row, dict):
            continue
        try:
            product_id = int(row.get('product_id') or 0)
            quantity = int(row.get('quantity') or 0)
        except (TypeError, ValueError):
            continue
        if product_id > 0 and quantity > 0:
            quantities[product_id] = int(quantities.get(product_id, 0) or 0) + quantity
    return (quantities, bitbit_details) if include_bitbit_details else quantities



DEFAULT_POS_SOLD_ALIASES = {
    # Bag & Packaging Aliases
    'bag kraft large': 144,
    'bag kraft medium': 144,
    'bag kraft small': 144,
    'bag kraft': 144,
    'kraft bag large': 144,
    'kraft bag medium': 144,
    'kraft bag small': 144,
    'kraft bag': 144,
    'cake tote bag': 143,
    'cake bag 9rd/8rd': 149,
    'cake bag': 149,
    'non woven bag': 144,
    'non woven bag 023': 144,
    # Candle Aliases
    'candle sml- blue': 131,
    'candle sml blue': 131,
    'candle sml- pink': 131,
    'candle sml pink': 131,
    'candle sml- red': 131,
    'candle sml red': 131,
    'candle sml- white': 131,
    'candle sml white': 131,
    'candle sml- yellow': 131,
    'candle sml yellow': 131,
    'candle sml': 131,
    'candle big - blue': 131,
    'stick candles - blue': 131,
    'stick candles - pink': 131,
}



def _build_name_variants(normalized_name):
    variants = {normalized_name}
    if normalized_name.endswith('ies') and len(normalized_name) > 5:
        variants.add(normalized_name[:-3] + 'y')
    if normalized_name.endswith('es') and len(normalized_name) > 4:
        variants.add(normalized_name[:-2])
    if normalized_name.endswith('s') and len(normalized_name) > 3:
        variants.add(normalized_name[:-1])
    return {item for item in variants if item}



@cache.memoize(timeout=300)
def _build_pos_sold_master_lookups():
    alias_lookup = {}
    master_lookup = {}

    for alias_text, product_master_id in DEFAULT_POS_SOLD_ALIASES.items():
        norm = _normalize_product_text(alias_text)
        if norm:
            alias_lookup[norm] = int(product_master_id)

    for normalized_alias, product_master_id in (
        db.session.query(ProductAlias.normalized_alias, ProductAlias.product_master_id)
        .all()
    ):
        alias_text = str(normalized_alias or '').strip()
        if alias_text:
            alias_lookup[alias_text] = int(product_master_id)

    for product_id, description in (
        db.session.query(ProductMaster.id, ProductMaster.description).all()
    ):
        normalized_description = _normalize_product_text(description)
        if normalized_description:
            master_lookup[normalized_description] = int(product_id)

    return alias_lookup, master_lookup



def _resolve_pos_sold_master_id(product_name, alias_lookup, master_lookup, similarity_threshold=0.85):
    normalized_name = _normalize_product_text(product_name)
    if not normalized_name:
        return None
    if normalized_name in alias_lookup:
        return alias_lookup[normalized_name]
    if normalized_name in master_lookup:
        return master_lookup[normalized_name]

    best_score = 0.0
    best_master_id = None
    for normalized_master, product_master_id in master_lookup.items():
        if not normalized_master:
            continue
        score = SequenceMatcher(None, normalized_name, normalized_master).ratio()
        if score > best_score:
            best_score = score
            best_master_id = product_master_id

    return best_master_id if best_score >= similarity_threshold else None




def _build_pos_sold_quantities_by_master_id(items, include_bitbit_details=False):
    if not items:
        return ({}, {}) if include_bitbit_details else {}

    alias_lookup, master_lookup = _build_pos_sold_master_lookups()
    master_quantities = {}
    bitbit_details = {}

    for raw_item in items:
        if isinstance(raw_item, dict):
            quantity = int(raw_item.get('quantity', 0) or 0)
            product_name = raw_item.get('product_name', '')
        else:
            quantity = int(getattr(raw_item, 'quantity', 0) or 0)
            product_name = str(getattr(raw_item, 'product_name', '') or '')
        if quantity <= 0:
            continue
        bitbit_rule = _resolve_bitbit_6s_pos_sold_rule(product_name, alias_lookup, master_lookup)
        if bitbit_rule:
            source_master_id = _resolve_pos_sold_master_id(product_name, alias_lookup, master_lookup)
            if source_master_id:
                master_quantities[source_master_id] = int(master_quantities.get(source_master_id, 0) or 0) + quantity

            master_id = bitbit_rule['target_master_id']
            converted_quantity = quantity * int(bitbit_rule.get('multiplier') or 6)
            master_quantities[master_id] = int(master_quantities.get(master_id, 0) or 0) + converted_quantity
            bitbit_details.setdefault(master_id, []).append({
                'source_name': bitbit_rule['source_name'],
                'packs': quantity,
                'slices': converted_quantity,
                'target_name': bitbit_rule['target_name'],
                'discount_amount': BITBIT_6S_DISCOUNT_AMOUNT,
                'is_source_row': False,
            })
            continue

        master_id = _resolve_pos_sold_master_id(product_name, alias_lookup, master_lookup)
        if not master_id:
            continue
        master_quantities[master_id] = int(master_quantities.get(master_id, 0) or 0) + quantity

    return (master_quantities, bitbit_details) if include_bitbit_details else master_quantities



BITBIT_6S_POS_SOLD_RULES = [
    {
        'source': 'Assorted Butter Cake Slices Bitbit 6s',
        'keywords': ['butter', 'cake', 'slice', 'bitbit', '6'],
        'target': 'Butter Cake Slice',
    },
    {
        'source': 'Fluffy Mamon Bitbit 6s',
        'keywords': ['fluffy', 'mamon', 'bitbit', '6'],
        'target': 'Fluffy Mamon',
    },
    {
        'source': 'Cheesy Ensaymada Bitbit 6s',
        'keywords': ['cheesy', 'ensaymada', 'bitbit', '6'],
        'target': 'Cheesy Ensaymada',
    },
    {
        'source': 'Assorted Chiffon Cake Slices Bitbit 6s',
        'keywords': ['chiffon', 'cake', 'slice', 'bitbit', '6'],
        'target': 'Chiffon Cake Slice',
    },
]


BITBIT_6S_DISCOUNT_AMOUNT = 10


def _resolve_bitbit_6s_pos_sold_rule(product_name, alias_lookup, master_lookup):
    normalized_name = _normalize_product_text(product_name)
    if not normalized_name:
        return None

    for rule in BITBIT_6S_POS_SOLD_RULES:
        normalized_source = _normalize_product_text(rule.get('source'))
        keyword_match = all(
            _normalize_product_text(keyword) in normalized_name
            for keyword in rule.get('keywords', [])
            if _normalize_product_text(keyword)
        )
        if not (
            (normalized_source and normalized_source in normalized_name)
            or keyword_match
        ):
            continue

        target_name = rule.get('target') or ''
        target_master_id = _resolve_pos_sold_master_id(target_name, alias_lookup, master_lookup, similarity_threshold=0.75)
        if not target_master_id:
            continue

        return {
            'target_master_id': target_master_id,
            'target_name': target_name,
            'source_name': str(product_name or rule.get('source') or '').strip(),
            'multiplier': 6,
        }

    return None


def _build_motif_sold_details(motif_rows):
    details = {}
    for row in motif_rows or []:
        if not isinstance(row, dict):
            continue
        try:
            product_id = int(row.get('product_id') or 0)
            quantity = int(row.get('quantity') or 0)
        except (TypeError, ValueError):
            continue
        if product_id <= 0 or quantity <= 0:
            continue
        details.setdefault(product_id, []).append({
            'motif_index': int(row.get('motif_index') or 1),
            'product': str(row.get('product') or '').strip(),
            'quantity': quantity,
            'unit_price': float(row.get('unit_price') or 0.0),
            'discount': float(row.get('discount') or 0.0),
            'price': float(row.get('price') or 0.0),
        })
    return details



def _build_motif_charge_payload_from_pos_items(items):
    motif_items = []
    normalized_motif_name = _normalize_product_text('ADDITIONAL CHARGE FOR MOTIF')
    for item in items or []:
        if isinstance(item, dict):
            product_name = str(item.get('product_name') or '').strip()
            quantity = item.get('quantity', 0)
            gross_sales = item.get('gross_sales', 0.0)
            discount = item.get('discount', 0.0)
            net_sales = item.get('net_sales', 0.0)
        else:
            product_name = str(getattr(item, 'product_name', '') or '').strip()
            quantity = getattr(item, 'quantity', 0)
            gross_sales = getattr(item, 'gross_sales', 0.0)
            discount = getattr(item, 'discount', 0.0)
            net_sales = getattr(item, 'net_sales', 0.0)
        normalized_product_name = _normalize_product_text(product_name)
        if not normalized_product_name or normalized_motif_name not in normalized_product_name:
            continue
        motif_items.append({
            'product_name': product_name,
            'quantity': int(quantity or 0),
            'gross_sales': float(gross_sales or 0.0),
            'discount': float(discount or 0.0),
            'net_sales': float(net_sales or 0.0),
        })

    if not motif_items:
        return None

    return {
        'detected': True,
        'items': motif_items,
        'quantity': sum(int(item.get('quantity', 0) or 0) for item in motif_items),
        'gross_sales': sum(float(item.get('gross_sales', 0.0) or 0.0) for item in motif_items),
        'discount': sum(float(item.get('discount', 0.0) or 0.0) for item in motif_items),
        'net_sales': sum(float(item.get('net_sales', 0.0) or 0.0) for item in motif_items),
    }



@cache.memoize(timeout=300)
def _get_product_alias_lookup():
    rows = (
        db.session.query(ProductAlias.normalized_alias, ProductMaster.description)
        .join(ProductMaster, ProductMaster.id == ProductAlias.product_master_id)
        .all()
    )
    return {
        str(normalized_alias or '').strip(): (description or '').strip()
        for normalized_alias, description in rows
        if str(normalized_alias or '').strip() and (description or '').strip()
    }






# Lightweight cached access to product master rows for fast category resolution
_cached_master_rows = None
def _cached_product_masters():
    global _cached_master_rows
    if _cached_master_rows is None:
        product_masters = (
            ProductMaster.query
            .with_entities(ProductMaster.description, ProductMaster.category)
            .all()
        )
        _cached_master_rows = [
            (
                _normalize_product_text(description),
                (description or '').strip(),
                (category or '').strip() or 'Uncategorized',
            )
            for description, category in product_masters
        ]
    return _cached_master_rows


# other api handles for INVsync


@api_handles.route('/invensync/trace-data')
@login_required
def invensync_transfer_trace():
    """Return the TafTransfer records behind a Trans-In / Trans-Out cell.
    Admin roles only."""
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager', 'Auditor', 'Area Manager', 'Operations Manager'):
        return jsonify({'ok': False, 'message': 'Access denied.'}), 403

    store_id = request.args.get('store_id', type=int)
    date_str = request.args.get('date', '').strip()
    product_master_id = request.args.get('product_master_id', type=int)
    direction = request.args.get('direction', '').strip().lower()

    if not store_id or not date_str or not product_master_id:
        return jsonify({'ok': False, 'message': 'Missing required parameters.'}), 400
    if direction not in ('in', 'out', 'delivery', 'sold'):
        return jsonify({'ok': False, 'message': 'Invalid direction.'}), 400

    store = Store.query.get(store_id)
    if not store:
        return jsonify({'ok': False, 'message': 'Store not found.'}), 404

    try:
        transaction_date = datetime.strptime(date_str, '%Y-%m-%d').date()
    except ValueError:
        return jsonify({'ok': False, 'message': 'Invalid date.'}), 400

    if not ProductMaster.query.get(product_master_id):
        return jsonify({'ok': False, 'message': 'Product not found.'}), 404

    if direction in ('in', 'out'):
        records, traced_total = _build_taf_transfer_trace(
            store, transaction_date, product_master_id, direction
        )
    elif direction == 'delivery':
        records, traced_total = _build_delivery_trace(
            store, transaction_date, product_master_id
        )
    elif direction == 'sold':
        records, traced_total = _build_sold_trace(
            store, transaction_date, product_master_id
        )
    else:
        records, traced_total = [], 0

    return jsonify({
        'ok': True,
        'direction': direction,
        'store_id': store_id,
        'date': date_str,
        'product_master_id': product_master_id,
        'traced_total': traced_total,
        'records': records,
        'record_count': len(records),
    })


def _build_sold_trace(store, transaction_date, product_master_id):
    from website.models import PosSold, DailyReport, User
    
    query = (
        db.session.query(PosSold, DailyReport)
        .join(DailyReport, DailyReport.id == PosSold.daily_report_id)
        .filter(DailyReport.store_id == store.id)
        .filter(DailyReport.report_date == transaction_date)
    )
    pos_rows = query.all()
    if not pos_rows:
        return [], 0

    alias_lookup, master_lookup = _build_pos_sold_master_lookups()

    records = []
    for item, report in pos_rows:
        resolved_master_id = _resolve_pos_sold_master_id(
            item.product_name, alias_lookup, master_lookup
        )
        if resolved_master_id != int(product_master_id):
            continue

        quantity = int(item.quantity or 0)
        if quantity <= 0:
            continue

        uploader_name = ''
        if report.submitted_by:
            uploader = User.query.get(report.submitted_by)
            if uploader:
                uploader_name = uploader.full_name

        records.append({
            'control_no': 'POS Upload',
            'transaction_date': report.report_date.strftime('%Y-%m-%d') if getattr(report, 'report_date', None) else '',
            'transaction_type': 'POS Sold',
            'transfer_from': store.name,
            'transfer_to': 'Customer',
            'status': 'Sold',
            'prepared_by_name': uploader_name,
            'received_by_name': 'Customer',
            'quantity': quantity,
            'received_quantity': quantity,
            'short_over_qty': 0,
            'remarks': item.product_name,
        })

    # traced_total uses the same quantity logic as the InvenSync Sold column
    # (Bitbit 6s conversion + motif additions), so the trace matches the cell.
    try:
        motif_rows = json.loads(pos_rows[0][1].pos_motif_breakdown_json or '[]')
    except (TypeError, ValueError):
        motif_rows = []
    sold_map = _build_complete_pos_quantities(
        [item for item, _report in pos_rows],
        motif_rows,
    )
    traced_total = int(sold_map.get(int(product_master_id), 0) or 0)

    return records, traced_total


def _build_delivery_trace(store, transaction_date, product_master_id):
    from website.models import RsoDelivery, User
    
    query = (
        db.session.query(RsoDelivery)
        .filter(RsoDelivery.store_id == store.id)
        .filter(RsoDelivery.report_date == transaction_date)
        .filter(RsoDelivery.delivery_reviewed_date.isnot(None))
    )
    delivery_rows = query.all()
    if not delivery_rows:
        return [], 0

    alias_lookup, master_lookup = _build_pos_sold_master_lookups()

    records = []
    traced_total = 0
    for delivery in delivery_rows:
        if str(delivery.upload_source or 'delivery').strip().lower() == 'bulk':
            continue
        resolved_master_id = _resolve_pos_sold_master_id(
            delivery.product_name, alias_lookup, master_lookup
        )
        if resolved_master_id != int(product_master_id):
            continue

        quantity = int(delivery.quantity or 0)
        received_qty = int(delivery.received_quantity) if delivery.received_quantity is not None else quantity

        traced_total += received_qty

        uploader_name = ''
        if delivery.uploaded_by:
            uploader = User.query.get(delivery.uploaded_by)
            if uploader:
                uploader_name = uploader.full_name

        records.append({
            'control_no': getattr(delivery, 'rso_no', None) or 'N/A',
            'transaction_date': delivery.report_date.strftime('%Y-%m-%d') if getattr(delivery, 'report_date', None) else '',
            'transaction_type': 'Bulk Order' if str(getattr(delivery, 'upload_source', '')).strip().lower() == 'bulk' else 'Delivery',
            'transfer_from': 'Supplier/Warehouse',
            'transfer_to': store.name,
            'status': 'Reviewed',
            'prepared_by_name': uploader_name,
            'received_by_name': uploader_name,
            'quantity': quantity,
            'received_quantity': received_qty,
            'short_over_qty': quantity - received_qty if quantity and received_qty is not None else 0,
            'remarks': delivery.manual_note,
        })
    return records, traced_total




def _build_taf_transfer_trace(store, transaction_date, product_master_id, direction):
    """Return the TafTransfer records that account for a store/day product's
    Trans-In or Trans-Out column. Mirrors the column source logic so the trace
    always matches the auto-populated values used by the InvenSync table."""
    if not store or not transaction_date or not product_master_id:
        return [], 0

    direction = str(direction or '').strip().lower()
    if direction not in ('in', 'out'):
        return [], 0

    normalized_store_name = str(store.name or '').strip().lower()

    if direction == 'out':
        query = (
            db.session.query(TafTransferItem, TafTransfer)
            .join(TafTransfer, TafTransfer.id == TafTransferItem.transfer_id)
            .filter(func.lower(func.trim(TafTransfer.transaction_type)).in_(['product transfer', 'egi plant transfer']))
            .filter(TafTransfer.store_id == store.id)
            .filter(TafTransfer.transaction_date == transaction_date)
        )
    elif direction == 'in':
        if not normalized_store_name:
            return [], 0
        query = (
            db.session.query(TafTransferItem, TafTransfer)
            .join(TafTransfer, TafTransfer.id == TafTransferItem.transfer_id)
            .filter(func.lower(func.trim(TafTransfer.transaction_type)) == 'product transfer')
            .filter(
                func.lower(func.trim(TafTransfer.transfer_to)) == normalized_store_name
            ).filter(
                func.lower(func.trim(TafTransfer.status)) != 'pending'
            ).filter(
                func.coalesce(TafTransfer.received_date, TafTransfer.transaction_date) == transaction_date
            )
        )

    transfer_rows = query.all()
    if not transfer_rows:
        return [], 0

    alias_lookup, master_lookup = _build_pos_sold_master_lookups()

    records = []
    traced_total = 0
    for transfer_item, transfer in transfer_rows:
        resolved_master_id = _resolve_pos_sold_master_id(
            transfer_item.item_name, alias_lookup, master_lookup
        )
        if resolved_master_id != int(product_master_id):
            continue

        quantity = int(transfer_item.quantity or 0)
        received_qty = int(transfer_item.received_quantity) if transfer_item.received_quantity is not None else quantity

        if direction == 'out':
            count_qty = quantity
        else:
            count_qty = received_qty
        if count_qty <= 0:
            continue

        traced_total += count_qty
        records.append({
            'control_no': getattr(transfer, 'control_no', None),
            'transaction_date': (
                transfer.transaction_date.strftime('%Y-%m-%d')
                if getattr(transfer, 'transaction_date', None) else ''
            ),
            'transaction_type': getattr(transfer, 'transaction_type', None),
            'transfer_from': getattr(transfer, 'transfer_from', None),
            'transfer_to': getattr(transfer, 'transfer_to', None),
            'status': getattr(transfer, 'status', None),
            'prepared_by_name': getattr(transfer, 'prepared_by_name', None),
            'received_by_name': getattr(transfer, 'received_by_name', None),
            'quantity': quantity,
            'received_quantity': received_qty,
            'short_over_qty': int(transfer_item.short_over_qty or 0),
            'unit_cost': float(transfer_item.unit_cost or 0.0),
            'line_total': float(transfer_item.line_total or 0.0),
            'remarks': transfer_item.remarks,
            'created_at': (
                transfer.created_at.strftime('%Y-%m-%d %H:%M')
                if getattr(transfer, 'created_at', None) else ''
            ),
        })

    return records, traced_total

# ================================
# Product Masterlist Section Start
# ================================

@api_handles.route('/product_masterlist', methods=['POST', 'GET'])
@login_required
def api_product_masterlist():
    if current_user.role not in ('Superadmin', 'Admin'):
        return {'type': 'error', 'message': 'Access denied.'}, 403

    try:
        current_page = int(request.form.get('page') or request.args.get('page') or 1)
    except (ValueError, TypeError):
        current_page = 1
    
    per_page = post_per_page

    query = ProductMaster.query.options(selectinload(ProductMaster.aliases))

    # -- Filters ----------------------------------------------
    filters_raw = request.form.get('filters')
    if filters_raw:
        try:
            filters = json.loads(filters_raw)

            if filters.get('category'):
                query = query.filter(ProductMaster.category == filters['category'])

            if filters.get('sub_category'):
                query = query.filter(ProductMaster.sub_category == filters['sub_category'])

        except json.JSONDecodeError:
            pass

    # -- Search -----------------------------------------------
    search = request.form.get('search')
    if search:
        pattern = f'%{search}%'
        query = query.filter(
            or_(
                cast(ProductMaster.code, String).ilike(pattern),
                ProductMaster.description.ilike(pattern),
                ProductMaster.category.ilike(pattern),
                ProductMaster.sub_category.ilike(pattern),
                cast(ProductMaster.tp, String).ilike(pattern),
                cast(ProductMaster.sp_p, String).ilike(pattern),
                cast(ProductMaster.sp_np, String).ilike(pattern),
                ProductMaster.shelf_life.ilike(pattern),
            )
        )

    # -- Sorting ----------------------------------------------
    sortby = request.form.get('sort')
    order = request.form.get('order_by', 'asc').lower()

    sortable_columns = {
        'id':          ProductMaster.id,
        'code':        ProductMaster.code,
        'description': ProductMaster.description,
        'category':    ProductMaster.category,
        'sub_category':ProductMaster.sub_category,
        'tp':          ProductMaster.tp,
        'sp_p':        ProductMaster.sp_p,
        'sp_np':       ProductMaster.sp_np,
        'shelf_life':  ProductMaster.shelf_life,
        'created_at':  ProductMaster.created_at,
    }

    if sortby in sortable_columns:
        sort_col = sortable_columns[sortby]
        query = query.order_by(desc(sort_col) if order == 'desc' else asc(sort_col))
    else:
        query = query.order_by(ProductMaster.id.asc())

    # -- Pagination -------------------------------------------
    pagination = query.paginate(page=current_page, per_page=per_page, error_out=False)
    results      = pagination.items
    total_pages  = pagination.pages
    total_results = pagination.total

    # -- Serialize --------------------------------------------
    product_list = []
    for product in results:
        product_list.append({
            'id':          product.id,
            'code':        product.code,
            'description': product.description,
            'category':    product.category,
            'sub_category':product.sub_category,
            'tp':          product.tp,
            'sp_p':        product.sp_p,
            'sp_np':       product.sp_np,
            'price_5_percent': Store.price_for_product(product, '5_percent'),
            'price_10_percent': Store.price_for_product(product, '10_percent'),
            'price_30_percent': Store.price_for_product(product, '30_percent'),
            'shelf_life':  product.shelf_life,
            'created_at':  product.created_at.strftime('%Y-%m-%d %H:%M:%S') if product.created_at else None,
            'updated_at':  product.updated_at.strftime('%Y-%m-%d %H:%M:%S') if product.updated_at else None,
            'aliases': [
                {
                    'id':         a.id,
                    'alias_name': a.alias_name,
                }
                for a in product.aliases
            ],
        })

    return {
        'type': 'success',
        'products': product_list,
        'pagination_data': {
            'current_page':  current_page,
            'total_pages':   total_pages,
            'total_results': total_results,
        }
    }



#Product Masterlist add api for v2   
@api_handles.route('/add_product_master', methods=['POST'])
@login_required
def add_product_master():
    if current_user.role not in ('Superadmin', 'Admin'):
        return {'type': 'error', 'message': 'Access denied.'}, 403
    try:
        data = request.get_json()

        # Validate required fields
        for field in ('description', 'category'):
            if not data.get(field):
                return {'type': 'error', 'message': f'Missing required field: {field}'}, 400

        # Check if code already exists
        existing = ProductMaster.query.filter_by(code=(data['code'])).first()
        if existing:
            return {'type': 'error', 'message': 'Product with this code already exists.'}, 400

        # Create new product
        five_percent_price = float(data['sp_np'])
        product = ProductMaster(
            code        = data['code'],
            description = data['description'].strip(),
            category    = data['category'].strip(),
            sub_category= data.get('sub_category', '').strip() or None,
            tp          = float(data['tp']),
            sp_p        = Store.calculate_tier_price(five_percent_price, '10_percent'),
            sp_np       = five_percent_price,
            shelf_life  = data.get('shelf_life', '').strip() or None,
        )
        db.session.add(product)
        db.session.commit()

        # Record initial prices as first price history entry
        db.session.add(ProductPriceChangeLog(
            product_id          = product.id,
            change_type         = 'CREATE',
            product_code        = str(product.code) if product.code is not None else None,
            product_description = product.description,
            old_tp              = None,
            new_tp              = product.tp,
            old_sp_p            = None,
            new_sp_p            = product.sp_p,
            old_sp_np           = None,
            new_sp_np           = product.sp_np,
            changed_by          = current_user.id,
            changed_by_username = getattr(current_user, 'username', None),
        ))
        db.session.commit()

        return {'type': 'success', 'message': 'Product added successfully.'}, 200

    except ValueError as e:
        db.session.rollback()
        return {'type': 'error', 'message': f'Invalid data format: {str(e)}'}, 400
    except Exception as e:
        db.session.rollback()
        return {'type': 'error', 'message': f'Error adding product: {str(e)}'}, 500
    
    
# Updating Product route for v2
@api_handles.route('/update_product_alias', methods=['POST'])
@login_required
def update_product_alias():
    if current_user.role not in ('Superadmin', 'Admin'):
        return {'type': 'error', 'message': 'Access denied.'}, 403
    try:
        data = request.get_json()
        alias_id = data.get('alias_id')
        new_alias_name = (data.get('alias_name') or '').strip()
        if not alias_id or not new_alias_name:
            return {'type': 'error', 'message': 'Missing alias_id or alias_name'}, 400
        
        alias = ProductAlias.query.get(alias_id)
        if not alias:
            return {'type': 'error', 'message': 'Alias not found'}, 404
        
        alias.alias_name = new_alias_name
        alias.normalized_alias = _normalize_product_text(new_alias_name)
        db.session.commit()
        clear_product_alias_cache()
        return {'type': 'success', 'message': 'Alias updated successfully.'}, 200
    except Exception as e:
        db.session.rollback()
        return {'type': 'error', 'message': f'Error: {str(e)}'}, 500

@api_handles.route('/delete_product_alias/<int:alias_id>', methods=['POST'])
@login_required
def delete_product_alias(alias_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        return {'type': 'error', 'message': 'Access denied.'}, 403
    try:
        alias = ProductAlias.query.get(alias_id)
        if not alias:
            return {'type': 'error', 'message': 'Alias not found'}, 404
        db.session.delete(alias)
        db.session.commit()
        clear_product_alias_cache()
        return {'type': 'success', 'message': 'Alias deleted successfully.'}, 200
    except Exception as e:
        db.session.rollback()
        return {'type': 'error', 'message': f'Error: {str(e)}'}, 500

# Updating Product route for v2
@api_handles.route('update_product_master/<int:product_id>', methods=['POST',"GET"])
@login_required
def update_product_master(product_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        return {'type': 'error', 'message': 'Access denied.'}, 403
    try:
        data = request.get_json()

        # Find product
        product = ProductMaster.query.get(product_id)
        if not product:
            return {'type': 'error', 'message': 'Product not found.'}, 404

        # Validate required fields
        for field in ('code', 'description', 'category'):
            if not data.get(field):
                return {'type': 'error', 'message': f'Missing required field: {field}'}, 400

        # Check code uniqueness against other products
        code = (data['code'])
        existing = ProductMaster.query.filter(
            ProductMaster.code == code,
            ProductMaster.id != product_id
        ).first()
        if existing:
            return {'type': 'error', 'message': 'Another product with this code already exists.'}, 400

        # Capture old prices before update
        old_tp    = product.tp
        old_sp_p  = product.sp_p
        old_sp_np = product.sp_np

        # Apply updates
        product.code         = code
        product.description  = data['description'].strip()
        product.category     = data['category'].strip()
        product.sub_category = data.get('sub_category', '').strip() or None
        product.tp           = float(data['tp'])
        product.sp_np        = float(data['sp_np'])
        product.sp_p         = Store.calculate_tier_price(product.sp_np, '10_percent')
        product.shelf_life   = data.get('shelf_life', '').strip() or None

        db.session.commit()

        # Record price change log if any price actually changed
        if any([
            (old_tp    or 0) != (product.tp    or 0),
            (old_sp_p  or 0) != (product.sp_p  or 0),
            (old_sp_np or 0) != (product.sp_np or 0),
        ]):
            db.session.add(ProductPriceChangeLog(
                product_id          = product.id,
                change_type         = 'UPDATE',
                product_code        = str(product.code) if product.code is not None else None,
                product_description = product.description,
                old_tp              = old_tp,
                new_tp              = product.tp,
                old_sp_p            = old_sp_p,
                new_sp_p            = product.sp_p,
                old_sp_np           = old_sp_np,
                new_sp_np           = product.sp_np,
                changed_by          = current_user.id,
                changed_by_username = getattr(current_user, 'username', None),
            ))
            db.session.commit()

        # Audit log
        log_audit_event(
            current_user.id,
            'UPDATE',
            'ProductMaster',
            product.id,
            {'action': 'Updated product', 'code': product.code, 'description': product.description}
        )

        return {'type': 'success', 'message': 'Product updated successfully.'}, 200

    except ValueError as e:
        db.session.rollback()
        return {'type': 'error', 'message': f'Invalid data format: {str(e)}'}, 400
    except Exception as e:
        db.session.rollback()
        return {'type': 'error', 'message': f'Error updating product: {str(e)}'}, 500
 

#removing product from masterlist v2
@api_handles.route('/delete_product_master/<int:product_id>', methods=['POST'])
@login_required
def delete_product_master(product_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        return {'type': 'error', 'message': 'Access denied.'}, 403
    try:
        # Find product
        product = ProductMaster.query.get(product_id)
        if not product:
            return {'type': 'error', 'message': 'Product not found.'}, 404

        # Store product info before deletion
        product_code        = product.code
        product_description = product.description

        # Delete product
        db.session.delete(product)
        db.session.commit()

        return {'type': 'success', 'message': 'Product deleted successfully.'}, 200

    except Exception as e:
        db.session.rollback()
        return {'type': 'error', 'message': f'Error deleting product: {str(e)}'}, 500


# = Product price change log =====
@api_handles.route('/getPriceHistoryByProductId', methods=['GET','POST'])
def get_price_history_by_product_id():
    try:
        product_id = int(request.args.get('product_id') or request.form.get('product_id'))
    except (ValueError, TypeError):
        return jsonify({'error': 'Invalid product_id'}), 400
    
    print(product_id)
    
    if not product_id:
        return jsonify({'error': 'product_id is required'}), 400

    logs = (
        db.session.query(ProductPriceChangeLog, ProductMaster)
        .join(ProductMaster, ProductPriceChangeLog.product_id == ProductMaster.id)
        .filter(ProductPriceChangeLog.product_id == product_id)
        .order_by(ProductPriceChangeLog.changed_at.asc())
        .all()
    )

    if not logs:
        return jsonify({
            'product_id':          product_id,
            'product_code':        None,
            'product_description': None,
            'product':             None,
            'stats_data':          []
        })

    # Aggregate: keep the LAST entry per calendar date
    daily = {}
    for log, product in logs:
        date_key = log.changed_at.strftime('%Y-%m-%d')
        daily[date_key] = (log, product)

    chart_data = []
    for date_key in sorted(daily.keys()):
        log, _ = daily[date_key]
        chart_data.append({
            'date':  date_key,
            'tp':    log.new_tp,
            'sp_p':  log.new_sp_p,
            'sp_np': log.new_sp_np,
        })

    _, product = list(daily.values())[-1]
    return jsonify({
        'product_id':          product_id,
        'product_code':        product.code,
        'product_description': product.description,
        'product': {
            'id':           product.id,
            'code':         product.code,
            'description':  product.description,
            'category':     product.category,
            'sub_category': product.sub_category,
            'tp':           product.tp,
            'sp_p':         product.sp_p,
            'sp_np':        product.sp_np
        },
        'stats_data': chart_data
    })

 
# ================================
# Product Masterlist Section End
# ================================

  
# ================================
# Clusters Section Start
# ================================


CLUSTER_VIEW_ROLES = ('Superadmin', 'Admin', 'General Manager', 'Operations Manager')
CLUSTER_MANAGE_ROLES = ('Superadmin', 'Admin')

@api_handles.route('/clusters_list_admin', methods=['POST','GET'])
@login_required
def list_clusters_admin():
    if current_user.role not in CLUSTER_VIEW_ROLES:
        return jsonify({ 'type': 'error', 'message': 'Access denied.' }), 403

    can_manage = current_user.role in ('Superadmin', 'Admin')

    try:
        current_page = int(request.form.get('page') or request.args.get('page') or 1)
    except (ValueError, TypeError):
        current_page = 1

    per_page = post_per_page

    query = Cluster.query.options(
        selectinload(Cluster.stores),
        selectinload(Cluster.manager)
    )

    # -- Search -----------------------------------------------
    search = request.form.get('search')
    if search:
        pattern = f'%{search}%'
        query = query.join(User, Cluster.manager_id == User.id, isouter=True).filter(
            or_(
                Cluster.name.ilike(pattern),
                Cluster.description.ilike(pattern),
                User.full_name.ilike(pattern),
                User.username.ilike(pattern),
            )
        )

    # -- Sorting ----------------------------------------------
    sortby = request.form.get('sort')
    order = request.form.get('order_by', 'asc').lower()

    sortable_columns = {
        'id':         Cluster.id,
        'name':       Cluster.name,
        'date_added': Cluster.date_added,
    }

    if sortby in sortable_columns:
        sort_col = sortable_columns[sortby]
        query = query.order_by(desc(sort_col) if order == 'desc' else asc(sort_col))
    else:
        query = query.order_by(Cluster.id.asc())

    # -- Pagination -------------------------------------------
    pagination    = query.paginate(page=current_page, per_page=per_page, error_out=False)
    results       = pagination.items
    total_pages   = pagination.pages
    total_results = pagination.total

    # -- Serialize --------------------------------------------
    data = []
    for c in results:
        data.append({
            'id':              c.id,
            'name':            c.name,
            'description':     c.description,
            'store_count':     len(c.stores),
            'manager_id':      c.manager_id,
            'manager_name':    c.manager.full_name if c.manager else 'Unassigned',
            'manager_initial': c.manager.username[0].upper() if c.manager else '?',
            'date_added':      c.date_added.strftime('%b %d, %Y') if c.date_added else None,
        })

    return jsonify({
        'type': 'success',
        'data': {
            'clusters':   data,
            'can_manage': can_manage,
        },
        'pagination_data': {
            'current_page':  current_page,
            'total_pages':   total_pages,
            'total_results': total_results,
        }
    })



@api_handles.route('/clusters_create', methods=['POST', 'GET'])
@login_required
def clusters_create_admin():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({ 'type': 'error', 'message': 'Access denied.' }), 403

    try:
        body       = request.get_json()
        name       = (body.get('name') or '').strip()
        description = (body.get('description') or '').strip()
        manager_id = body.get('manager_id')

        if not name:
            return jsonify({ 'type': 'error', 'message': 'Cluster name is required.' })

        if Cluster.query.filter_by(name=name).first():
            return jsonify({ 'type': 'error', 'message': f'Cluster "{name}" already exists.' })

        new_cluster = Cluster(
            name=name,
            description=description,
            manager_id=int(manager_id) if manager_id else None
        )

        db.session.add(new_cluster)
        db.session.flush()

        log_audit_event(
            action='admin.cluster.create',
            entity_type='Cluster',
            entity_id=new_cluster.id,
            reason='Cluster created by administrator.',
            details={
                'name':        new_cluster.name,
                'description': new_cluster.description,
                'manager_id':  new_cluster.manager_id,
            },
        )

        db.session.commit()

        return jsonify({ 'type': 'success', 'message': f'Cluster "{name}" created successfully.' })

    except Exception as e:
        db.session.rollback()
        return jsonify({ 'type': 'error', 'message': f'Error creating cluster: {str(e)}.' })



@api_handles.route('/clusters_update', methods=['POST', 'GET'])
@login_required
def clusters_update_admin():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({ 'type': 'error', 'message': 'Access denied.' }), 403

    try:
        body        = request.get_json()
        cluster_id  = body.get('id')
        name        = (body.get('name') or '').strip()
        description = (body.get('description') or '').strip()
        manager_id  = body.get('manager_id')

        if not cluster_id:
            return jsonify({ 'type': 'error', 'message': 'Cluster ID is required.' })

        if not name:
            return jsonify({ 'type': 'error', 'message': 'Cluster name is required.' })

        cluster = Cluster.query.get(cluster_id)

        if not cluster:
            return jsonify({ 'type': 'error', 'message': 'Cluster not found.' })

        # Check name conflict against other clusters
        existing = Cluster.query.filter_by(name=name).first()
        if existing and existing.id != cluster.id:
            return jsonify({ 'type': 'error', 'message': f'Cluster "{name}" already exists.' })

        old_details = {
            'name':        cluster.name,
            'description': cluster.description,
            'manager_id':  cluster.manager_id,
        }

        cluster.name        = name
        cluster.description = description
        cluster.manager_id  = int(manager_id) if manager_id else None

        log_audit_event(
            action='admin.cluster.update',
            entity_type='Cluster',
            entity_id=cluster.id,
            reason='Cluster updated by administrator.',
            details={
                'before': old_details,
                'after': {
                    'name':        cluster.name,
                    'description': cluster.description,
                    'manager_id':  cluster.manager_id,
                },
            },
        )

        db.session.commit()

        return jsonify({ 'type': 'success', 'message': f'Cluster "{name}" updated successfully.' })

    except Exception as e:
        db.session.rollback()
        return jsonify({ 'type': 'error', 'message': f'Error updating cluster: {str(e)}.' })
        


@api_handles.route('/clusters_delete', methods=['POST', 'GET'])
@login_required
def clusters_delete_admin():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({ 'type': 'error', 'message': 'Access denied.' }), 403

    try:
        body       = request.get_json()
        cluster_id = body.get('id')

        if not cluster_id:
            return jsonify({ 'type': 'error', 'message': 'Cluster ID is required.' })

        cluster = Cluster.query.get(cluster_id)

        if not cluster:
            return jsonify({ 'type': 'error', 'message': 'Cluster not found.' })

        if cluster.stores:
            return jsonify({ 'type': 'error', 'message': f'Cluster "{cluster.name}" still has {len(cluster.stores)} store(s). Remove all stores before deleting.' })

        cluster_name = cluster.name

        log_audit_event(
            action='admin.cluster.delete',
            entity_type='Cluster',
            entity_id=cluster.id,
            reason='Cluster deleted by administrator.',
            details={
                'name':        cluster.name,
                'description': cluster.description,
                'manager_id':  cluster.manager_id,
            },
        )

        db.session.delete(cluster)
        db.session.commit()

        return jsonify({ 'type': 'success', 'message': f'Cluster "{cluster_name}" deleted successfully.' })

    except Exception as e:
        db.session.rollback()
        return jsonify({ 'type': 'error', 'message': f'Error deleting cluster: {str(e)}.' })



@api_handles.route('/clusters_managers', methods=['POST', 'GET'])
@login_required
def clusters_managers_admin():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({ 'type': 'error', 'message': 'Access denied.' }), 403

    try:
        managers = User.query.filter_by(role='Cluster Manager').all()

        data = [
            {
                'id':        m.id,
                'full_name': m.full_name,
                'username':  m.username,
            }
            for m in managers
        ]

        return jsonify({ 'type': 'success', 'data': data })

    except Exception as e:
        return jsonify({ 'type': 'error', 'message': f'Error loading managers: {str(e)}.' })



# api for listing stores for a specified cluster
@api_handles.route('/clusters_stores_list', methods=['POST', 'GET'])
@login_required
def clusters_stores_list():
    if current_user.role not in CLUSTER_VIEW_ROLES:
        return jsonify({'type': 'error', 'message': 'Access denied.'}), 403

    can_manage = current_user.role in ('Superadmin', 'Admin')

    try:
        current_page = int(request.form.get('page') or request.args.get('page') or 1)
    except (ValueError, TypeError):
        current_page = 1

    per_page = post_per_page

    # -- Cluster ID Extraction --------------------------------
    cluster_id = request.form.get('cluster_id') or request.args.get('cluster_id')
    if not cluster_id:
        return jsonify({'type': 'error', 'message': 'cluster_id is required.'}), 400

    try:
        cluster_id = int(cluster_id)
    except (ValueError, TypeError):
        return jsonify({'type': 'error', 'message': 'Invalid cluster_id provided.'}), 400

    cluster = Cluster.query.get_or_404(cluster_id)

    # -- Base Query for Cluster Stores ------------------------
    query = Store.query.filter(Store.cluster_id == cluster_id)

    # -- Scope Filter (Starlink handling) ---------------------
    scope = request.form.get('scope') or request.args.get('scope')
    if scope == 'starlink':
        query = query.filter(Store.name.ilike('%starlink%'))
    else:
        query = query.filter(~Store.name.ilike('%starlink%'))

    # -- Search Stores ----------------------------------------
    search = request.form.get('search')
    if search:
        pattern = f'%{search}%'
        query = query.filter(
            or_(
                Store.name.ilike(pattern),
                Store.code.ilike(pattern) if hasattr(Store, 'code') else Store.name.ilike(pattern)
            )
        )

    # -- Sorting ----------------------------------------------
    sortby = request.form.get('sort')
    order = request.form.get('order_by', 'asc').lower()

    sortable_columns = {
        'id': Store.id,
        'name': Store.name,
        'date_added': getattr(Store, 'date_added', Store.id)
    }

    if sortby in sortable_columns:
        sort_col = sortable_columns[sortby]
        query = query.order_by(desc(sort_col) if order == 'desc' else asc(sort_col))
    else:
        query = query.order_by(Store.id.asc())

    # -- Pagination -------------------------------------------
    pagination = query.paginate(page=current_page, per_page=per_page, error_out=False)
    results = pagination.items
    total_pages = pagination.pages
    total_results = pagination.total

    # -- Serialize --------------------------------------------
    stores_data = [
        {
            'id': s.id,
            'name': s.name,
            'code': getattr(s, 'code', None),
            'cluster_id': s.cluster_id,
            'address': getattr(s, 'address', None),
            'date_added': s.date_added.strftime('%b %d, %Y') if getattr(s, 'date_added', None) else None,
        }
        for s in results
    ]

    return jsonify({
        'type': 'success',
        'data': {
            'cluster': {
                'id': cluster.id,
                'name': cluster.name,
            },
            'stores': stores_data,
            'can_manage': can_manage,
        },
        'pagination_data': {
            'current_page': current_page,
            'total_pages': total_pages,
            'total_results': total_results,
        }
    })



def _get_cluster_from_request():
    try:
        cluster_id = int(request.form.get('cluster_id') or request.args.get('cluster_id') or 0)
    except (ValueError, TypeError):
        cluster_id = 0
    return db.session.get(Cluster, cluster_id)


def _cluster_store_dict(store):
    return {
        'id': store.id,
        'name': store.name,
        'address': getattr(store, 'address', None)
    }


@api_handles.route('/get_cluster_manage_info', methods=['GET', 'POST'])
@login_required
def get_cluster_manage_info():
    if current_user.role not in CLUSTER_VIEW_ROLES:
        return {'type': 'error', 'message': 'Access denied.'}

    cluster = _get_cluster_from_request()
    if not cluster:
        return {'type': 'error', 'message': 'Cluster not found.'}

    can_manage = current_user.role in CLUSTER_MANAGE_ROLES

    manager = None
    if cluster.manager:
        manager = {'id': cluster.manager.id, 'full_name': cluster.manager.full_name}

    data = {
        'type': 'success',
        'can_manage': can_manage,
        'cluster': {
            'id': cluster.id,
            'name': cluster.name,
            'description': cluster.description,
            'store_count': Store.query.filter(Store.cluster_id == cluster.id).count(),
            'manager': manager
        },
        'available_stores': [],
        'available_managers': []
    }

    if can_manage:
        available_stores = Store.query.filter(Store.cluster_id.is_(None)).order_by(Store.name).all()
        available_managers = User.query.filter_by(role='Cluster Manager').order_by(User.full_name).all()
        data['available_stores'] = [_cluster_store_dict(store) for store in available_stores]
        data['available_managers'] = [
            {'id': user.id, 'full_name': user.full_name, 'username': user.username}
            for user in available_managers
        ]

    return data


@api_handles.route('/add_cluster_stores', methods=['POST'])
@login_required
def add_cluster_stores():
    if current_user.role not in CLUSTER_MANAGE_ROLES:
        return {'type': 'error', 'message': 'You do not have permission to manage clusters.'}

    cluster = _get_cluster_from_request()
    if not cluster:
        return {'type': 'error', 'message': 'Cluster not found.'}

    store_ids = []
    for raw_id in request.form.getlist('store_ids'):
        try:
            store_ids.append(int(raw_id))
        except (ValueError, TypeError):
            continue

    if not store_ids:
        return {'type': 'error', 'message': 'Select at least one store.'}

    stores = Store.query.filter(Store.id.in_(store_ids), Store.cluster_id.is_(None)).all()
    if not stores:
        return {'type': 'error', 'message': 'The selected stores are no longer available.'}

    try:
        for store in stores:
            store.cluster_id = cluster.id
        db.session.commit()
    except Exception:
        db.session.rollback()
        return {'type': 'error', 'message': 'Failed to add stores.'}

    return {'type': 'success', 'message': str(len(stores)) + ' store(s) added to ' + cluster.name + '.'}


@api_handles.route('/remove_cluster_store', methods=['POST'])
@login_required
def remove_cluster_store():
    if current_user.role not in CLUSTER_MANAGE_ROLES:
        return {'type': 'error', 'message': 'You do not have permission to manage clusters.'}

    cluster = _get_cluster_from_request()
    if not cluster:
        return {'type': 'error', 'message': 'Cluster not found.'}

    try:
        store_id = int(request.form.get('store_id') or 0)
    except (ValueError, TypeError):
        store_id = 0

    store = db.session.get(Store, store_id)
    if not store or store.cluster_id != cluster.id:
        return {'type': 'error', 'message': 'Store is not part of this cluster.'}

    try:
        store.cluster_id = None
        db.session.commit()
    except Exception:
        db.session.rollback()
        return {'type': 'error', 'message': 'Failed to remove store.'}

    return {'type': 'success', 'message': store.name + ' removed from ' + cluster.name + '.'}


@api_handles.route('/assign_cluster_manager', methods=['POST'])
@login_required
def assign_cluster_manager():
    if current_user.role not in CLUSTER_MANAGE_ROLES:
        return {'type': 'error', 'message': 'You do not have permission to manage clusters.'}

    cluster = _get_cluster_from_request()
    if not cluster:
        return {'type': 'error', 'message': 'Cluster not found.'}

    try:
        manager_id = int(request.form.get('manager_id') or 0)
    except (ValueError, TypeError):
        manager_id = 0

    manager = db.session.get(User, manager_id)
    if not manager or manager.role != 'Cluster Manager':
        return {'type': 'error', 'message': 'Select a valid Cluster Manager.'}

    try:
        cluster.manager_id = manager.id
        db.session.commit()
    except Exception:
        db.session.rollback()
        return {'type': 'error', 'message': 'Failed to assign manager.'}

    return {'type': 'success', 'message': manager.full_name + ' assigned to ' + cluster.name + '.'}
    
    
    
# -------- Cluster Data Sub Section    
    

CLUSTER_REPORT_FIELDS = (
    'pos_gross_sales', 'ci_regular_gross_sales',
    'gds_sales', 'gds_tc', 'grab_sales', 'grab_tc', 'foodpanda_sales', 'foodpanda_tc',
    'boothselling_sales', 'boothselling_tc', 'bulk_order_sales', 'bulk_order_tc',
    'reseller_sales', 'reseller_tc', 'tieup_sales', 'tieup_tc',
    'gow_sales', 'gow_tc', 'ambulant_sales', 'ambulant_tc',
    'senior_pwd_discount', 'promo_ldts_discount', 'bulk_orders_discount',
    'pos_qty_gc', 'pos_qty_rolls', 'pos_qty_premium', 'pos_qty_cheesy_ensay',
    'pos_qty_slices', 'pos_qty_mamon',
    'ending_inv_gc', 'ending_inv_rolls', 'ending_inv_premium',
)

CLUSTER_CALC_FIELDS = (
    'total_gross_sales', 'vs_tgt', 'net_sales', 'ar', 'vs_ly', 'tc_total', 'ac',
    'wastage_amount', 'wastage_percent', 'total_discount', 'discount_percent',
)


def _cd_num(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _cd_clean(value):
    if isinstance(value, dict):
        return {str(key): _cd_clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_cd_clean(item) for item in value]
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def _cd_calc_value(calc, key):
    if calc is None:
        return 0.0
    if isinstance(calc, dict):
        return _cd_num(calc.get(key))
    return _cd_num(getattr(calc, key, 0))


def _cd_serialize_report(report):
    item = {'id': report.id, 'status': report.status or ''}
    for field in CLUSTER_REPORT_FIELDS:
        item[field] = _cd_num(getattr(report, field, 0))
    calc = getattr(report, 'calc', None)
    item['calc'] = {key: _cd_calc_value(calc, key) for key in CLUSTER_CALC_FIELDS}
    return item


def _cd_resolve_scope():
    from .models import Cluster, Store
    from .views import _get_area_manager_cluster_ids, _apply_store_scope_filter

    role = (current_user.role or '').strip()

    if role not in ('Cluster Manager', 'Admin', 'Superadmin', 'General Manager', 'Area Manager', 'Operations Manager'):
        return None, {'type': 'error', 'message': 'Access denied. Only Cluster Managers, Area Managers, Admins, General Managers, and Operations Managers can access this page.'}

    cluster_id = request.form.get('cluster_id', type=int) or request.args.get('cluster_id', type=int)

    if role == 'Cluster Manager':
        cluster = Cluster.query.filter_by(manager_id=current_user.id).first()
        if not cluster:
            return None, {'type': 'error', 'message': 'You are not assigned to any cluster yet.'}
    else:
        if not cluster_id:
            return None, {'type': 'error', 'message': 'Please choose a cluster to view data.'}
        if role == 'Area Manager' and cluster_id not in _get_area_manager_cluster_ids(current_user):
            return None, {'type': 'error', 'message': 'Access denied. You are not assigned to this cluster.'}
        cluster = Cluster.query.get(cluster_id)
        if not cluster:
            return None, {'type': 'error', 'message': 'Cluster not found.'}

    stores = Store.query.filter_by(cluster_id=cluster.id).all()
    stores = _apply_store_scope_filter(stores, request)
    cluster_store_ids = [store.id for store in stores]
    store_ids = list(cluster_store_ids)

    store_filter = (request.form.get('store_id') or request.args.get('store_id') or '').strip()
    if store_filter:
        try:
            selected_store_id = int(store_filter)
        except (TypeError, ValueError):
            return None, {'type': 'error', 'message': 'Invalid store selection.'}
        if selected_store_id not in cluster_store_ids:
            return None, {'type': 'error', 'message': 'Selected store does not belong to this cluster.'}
        store_ids = [selected_store_id]

    scope = {
        'role': role,
        'cluster': cluster,
        'stores': stores,
        'store_ids': store_ids,
        'store_filter': store_filter,
    }
    return scope, None


@api_handles.route('/cluster_data_v2', methods=['GET', 'POST'])
@login_required
def cluster_data_v2():
    from .models import DailyReport, StoreTarget
    from .views import (
        _coalesce_numeric_fields_for_reports,
        _apply_pos_qty_from_pos_categories,
        _apply_ending_inventory_from_invensync,
        _apply_taf_wastage_amounts,
        _consolidate_cluster_reports_by_date,
        _aggregate_targets_by_day,
        _build_acc_targets_by_day,
        _build_acc_sales_by_day,
        _build_mtd_metrics_by_day,
        _attach_report_calc_fields,
        _build_cluster_manager_summary,
        _group_reports_by_date,
        _get_team_name,
    )

    scope, error = _cd_resolve_scope()
    if error:
        return error

    today = date.today()
    try:
        month_int = int(request.form.get('month') or request.args.get('month') or today.month)
        year_int = int(request.form.get('year') or request.args.get('year') or today.year)
        if month_int < 1 or month_int > 12:
            raise ValueError('month')
        date(year_int, month_int, 1)
    except (ValueError, TypeError):
        return {'type': 'error', 'message': 'Invalid month or year.'}

    cluster = scope['cluster']
    stores = scope['stores']
    store_ids = scope['store_ids']

    _, num_days = monthrange(year_int, month_int)
    start_date = date(year_int, month_int, 1)
    end_date = date(year_int, month_int, num_days)

    reports = DailyReport.query.filter(
        DailyReport.store_id.in_(store_ids),
        DailyReport.report_date >= start_date,
        DailyReport.report_date <= end_date
    ).all()
    _coalesce_numeric_fields_for_reports(reports)
    _apply_pos_qty_from_pos_categories(reports)
    _apply_ending_inventory_from_invensync(reports)
    _apply_taf_wastage_amounts(reports)
    consolidated_reports = reports if scope['store_filter'] else _consolidate_cluster_reports_by_date(reports)

    targets = StoreTarget.query.filter(
        StoreTarget.store_id.in_(store_ids),
        StoreTarget.target_date >= start_date,
        StoreTarget.target_date <= end_date
    ).all()

    daily_targets = _aggregate_targets_by_day(targets)
    acc_daily_targets = _build_acc_targets_by_day(year_int, month_int, daily_targets)
    acc_daily_sales = _build_acc_sales_by_day(year_int, month_int, consolidated_reports)
    mtd_metrics_by_day = _build_mtd_metrics_by_day(year_int, month_int, acc_daily_sales, acc_daily_targets)
    _attach_report_calc_fields(
        consolidated_reports,
        daily_targets,
        prioritize_pending=True,
        acc_targets_by_day=acc_daily_targets,
        acc_sales_by_day=acc_daily_sales
    )
    summary = _build_cluster_manager_summary(consolidated_reports, targets)
    reports_by_date = _group_reports_by_date(consolidated_reports)

    team_name = _get_team_name(cluster)
    selected_store_name = team_name
    if scope['store_filter']:
        for store in stores:
            if str(store.id) == str(int(scope['store_filter'])):
                selected_store_name = store.name
                break

    return {
        'type': 'success',
        'cluster': {'id': cluster.id, 'name': cluster.name},
        'team_name': team_name,
        'selected_store_name': selected_store_name,
        'stores': [{'id': store.id, 'name': store.name} for store in stores],
        'filters': {
            'month': month_int,
            'year': year_int,
            'store_id': str(int(scope['store_filter'])) if scope['store_filter'] else '',
        },
        'today': {'year': today.year, 'month': today.month, 'day': today.day},
        'days_in_month': num_days,
        'summary': _cd_clean(summary),
        'daily_targets': _cd_clean(daily_targets),
        'acc_daily_targets': _cd_clean(acc_daily_targets),
        'acc_daily_sales': _cd_clean(acc_daily_sales),
        'mtd_metrics_by_day': _cd_clean(mtd_metrics_by_day),
        'reports_by_date': {
            str(date_key): [_cd_serialize_report(report) for report in day_reports]
            for date_key, day_reports in reports_by_date.items()
        },
    }


@api_handles.route('/cluster_data_pos_sold', methods=['GET', 'POST'])
@login_required
def cluster_data_pos_sold():
    from . import db
    from .models import DailyReport, PosSold
    from .views import _is_grand_total_product_name

    scope, error = _cd_resolve_scope()
    if error:
        return error

    store_ids = scope['store_ids']
    store_name_by_id = {int(store.id): (store.name or '') for store in scope['stores']}

    years_rows = (
        db.session.query(extract('year', DailyReport.report_date))
        .select_from(DailyReport)
        .join(PosSold, PosSold.daily_report_id == DailyReport.id)
        .filter(DailyReport.store_id.in_(store_ids))
        .distinct()
        .all()
    )
    years = sorted({int(row[0]) for row in years_rows if row[0] is not None})

    latest_row = (
        db.session.query(DailyReport.report_date)
        .select_from(DailyReport)
        .join(PosSold, PosSold.daily_report_id == DailyReport.id)
        .filter(DailyReport.store_id.in_(store_ids))
        .order_by(DailyReport.report_date.desc())
        .first()
    )
    latest_date = latest_row[0] if latest_row else None

    raw_date = (request.form.get('date') or request.args.get('date') or '').strip()
    if raw_date:
        try:
            target_date = datetime.strptime(raw_date, '%Y-%m-%d').date()
        except ValueError:
            return {'type': 'error', 'message': 'Invalid date.'}
    else:
        target_date = latest_date

    scope_reports = []
    if target_date:
        scope_reports = (
            DailyReport.query
            .join(PosSold, PosSold.daily_report_id == DailyReport.id)
            .filter(DailyReport.store_id.in_(store_ids), DailyReport.report_date == target_date)
            .group_by(DailyReport.id)
            .order_by(DailyReport.id.desc())
            .all()
        )

    report_ids = [int(report.id) for report in scope_reports]
    items_by_report = {}
    if report_ids:
        pos_items = (
            PosSold.query
            .filter(PosSold.daily_report_id.in_(report_ids))
            .order_by(PosSold.daily_report_id.asc(), PosSold.id.asc())
            .all()
        )
        for item in pos_items:
            if _is_grand_total_product_name(item.product_name):
                continue
            items_by_report.setdefault(int(item.daily_report_id), []).append({
                'product_name': item.product_name,
                'quantity': int(item.quantity or 0),
                'net_sales': float(item.net_sales or 0.0),
            })

    reports = []
    for report in scope_reports:
        reports.append({
            'report_id': int(report.id),
            'store_id': int(report.store_id),
            'store_name': store_name_by_id.get(int(report.store_id), f'Store {report.store_id}'),
            'date': report.report_date.strftime('%Y-%m-%d') if report.report_date else '',
            'label': report.report_date.strftime('%B %d, %Y') if report.report_date else '',
            'items': items_by_report.get(int(report.id), []),
        })

    return {
        'type': 'success',
        'date': target_date.strftime('%Y-%m-%d') if target_date else '',
        'latest_date': latest_date.strftime('%Y-%m-%d') if latest_date else '',
        'years': years,
        'reports': reports,
    }
    
    
    

# ================================
# Clusters Masterlist Section End
# ================================

 
 
# ================================
# Stores Section Start
# ================================
@api_handles.route('/stores', methods=['POST', 'GET'])
@login_required
def api_stores_list():
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager', 'Cluster Manager'):
        return jsonify({'type': 'error', 'message': 'Access denied.'}), 403
    can_manage = current_user.role in ('Superadmin', 'Admin')
    try:
        current_page = int(request.form.get('page') or request.args.get('page') or 1)
    except (ValueError, TypeError):
        current_page = 1
    per_page = post_per_page
    query = Store.query.options(
        selectinload(Store.manager),
        selectinload(Store.cluster)
    )
    # -- Scope filter -----------------------------------------
    store_scope = request.form.get('store_scope') or request.args.get('store_scope')
    if store_scope == 'starlink':
        query = query.filter(Store.name.ilike('%starlink%'))
    else:
        query = query.filter(~Store.name.ilike('%starlink%'))
    # -- Search -----------------------------------------------
    search = request.form.get('search') or request.args.get('search')
    if search:
        pattern = f'%{search}%'
        query = query.filter(
            or_(
                Store.name.ilike(pattern),
                Store.address.ilike(pattern),
            )
        )
    # -- Sorting ----------------------------------------------
    sortby = request.form.get('sort') or request.args.get('sort')
    order  = (request.form.get('order_by') or request.args.get('order_by') or 'asc').lower()
    sortable_columns = {
        'id':         Store.id,
        'name':       Store.name,
        'address':    Store.address,
        'date_added': Store.date_added,
    }
    if sortby in sortable_columns:
        sort_col = sortable_columns[sortby]
        query = query.order_by(desc(sort_col) if order == 'desc' else asc(sort_col))
    else:
        query = query.order_by(Store.id.asc())
    # -- Pagination -------------------------------------------
    pagination    = query.paginate(page=current_page, per_page=per_page, error_out=False)
    results       = pagination.items
    total_pages   = pagination.pages
    total_results = pagination.total
    # -- Serialize --------------------------------------------
    data = []
    for s in results:
        data.append({
            'id':                  s.id,
            'name':                s.name,
            'address':             s.address,
            'is_one_year_already': s.is_one_year_already,
            'manager_id':          s.manager_id,
            'manager_name':        s.manager.full_name if s.manager else None,
            'manager_username':    s.manager.username if s.manager else None,
            'cluster_name':        s.cluster.name if s.cluster else None,
            'date_added':          s.date_added.strftime('%b %d, %Y') if s.date_added else None,
        })
    return jsonify({
        'type': 'success',
        'data': {
            'stores':     data,
            'can_manage': can_manage,
        },
        'pagination_data': {
            'current_page':  current_page,
            'total_pages':   total_pages,
            'total_results': total_results,
        }
    })


@api_handles.route('/stores_managers_available', methods=['GET', 'POST'])
@login_required
def api_stores_managers_available():
    from .views import _apply_store_scope_filter
    all_stores = Store.query.all()
    scoped_stores = _apply_store_scope_filter(all_stores, request)
    assigned_manager_ids = [s.manager_id for s in scoped_stores if s.manager_id]
    available_managers = User.query.filter(
        User.role == 'Store Manager',
        ~User.id.in_(assigned_manager_ids)
    ).all()
    return jsonify({
        'type': 'success',
        'data': [
            {'id': m.id, 'full_name': m.full_name, 'username': m.username}
            for m in available_managers
        ]
    })
    
    
    

@api_handles.route('/managers_all', methods=['GET', 'POST'])
@login_required
def api_stores_managers_all():
    all_managers = User.query.filter(User.role == 'Store Manager').all()
    return jsonify({
        'type': 'success',
        'data': [
            {'id': m.id, 'full_name': m.full_name, 'username': m.username}
            for m in all_managers
        ]
    })
 
 
 

@api_handles.route('/stores/create', methods=['POST'])
@login_required
def api_stores_create():
    try:
        data       = request.get_json()
        name       = (data.get('name') or '').strip()
        address    = (data.get('address') or '').strip()
        manager_id = data.get('manager_id') or None
        is_one_year_already = data.get('is_one_year_already', '0') == '1'

        if not name or not address:
            return jsonify({'type': 'error', 'message': 'Store name and address are required.'}), 400

        if Store.query.filter_by(name=name).first():
            return jsonify({'type': 'error', 'message': 'A store with this name already exists.'}), 400

        new_store = Store(
            name=name,
            address=address,
            is_one_year_already=is_one_year_already,
            manager_id=int(manager_id) if manager_id else None
        )
        db.session.add(new_store)
        db.session.flush()
        log_audit_event(
            action='admin.store.create',
            entity_type='Store',
            entity_id=new_store.id,
            reason='Store created by administrator.',
            details={
                'name':                new_store.name,
                'address':             new_store.address,
                'store_group':         new_store.store_group,
                'is_one_year_already': new_store.is_one_year_already,
                'manager_id':          new_store.manager_id,
            },
        )
        db.session.commit()
        return jsonify({'type': 'success', 'message': f'Store "{name}" created successfully.'})

    except Exception as e:
        db.session.rollback()
        return jsonify({'type': 'error', 'message': f'Error creating store: {str(e)}'}), 500
 


@api_handles.route('/stores/<int:store_id>/assign-manager', methods=['POST'])
@login_required
def api_stores_assign_manager(store_id):
    try:
        store = Store.query.get_or_404(store_id)
        data = request.get_json()
        manager_id = data.get('manager_id')
        previous_manager_id = store.manager_id

        if not manager_id:
            return jsonify({'type': 'error', 'message': 'Please select a manager.'}), 400

        manager = User.query.get(int(manager_id))
        if not manager or manager.role != 'Store Manager':
            return jsonify({'type': 'error', 'message': 'Invalid manager selection.'}), 400

        existing_store = Store.query.filter_by(manager_id=int(manager_id)).first()
        if existing_store and existing_store.id != store_id:
            return jsonify({'type': 'error', 'message': f'Manager {manager.full_name} is already assigned to {existing_store.name}.'}), 400

        store.manager_id = int(manager_id)
        log_audit_event(
            action='admin.store.assign_manager',
            entity_type='Store',
            entity_id=store.id,
            reason='Store manager reassigned.',
            details={
                'store_name':          store.name,
                'previous_manager_id': previous_manager_id,
                'new_manager_id':      store.manager_id,
            },
        )
        db.session.commit()
        return jsonify({'type': 'success', 'message': f'Manager "{manager.full_name}" assigned to "{store.name}" successfully.'})

    except Exception as e:
        db.session.rollback()
        return jsonify({'type': 'error', 'message': f'Error assigning manager: {str(e)}'}), 500


@api_handles.route('/stores/<int:store_id>/update', methods=['POST'])
@login_required
def api_stores_update(store_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'type': 'error', 'message': 'Access denied. Only Admins and Superadmins can update stores.'}), 403

    try:
        store = Store.query.get_or_404(store_id)
        data  = request.get_json()

        previous_state = {
            'name':                store.name,
            'address':             store.address,
            'is_one_year_already': store.is_one_year_already,
            'manager_id':          store.manager_id,
        }

        name                = (data.get('name') or '').strip()
        address             = (data.get('address') or '').strip()
        is_one_year_already = data.get('is_one_year_already', '0') == '1'
        manager_id_raw      = (data.get('manager_id') or '')

        if not name or not address:
            return jsonify({'type': 'error', 'message': 'Store name and address are required.'}), 400

        if name != store.name:
            existing = Store.query.filter(Store.name == name, Store.id != store_id).first()
            if existing:
                return jsonify({'type': 'error', 'message': 'A store with this name already exists.'}), 400

        new_manager_id = None
        if manager_id_raw:
            new_manager_id = int(manager_id_raw)
            manager = User.query.get(new_manager_id)
            if not manager or manager.role != 'Store Manager':
                return jsonify({'type': 'error', 'message': 'Invalid manager selection.'}), 400

            existing_store = Store.query.filter_by(manager_id=new_manager_id).first()
            if existing_store and existing_store.id != store_id:
                return jsonify({'type': 'error', 'message': f'Manager {manager.full_name} is already assigned to {existing_store.name}.'}), 400

        store.name                = name
        store.address             = address
        store.is_one_year_already = is_one_year_already
        store.manager_id          = new_manager_id

        log_audit_event(
            action='admin.store.update',
            entity_type='Store',
            entity_id=store.id,
            reason='Store updated by administrator.',
            details={
                'before': previous_state,
                'after': {
                    'name':                store.name,
                    'address':             store.address,
                    'is_one_year_already': store.is_one_year_already,
                    'manager_id':          store.manager_id,
                },
            },
        )
        db.session.commit()
        return jsonify({'type': 'success', 'message': f'Store "{name}" updated successfully.'})

    except Exception as e:
        db.session.rollback()
        return jsonify({'type': 'error', 'message': f'Error updating store: {str(e)}'}), 500


@api_handles.route('/stores/<int:store_id>/delete', methods=['POST'])
@login_required
def api_stores_delete(store_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'type': 'error', 'message': 'Access denied. Only Admins and Superadmins can delete stores.'}), 403

    try:
        store = Store.query.get_or_404(store_id)
        store_snapshot = {
            'name':       store.name,
            'address':    store.address,
            'manager_id': store.manager_id,
        }
        log_audit_event(
            action='admin.store.delete',
            entity_type='Store',
            entity_id=store.id,
            reason='Store deleted by administrator.',
            details=store_snapshot,
        )
        db.session.delete(store)
        db.session.commit()
        return jsonify({'type': 'success', 'message': f'Store "{store_snapshot["name"]}" deleted successfully.'})

    except Exception as e:
        db.session.rollback()
        return jsonify({'type': 'error', 'message': f'Error deleting store: {str(e)}'}), 500
 
# ================================
# Stores Section End
# ================================
  
  
  
# ================================
# Stores Targets Section Start
# ================================
  
@api_handles.route('/targets/sheet', methods=['GET', 'POST'])
@login_required
def targets_sheet():
    if current_user.role not in ('Superadmin', 'General Manager'):
        return jsonify({'type': 'error', 'message': 'Access denied.'}), 403

    try:
        store_id = request.form.get('store_id') or request.args.get('store_id')
        month    = (request.form.get('month') or request.args.get('month') or '').strip()

        if not store_id:
            return jsonify({'type': 'error', 'message': 'No store selected.'}), 400

        store = Store.query.get(int(store_id))
        if not store:
            return jsonify({'type': 'error', 'message': 'Store not found.'}), 404

        try:
            month_start = datetime.strptime(month, '%Y-%m').date().replace(day=1)
        except ValueError:
            month_start = date.today().replace(day=1)

        next_month = (
            date(month_start.year + 1, 1, 1)
            if month_start.month == 12
            else date(month_start.year, month_start.month + 1, 1)
        )

        targets = StoreTarget.query.filter(
            StoreTarget.store_id == int(store_id),
            StoreTarget.target_date >= month_start,
            StoreTarget.target_date < next_month,
        ).all()

        target_by_date = {t.target_date: t for t in targets}

        rows = []
        current_date = month_start
        while current_date < next_month:
            t = target_by_date.get(current_date)
            rows.append({
                'date':          current_date.strftime('%Y-%m-%d'),
                'date_label':    current_date.strftime('%b %d, %Y'),
                'target_net':    float(t.target_net    or 0) if t else 0.0,
                'last_year_net': float(t.last_year_net or 0) if t else 0.0,
                'gbi_target':    float(t.gbi_target    or 0) if t else 0.0,
            })
            current_date += timedelta(days=1)

        cluster_data_url = None
        if store.cluster_id:
            cluster_data_url = url_for(
                'views.cluster_data_v2_page',
                cluster_id=store.cluster_id,
                store_id=store_id,
                month=f'{month_start.month:02d}',
                year=str(month_start.year),
            )

        return jsonify({
            'type':             'success',
            'rows':             rows,
            'cluster_data_url': cluster_data_url,
        })

    except Exception as e:
        return jsonify({'type': 'error', 'message': str(e)})
  
  
@api_handles.route('/targets/save', methods=['POST'])
@login_required
def targets_save():
    if current_user.role not in ('Superadmin', 'General Manager'):
        return jsonify({'type': 'error', 'message': 'Access denied.'}), 403

    try:
        store_id       = request.form.get('store_id', type=int)
        cluster_id     = request.form.get('cluster_id', type=int)
        selected_month = (request.form.get('target_month') or '').strip()

        if not store_id:
            return jsonify({'type': 'error', 'message': 'Please select a store.'}), 400

        store = Store.query.get(store_id)
        if not store:
            return jsonify({'type': 'error', 'message': 'Store not found.'}), 404

        if not cluster_id:
            cluster_id = store.cluster_id

        try:
            month_start = datetime.strptime(selected_month, '%Y-%m').date().replace(day=1)
        except ValueError:
            return jsonify({'type': 'error', 'message': 'Invalid month format.'}), 400

        next_month = (
            date(month_start.year + 1, 1, 1)
            if month_start.month == 12
            else date(month_start.year, month_start.month + 1, 1)
        )

        existing_targets = {
            t.target_date: t
            for t in StoreTarget.query.filter(
                StoreTarget.store_id == store_id,
                StoreTarget.target_date >= month_start,
                StoreTarget.target_date < next_month,
            ).all()
        }

        date_values       = request.form.getlist('target_date[]')
        target_net_values = request.form.getlist('target_net[]')
        last_year_values  = request.form.getlist('last_year_net[]')
        gbi_target_values = request.form.getlist('gbi_target[]')

        saved_count = 0
        for idx, raw_date in enumerate(date_values):
            try:
                target_date = datetime.strptime(str(raw_date or '').strip(), '%Y-%m-%d').date()
            except ValueError:
                continue

            if target_date < month_start or target_date >= next_month:
                continue

            target = existing_targets.get(target_date)
            if not target:
                target = StoreTarget(
                    store_id=store_id,
                    target_date=target_date,
                    uploaded_by=current_user.id,
                )
                db.session.add(target)

            target.target_net    = float(target_net_values[idx])    if idx < len(target_net_values)    and target_net_values[idx]    else 0.0
            target.last_year_net = float(last_year_values[idx])     if idx < len(last_year_values)     and last_year_values[idx]     else 0.0
            target.gbi_target    = float(gbi_target_values[idx])    if idx < len(gbi_target_values)    and gbi_target_values[idx]    else 0.0
            saved_count += 1

        log_audit_event(
            action='admin.targets.month_save',
            entity_type='StoreTarget',
            entity_id=store_id,
            reason='Monthly store targets saved from grid.',
            details={
                'store_id':      store_id,
                'target_month':  selected_month,
                'records_saved': saved_count,
            },
        )
        db.session.commit()

        return jsonify({
            'type':    'success',
            'message': f'Saved {saved_count} target rows for {selected_month}. Cluster Data will reflect TARGET (NET), LAST YEAR (NET), and GBI TARGET for {store.name}.',
        })

    except Exception as e:
        db.session.rollback()
        return jsonify({'type': 'error', 'message': str(e)}), 500 
  
# ================================
# Stores Targets Section End
# ================================
   
   
   
# ================================
# Supply Request Section Start
# ================================


# ================================================
# Supply Items - List

@api_handles.route('/supply_items', methods=['GET', 'POST'])
@login_required
def api_supply_items():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'type': 'error', 'message': 'Access denied.'}), 403

    try:
        page = int(request.form.get('page') or request.args.get('page') or 1)
    except (ValueError, TypeError):
        page = 1

    category = (request.form.get('category') or request.args.get('category') or '').strip()
    search   = (request.form.get('search')   or request.args.get('search')   or '').strip()
    per_page = post_per_page

    if category == 'all':
        category = None

    query = SupplyItem.query

    if category:
        query = query.filter(SupplyItem.category == category)

    if search:
        pattern = f'%{search}%'
        query = query.filter(
            or_(
                SupplyItem.item_name.ilike(pattern),
                SupplyItem.category.ilike(pattern),
            )
        )

    # -- Sorting ----------------------------------------------
    sortby = (request.form.get('sort') or request.args.get('sort') or '').strip()
    order  = (request.form.get('order_by') or request.args.get('order_by') or 'asc').lower()
    sortable_columns = {
        'item_name':       SupplyItem.item_name,
        'category':        SupplyItem.category,
        'available_stock': SupplyItem.available_stock,
    }
    if sortby in sortable_columns:
        sort_col = sortable_columns[sortby]
        query = query.order_by(desc(sort_col) if order == 'desc' else asc(sort_col))
    else:
        query = query.order_by(SupplyItem.category.asc(), SupplyItem.item_name.asc())

    # -- Pagination -------------------------------------------
    paginated = query.paginate(page=page, per_page=per_page, error_out=False)

    categories = [
        c[0] for c in
        db.session.query(SupplyItem.category).distinct().order_by(SupplyItem.category.asc()).all()
    ]

    data = []
    for item in paginated.items:
        data.append({
            'id':              item.id,
            'item_name':       item.item_name,
            'category':        item.category,
            'available_stock': item.available_stock,
        })

    return jsonify({
        'type': 'success',
        'data': data,
        'pagination_data': {
            'current_page':  paginated.page,
            'total_pages':   paginated.pages,
            'total_results': paginated.total,
        },
        'categories': categories,
    })


@api_handles.route('/supply_items/import', methods=['POST'])
@login_required
def api_import_supply_items():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'type': 'error', 'message': 'Access denied.'}), 403

    upload = request.files.get('file')
    if not upload or not upload.filename:
        return jsonify({'type': 'error', 'message': 'Choose an Excel file to import.'}), 400
    if not upload.filename.lower().endswith(('.xlsx', '.xlsm')):
        return jsonify({'type': 'error', 'message': 'Upload an .xlsx or .xlsm Excel file.'}), 400

    try:
        from openpyxl import load_workbook

        workbook = load_workbook(upload, read_only=True, data_only=True)
        def normalize_header(value):
            return re.sub(r'[^a-z0-9]+', '', str(value or '').strip().lower())

        aliases = {
            'category': ('category', 'itemcategory'),
            'item_name': ('item', 'itemname', 'name', 'supplyitem', 'supplyitemname'),
            'available_stock': ('availablestock', 'availablestocks', 'stock', 'quantity', 'qty', 'onhand'),
        }

        def map_columns(headers):
            header_map = {normalize_header(value): index for index, value in enumerate(headers or ())}
            return {
                field: next((header_map[key] for key in accepted if key in header_map), None)
                for field, accepted in aliases.items()
            }

        preferred_sheets = []
        if 'Inventory' in workbook.sheetnames:
            preferred_sheets.append(workbook['Inventory'])
        if workbook.active not in preferred_sheets:
            preferred_sheets.append(workbook.active)
        preferred_sheets.extend(sheet for sheet in workbook.worksheets if sheet not in preferred_sheets)

        sheet = None
        columns = None
        rows = None
        for candidate in preferred_sheets:
            candidate_rows = candidate.iter_rows(values_only=True)
            candidate_headers = next(candidate_rows, None)
            candidate_columns = map_columns(candidate_headers)
            if candidate_columns['category'] is not None and candidate_columns['item_name'] is not None and candidate_columns['available_stock'] is not None:
                sheet = candidate
                columns = candidate_columns
                rows = candidate_rows
                break

        if sheet is None:
            workbook.close()
            return jsonify({
                'type': 'error',
                'message': 'No sheet found with Category, Item Name, and Available Stock/Available Stocks columns.',
            }), 400

        imported_rows = []
        errors = []
        for row_number, row in enumerate(rows, start=2):
            if not row or not any(value is not None and str(value).strip() for value in row):
                continue

            def cell(field):
                index = columns[field]
                return row[index] if index < len(row) else None

            category = str(cell('category') or '').strip()
            item_name = str(cell('item_name') or '').strip()
            stock_value = cell('available_stock')
            if not category or not item_name or stock_value is None or str(stock_value).strip() == '':
                errors.append(f'Row {row_number}: Category, Item Name, and Available Stock are required.')
                continue
            try:
                numeric_stock = float(stock_value)
                if not numeric_stock.is_integer() or numeric_stock < 0:
                    raise ValueError
                available_stock = int(numeric_stock)
            except (TypeError, ValueError, OverflowError):
                errors.append(f'Row {row_number}: Available Stock must be a whole number of zero or more.')
                continue
            if len(category) > 100 or len(item_name) > 255:
                errors.append(f'Row {row_number}: Category or Item Name is too long.')
                continue
            imported_rows.append((category, item_name, available_stock, row_number))

        workbook.close()
        if errors:
            return jsonify({'type': 'error', 'message': 'Import cancelled. ' + ' '.join(errors[:5])}), 400
        if not imported_rows:
            return jsonify({'type': 'error', 'message': 'No supply item rows were found in the Excel sheet.'}), 400

        created_count = 0
        updated_count = 0
        for category, item_name, available_stock, _row_number in imported_rows:
            item = SupplyItem.query.filter(
                SupplyItem.category == category,
                SupplyItem.item_name == item_name,
            ).first()
            if item:
                item.available_stock = available_stock
                updated_count += 1
            else:
                db.session.add(SupplyItem(
                    category=category,
                    item_name=item_name,
                    available_stock=available_stock,
                ))
                created_count += 1

        db.session.commit()
        return jsonify({
            'type': 'success',
            'message': f'Import complete: {created_count} added, {updated_count} updated.',
            'created': created_count,
            'updated': updated_count,
        })
    except Exception:
        db.session.rollback()
        return jsonify({'type': 'error', 'message': 'Could not read or import this Excel file.'}), 400
   

# ================================================
# Supply Item - Create

@api_handles.route('/supply_items/create', methods=['POST'])
@login_required
def api_create_supply_item():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'type': 'error', 'message': 'Access denied.'}), 403

    data = request.get_json() or {}
    category  = str(data.get('category')  or '').strip()[:100]
    item_name = str(data.get('item_name') or '').strip()[:255]
    try:
        available_stock = max(0, int(data.get('available_stock') or 0))
    except (TypeError, ValueError):
        available_stock = 0

    if not category or not item_name:
        return jsonify({'type': 'error', 'message': 'Category and item name are required.'})

    existing = SupplyItem.query.filter(
        SupplyItem.category  == category,
        SupplyItem.item_name == item_name,
    ).first()
    if existing:
        return jsonify({'type': 'error', 'message': 'An item with this name already exists in this category.'})

    item = SupplyItem(category=category, item_name=item_name, available_stock=available_stock)
    db.session.add(item)
    try:
        db.session.flush()
        log_audit_event(
            action='admin.supply_item.create',
            entity_type='SupplyItem',
            entity_id=item.id,
            reason=f'Admin created supply item {item_name}',
            details={'category': category, 'item_name': item_name, 'available_stock': available_stock},
        )
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'type': 'error', 'message': 'Failed to create item.'})

    return jsonify({'type': 'success', 'message': f'Supply item "{item_name}" created.', 'id': item.id})


# ================================================
# Supply Item - Update

@api_handles.route('/supply_items/<int:item_id>/update', methods=['POST'])
@login_required
def api_update_supply_item(item_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'type': 'error', 'message': 'Access denied.'}), 403

    item = SupplyItem.query.get_or_404(item_id)
    data = request.get_json() or {}
    category  = str(data.get('category')  or '').strip()[:100]
    item_name = str(data.get('item_name') or '').strip()[:255]
    try:
        available_stock = max(0, int(data.get('available_stock') or 0))
    except (TypeError, ValueError):
        available_stock = 0

    if not category or not item_name:
        return jsonify({'type': 'error', 'message': 'Category and item name are required.'}), 400

    duplicate = SupplyItem.query.filter(
        SupplyItem.category  == category,
        SupplyItem.item_name == item_name,
        SupplyItem.id        != item.id,
    ).first()
    if duplicate:
        return jsonify({'type': 'error', 'message': 'An item with this name already exists in this category.'}), 400

    old_stock      = item.available_stock
    item.category  = category
    item.item_name = item_name
    item.available_stock = available_stock

    try:
        log_audit_event(
            action='admin.supply_item.update',
            entity_type='SupplyItem',
            entity_id=item.id,
            reason=f'Admin updated supply item {item_name}',
            details={
                'category':  category,
                'item_name': item_name,
                'old_stock': old_stock,
                'new_stock': available_stock,
            },
        )
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'type': 'error', 'message': 'Failed to update item.'}), 500

    return jsonify({'type': 'success', 'message': f'Supply item "{item_name}" updated.'})



# ================================================
# Supply Item - Delete
@api_handles.route('/supply_items/<int:item_id>/delete', methods=['POST'])
@login_required
def api_delete_supply_item(item_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'type': 'error', 'message': 'Access denied.'}), 403

    item = SupplyItem.query.get_or_404(item_id)
    item_name = item.item_name
    category  = item.category

    try:
        SupplyRequestItem.query.filter_by(supply_item_id=item.id).update({'supply_item_id': None})
        log_audit_event(
            action='admin.supply_item.delete',
            entity_type='SupplyItem',
            entity_id=item.id,
            reason=f'Admin deleted supply item {item_name}',
            details={'category': category, 'item_name': item_name},
        )
        db.session.delete(item)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'type': 'error', 'message': 'Failed to delete item.'}), 500

    return jsonify({'type': 'success', 'message': f'Supply item "{item_name}" deleted.'})



# ================================================
# Supply Requests - List

@api_handles.route('/supply_requests', methods=['GET', 'POST'])
@login_required
def api_supply_requests():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'type': 'error', 'message': 'Access denied.'}), 403

    try:
        page = int(request.form.get('page') or request.args.get('page') or 1)
    except (ValueError, TypeError):
        page = 1

    status  = (request.form.get('status') or request.args.get('status') or '').strip()
    search  = (request.form.get('search') or request.args.get('search') or '').strip()
    per_page = post_per_page

    query = SupplyRequest.query.options(
        selectinload(SupplyRequest.items),
        selectinload(SupplyRequest.requester),
        selectinload(SupplyRequest.approver),
        selectinload(SupplyRequest.rejecter),
    )

    if status in ('Pending', 'Approved', 'Rejected'):
        query = query.filter(SupplyRequest.status == status)

    if search:
        pattern = f'%{search}%'
        query = query.filter(
            or_(
                SupplyRequest.request_no.ilike(pattern),
                SupplyRequest.store_name.ilike(pattern),
            )
        )

    # -- Sorting ----------------------------------------------
    sortby = (request.form.get('sort') or request.args.get('sort') or '').strip()
    order  = (request.form.get('order_by') or request.args.get('order_by') or 'desc').lower()
    sortable_columns = {
        'request_no': SupplyRequest.request_no,
        'store_name': SupplyRequest.store_name,
        'status':     SupplyRequest.status,
        'created_at': SupplyRequest.created_at,
    }
    if sortby in sortable_columns:
        sort_col = sortable_columns[sortby]
        query = query.order_by(desc(sort_col) if order == 'desc' else asc(sort_col))
    else:
        query = query.order_by(SupplyRequest.created_at.desc(), SupplyRequest.id.desc())

    # -- Pagination -------------------------------------------
    paginated     = query.paginate(page=page, per_page=per_page, error_out=False)
    pending_count = SupplyRequest.query.filter_by(status='Pending').count()

    def fmt_dt(dt):
        return dt.strftime('%b %d, %Y %I:%M %p') if dt else None

    data = []
    for req in paginated.items:
        data.append({
            'id':           req.id,
            'request_no':   req.request_no,
            'created_at':   fmt_dt(req.created_at),
            'store_name':   req.store_name or (req.store.name if req.store else None),
            'request_type': req.request_type,
            'requester':    req.requester.username if req.requester else None,
            'remarks':      req.remarks,
            'status':       req.status,
            'approver':     req.approver.username if req.approver else None,
            'approved_at':  fmt_dt(req.approved_at),
            'rejecter':     req.rejecter.username if req.rejecter else None,
            'rejected_at':  fmt_dt(req.rejected_at),
            'item_count':   len(req.items),
            'items': [
                {
                    'item_name': line.item_name,
                    'category':  line.category,
                    'quantity':  line.quantity,
                }
                for line in req.items
            ],
        })

    return jsonify({
        'type':          'success',
        'data':          data,
        'pending_count': pending_count,
        'pagination_data': {
            'current_page':  paginated.page,
            'total_pages':   paginated.pages,
            'total_results': paginated.total,
        },
    })


# ================================================
# Supply Request - Approve

@api_handles.route('/supply_requests/<int:request_id>/approve', methods=['POST'])
@login_required
def api_approve_supply_request(request_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'type': 'error', 'message': 'Access denied.'})

    supply_request = SupplyRequest.query.options(selectinload(SupplyRequest.items)).get_or_404(request_id)
    if supply_request.status != 'Pending':
        return jsonify({'type': 'error', 'message': f'This request is already {supply_request.status.lower()}.'})

    insufficient = []
    for line in supply_request.items:
        if not line.supply_item_id:
            continue
        item = SupplyItem.query.get(line.supply_item_id)
        if item and item.available_stock < line.quantity:
            insufficient.append({
                'item_name': line.item_name,
                'requested': line.quantity,
                'available': item.available_stock,
            })

    if insufficient:
        return jsonify({
            'type':               'error',
            'message':            'Insufficient stock. Update the supply item stock first.',
            'insufficient_items': insufficient,
        })

    try:
        for line in supply_request.items:
            if line.supply_item_id:
                item = SupplyItem.query.get(line.supply_item_id)
                if item:
                    item.available_stock = max(0, item.available_stock - line.quantity)

        supply_request.status      = 'Approved'
        supply_request.approved_by = current_user.id
        supply_request.approved_at = func.now()

        log_audit_event(
            action='admin.supply_request.approve',
            entity_type='SupplyRequest',
            entity_id=supply_request.id,
            reason=f'Admin approved supply request {supply_request.request_no}',
            details={
                'request_no': supply_request.request_no,
                'store_id':   supply_request.store_id,
                'store_name': supply_request.store_name,
                'items':      len(supply_request.items),
            },
        )
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'type': 'error', 'message': f'Failed to approve request: {str(e)}'}), 500

    return jsonify({'type': 'success', 'message': f'Supply request {supply_request.request_no} approved. Stock updated.'})


# ================================================
# Supply Request - Reject

@api_handles.route('/supply_requests/<int:request_id>/reject', methods=['POST'])
@login_required
def api_reject_supply_request(request_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'type': 'error', 'message': 'Access denied.'}), 403

    supply_request = SupplyRequest.query.get_or_404(request_id)
    if supply_request.status != 'Pending':
        return jsonify({'type': 'error', 'message': f'This request is already {supply_request.status.lower()}.'}), 400

    try:
        supply_request.status      = 'Rejected'
        supply_request.rejected_by = current_user.id
        supply_request.rejected_at = func.now()

        log_audit_event(
            action='admin.supply_request.reject',
            entity_type='SupplyRequest',
            entity_id=supply_request.id,
            reason=f'Admin rejected supply request {supply_request.request_no}',
            details={
                'request_no': supply_request.request_no,
                'store_id':   supply_request.store_id,
                'store_name': supply_request.store_name,
            },
        )
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'type': 'error', 'message': f'Failed to reject request: {str(e)}'}), 500

    return jsonify({'type': 'success', 'message': f'Supply request {supply_request.request_no} rejected.'})


# ================================================
# Supply Request - Delete

@api_handles.route('/supply_requests/<int:request_id>/delete', methods=['POST'])
@login_required
def api_delete_supply_request(request_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'type': 'error', 'message': 'Access denied.'}), 403

    supply_request = SupplyRequest.query.get_or_404(request_id)
    request_no     = supply_request.request_no

    try:
        log_audit_event(
            action='admin.supply_request.delete',
            entity_type='SupplyRequest',
            entity_id=supply_request.id,
            reason=f'Admin deleted supply request {request_no}',
            details={
                'request_no': request_no,
                'store_id':   supply_request.store_id,
                'store_name': supply_request.store_name,
                'status':     supply_request.status,
            },
        )
        db.session.delete(supply_request)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'type': 'error', 'message': f'Failed to delete request: {str(e)}'}), 500

    return jsonify({'type': 'success', 'message': f'Supply request {request_no} deleted.'})
   
   
# ================================
# Supply Request Section End
# ================================
    
    
# ================================
# System Analyzer Section Start
# ================================


@api_handles.route('/system_analyzer', methods=['GET'])
@login_required
def get_system_analyzer_data():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'type': 'error', 'message': 'Access denied.'}), 403

    today = datetime.today().date()
    default_start = today.replace(day=1)
    start_date_raw = (request.args.get('start_date') or '').strip()
    end_date_raw = (request.args.get('end_date') or '').strip()

    def _parse_iso_date(raw_value, fallback):
        if not raw_value:
            return fallback
        try:
            return datetime.strptime(raw_value, '%Y-%m-%d').date()
        except (TypeError, ValueError):
            return fallback

    start_date = _parse_iso_date(start_date_raw, default_start)
    end_date = _parse_iso_date(end_date_raw, today)
    if start_date > end_date:
        start_date, end_date = end_date, start_date

    master_products = ProductMaster.query.with_entities(ProductMaster.code, ProductMaster.description).all()
    master_descriptions = [(description,) for _, description in master_products]
    normalized_master_codes = {
        re.sub(r'[^a-z0-9]', '', str(code).strip().lower())
        for code, _ in master_products
        if str(code or '').strip()
    }
    normalized_master_names = {
        _normalize_product_text(description)
        for (description,) in master_descriptions
        if _normalize_product_text(description)
    }
    master_name_options = sorted({
        (description or '').strip()
        for (description,) in master_descriptions
        if (description or '').strip()
    })

    master_match_names = set()
    for master_name in normalized_master_names:
        master_match_names.update(_build_name_variants(master_name))
    master_match_names_list = list(master_match_names)
    match_result_cache = {}
    alias_lookup = _get_product_alias_lookup()

    def _extract_product_code(product_text):
        text_value = str(product_text or '').strip()
        if not text_value:
            return ''
        compact_value = re.sub(r'[^a-z0-9]', '', text_value.lower())
        if compact_value in normalized_master_codes:
            return compact_value
        leading_code = re.match(r'^\s*([a-z0-9][a-z0-9._-]{2,})\b', text_value, re.IGNORECASE)
        if leading_code and re.search(r'\d', leading_code.group(1)):
            candidate = re.sub(r'[^a-z0-9]', '', leading_code.group(1).lower())
            return candidate
        return ''

    def _matches_master_code(product_text):
        detected_code = _extract_product_code(product_text)
        return bool(detected_code and detected_code in normalized_master_codes)

    def _matches_master_name_exact(product_text):
        normalized_name = _normalize_product_text(product_text)
        if not normalized_name:
            return False
        return any(variant in master_match_names for variant in _build_name_variants(normalized_name))

    pos_rows = (
        db.session.query(
            PosSold.product_name,
            func.sum(PosSold.quantity).label('total_qty'),
            func.sum(PosSold.gross_sales).label('total_gross_sales'),
            func.sum(PosSold.net_sales).label('total_net_sales'),
            func.count(PosSold.id).label('entry_count'),
            func.count(func.distinct(DailyReport.store_id)).label('store_count'),
            func.max(DailyReport.report_date).label('latest_report_date'),
        )
        .join(DailyReport, DailyReport.id == PosSold.daily_report_id)
        .filter(
            DailyReport.report_date >= start_date,
            DailyReport.report_date <= end_date,
        )
        .group_by(PosSold.product_name)
        .all()
    )

    price_timeline_rows = (
        db.session.query(
            PosSold.product_name,
            DailyReport.report_date.label('report_date'),
            func.sum(PosSold.quantity).label('daily_qty'),
            func.sum(PosSold.gross_sales).label('daily_gross_sales'),
        )
        .join(DailyReport, DailyReport.id == PosSold.daily_report_id)
        .filter(
            DailyReport.report_date >= start_date,
            DailyReport.report_date <= end_date,
        )
        .group_by(PosSold.product_name, DailyReport.report_date)
        .order_by(DailyReport.report_date.asc())
        .all()
    )

    price_timeline_by_product = {}
    for row in price_timeline_rows:
        product_name = (row.product_name or '').strip()
        if not product_name:
            continue
        daily_qty = float(row.daily_qty or 0.0)
        if daily_qty <= 0:
            continue
        daily_gross_sales = float(row.daily_gross_sales or 0.0)
        unit_price = daily_gross_sales / daily_qty

        bucket = price_timeline_by_product.setdefault(product_name, [])
        bucket.append({
            'date': row.report_date,
            'unit_price': unit_price,
        })

    unmatched_items = []
    total_unique_pos_products = 0
    matched_unique_products = 0
    unmatched_total_qty = 0
    unmatched_total_net_sales = 0.0

    for row in pos_rows:
        product_name = (row.product_name or '').strip()
        if not product_name or _is_grand_total_product_name(product_name):
            continue

        normalized_name = _normalize_product_text(product_name)
        if not normalized_name:
            continue

        total_unique_pos_products += 1
        aliased_master_name = alias_lookup.get(normalized_name)
        canonical_name = aliased_master_name or product_name
        is_in_master = (
            bool(aliased_master_name)
            or _matches_master_code(product_name)
            or _matches_master_name_exact(canonical_name)
        )
        if is_in_master:
            matched_unique_products += 1
            continue

        total_qty = int(row.total_qty or 0)
        total_gross_sales = float(row.total_gross_sales or 0.0)
        total_net_sales = float(row.total_net_sales or 0.0)
        unmatched_total_qty += total_qty
        unmatched_total_net_sales += total_net_sales

        avg_unit_price = None
        if total_qty > 0:
            avg_unit_price = total_gross_sales / float(total_qty)

        price_change_amount = None
        price_change_percent = None
        price_points = price_timeline_by_product.get(product_name, [])
        if len(price_points) >= 2:
            start_unit_price = float(price_points[0]['unit_price'])
            end_unit_price = float(price_points[-1]['unit_price'])
            price_change_amount = end_unit_price - start_unit_price
            if start_unit_price != 0:
                price_change_percent = (price_change_amount / start_unit_price) * 100.0

        unmatched_items.append({
            'product_name': product_name,
            'product_code': _extract_product_code(product_name),
            'total_qty': total_qty,
            'total_gross_sales': total_gross_sales,
            'total_net_sales': total_net_sales,
            'avg_unit_price': avg_unit_price,
            'unit_price_change': price_change_amount,
            'unit_price_change_pct': price_change_percent,
            'entry_count': int(row.entry_count or 0),
            'store_count': int(row.store_count or 0),
            'latest_report_date': row.latest_report_date.strftime('%Y-%m-%d') if row.latest_report_date else None,
        })

    unmatched_items = sorted(
        unmatched_items,
        key=lambda item: (item.get('latest_report_date') or '', int(item.get('total_qty', 0) or 0)),
        reverse=True,
    )

    rso_rows = (
        db.session.query(
            RsoDelivery.product_name,
            func.sum(RsoDelivery.quantity).label('total_qty'),
            func.sum(func.coalesce(RsoDelivery.received_quantity, RsoDelivery.quantity)).label('total_received_qty'),
            func.count(RsoDelivery.id).label('entry_count'),
            func.count(func.distinct(RsoDelivery.store_id)).label('store_count'),
            func.max(RsoDelivery.report_date).label('latest_report_date'),
        )
        .filter(
            RsoDelivery.report_date >= start_date,
            RsoDelivery.report_date <= end_date,
        )
        .group_by(RsoDelivery.product_name)
        .all()
    )

    unmatched_rso_items = []
    total_unique_rso_products = 0
    matched_unique_rso_products = 0
    unmatched_rso_total_qty = 0
    for row in rso_rows:
        product_name = (row.product_name or '').strip()
        normalized_name = _normalize_product_text(product_name)
        if not normalized_name:
            continue
        total_unique_rso_products += 1
        aliased_master_name = alias_lookup.get(normalized_name)
        canonical_name = aliased_master_name or product_name
        is_in_master = (
            bool(aliased_master_name)
            or _matches_master_code(product_name)
            or _matches_master_name_exact(canonical_name)
        )
        if is_in_master:
            matched_unique_rso_products += 1
            continue

        total_qty = int(row.total_qty or 0)
        unmatched_rso_total_qty += total_qty
        unmatched_rso_items.append({
            'product_name': product_name,
            'product_code': _extract_product_code(product_name),
            'total_qty': total_qty,
            'total_received_qty': int(row.total_received_qty or 0),
            'entry_count': int(row.entry_count or 0),
            'store_count': int(row.store_count or 0),
            'latest_report_date': row.latest_report_date.strftime('%Y-%m-%d') if row.latest_report_date else None,
        })

    unmatched_rso_items.sort(
        key=lambda item: (item.get('latest_report_date') or '', int(item.get('total_qty', 0) or 0)),
        reverse=True,
    )

    pos_upload_details = {}
    unmatched_pos_names = [item['product_name'] for item in unmatched_items if item.get('product_name')]
    if unmatched_pos_names:
        pos_upload_rows = (
            db.session.query(
                PosSold.product_name,
                Store.name.label('store_name'),
                DailyReport.report_date.label('report_date'),
                func.count(PosSold.id).label('entry_count'),
                func.sum(PosSold.quantity).label('total_qty'),
                func.sum(PosSold.net_sales).label('total_net_sales'),
                func.max(PosSold.uploaded_at).label('latest_uploaded_at'),
                func.max(User.username).label('uploaded_by'),
            )
            .select_from(PosSold)
            .join(DailyReport, DailyReport.id == PosSold.daily_report_id)
            .join(Store, Store.id == DailyReport.store_id)
            .outerjoin(User, User.id == DailyReport.submitted_by)
            .filter(
                DailyReport.report_date >= start_date,
                DailyReport.report_date <= end_date,
                PosSold.product_name.in_(unmatched_pos_names),
            )
            .group_by(PosSold.product_name, Store.id, Store.name, DailyReport.report_date)
            .order_by(func.max(PosSold.uploaded_at).desc(), DailyReport.report_date.desc(), Store.name.asc())
            .all()
        )
        for row in pos_upload_rows:
            pos_upload_details.setdefault(row.product_name, []).append({
                'store_name': row.store_name or '-',
                'report_date': row.report_date.strftime('%Y-%m-%d') if row.report_date else '-',
                'entry_count': int(row.entry_count or 0),
                'total_qty': int(row.total_qty or 0),
                'total_net_sales': float(row.total_net_sales or 0.0),
                'uploaded_by': row.uploaded_by or '-',
                'latest_uploaded_at': row.latest_uploaded_at.strftime('%Y-%m-%d %H:%M') if row.latest_uploaded_at else '-',
            })

    rso_upload_details = {}
    unmatched_rso_names = [item['product_name'] for item in unmatched_rso_items if item.get('product_name')]
    if unmatched_rso_names:
        rso_upload_rows = (
            db.session.query(
                RsoDelivery.product_name,
                Store.name.label('store_name'),
                RsoDelivery.report_date.label('report_date'),
                RsoDelivery.upload_source.label('upload_source'),
                func.count(RsoDelivery.id).label('entry_count'),
                func.sum(RsoDelivery.quantity).label('total_qty'),
                func.sum(func.coalesce(RsoDelivery.received_quantity, RsoDelivery.quantity)).label('total_received_qty'),
                func.max(RsoDelivery.uploaded_at).label('latest_uploaded_at'),
                func.max(User.username).label('uploaded_by'),
            )
            .select_from(RsoDelivery)
            .join(Store, Store.id == RsoDelivery.store_id)
            .outerjoin(User, User.id == RsoDelivery.uploaded_by)
            .filter(
                RsoDelivery.report_date >= start_date,
                RsoDelivery.report_date <= end_date,
                RsoDelivery.product_name.in_(unmatched_rso_names),
            )
            .group_by(RsoDelivery.product_name, Store.id, Store.name, RsoDelivery.report_date, RsoDelivery.upload_source)
            .order_by(func.max(RsoDelivery.uploaded_at).desc(), RsoDelivery.report_date.desc(), Store.name.asc())
            .all()
        )
        for row in rso_upload_rows:
            rso_upload_details.setdefault(row.product_name, []).append({
                'store_name': row.store_name or '-',
                'report_date': row.report_date.strftime('%Y-%m-%d') if row.report_date else '-',
                'upload_source': 'Bulk Order' if row.upload_source == 'bulk' else 'Delivery RSO',
                'entry_count': int(row.entry_count or 0),
                'total_qty': int(row.total_qty or 0),
                'total_received_qty': int(row.total_received_qty or 0),
                'uploaded_by': row.uploaded_by or '-',
                'latest_uploaded_at': row.latest_uploaded_at.strftime('%Y-%m-%d %H:%M') if row.latest_uploaded_at else '-',
            })

    return jsonify({
        'type': 'success',
        'message': 'System analyzer data loaded.',
        'data': {
            'start_date': start_date.strftime('%Y-%m-%d'),
            'end_date': end_date.strftime('%Y-%m-%d'),
            'master_name_options': master_name_options,
            'unmatched_items': unmatched_items,
            'unmatched_rso_items': unmatched_rso_items,
            'pos_upload_details': pos_upload_details,
            'rso_upload_details': rso_upload_details,
            'summary': {
                'total_unique_pos_products': total_unique_pos_products,
                'matched_unique_products': matched_unique_products,
                'unmatched_unique_products': len(unmatched_items),
                'unmatched_total_qty': unmatched_total_qty,
                'unmatched_total_net_sales': unmatched_total_net_sales,
                'total_unique_rso_products': total_unique_rso_products,
                'matched_unique_rso_products': matched_unique_rso_products,
                'unmatched_unique_rso_products': len(unmatched_rso_items),
                'unmatched_rso_total_qty': unmatched_rso_total_qty,
            },
        },
    })


@api_handles.route('/system_analyzer/link_product', methods=['POST'])
@login_required
def link_system_analyzer_product():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'type': 'error', 'message': 'Access denied.'}), 403

    payload = request.get_json() or {}
    alias_name = (payload.get('alias_name') or '').strip()
    master_product_name = (payload.get('master_product_name') or '').strip()

    if not alias_name or not master_product_name:
        return jsonify({'type': 'error', 'message': 'Please provide the detected product name and master product name.'}), 400

    normalized_alias = _normalize_product_text(alias_name)
    normalized_target = _normalize_product_text(master_product_name)
    if not normalized_alias or not normalized_target:
        return jsonify({'type': 'error', 'message': 'Invalid product names for linking.'}), 400

    product_masters = ProductMaster.query.with_entities(ProductMaster.id, ProductMaster.description).all()
    best_match = None
    best_score = 0.0
    for master_id, master_description in product_masters:
        normalized_master = _normalize_product_text(master_description)
        if not normalized_master:
            continue
        if normalized_master == normalized_target:
            best_match = (master_id, master_description)
            best_score = 1.0
            break
        score = SequenceMatcher(None, normalized_target, normalized_master).ratio()
        if score > best_score:
            best_score = score
            best_match = (master_id, master_description)

    if not best_match or best_score < 0.80:
        return jsonify({'type': 'error', 'message': 'Master product not found. Please type a valid masterlist product name.'}), 400

    linked_master_id, linked_master_name = best_match
    try:
        existing_alias = ProductAlias.query.filter_by(normalized_alias=normalized_alias).first()
        if existing_alias:
            previous_master_id = existing_alias.product_master_id
            existing_alias.alias_name = alias_name
            existing_alias.product_master_id = int(linked_master_id)
            existing_alias.created_by = current_user.id
            action = 'updated'
        else:
            previous_master_id = None
            db.session.add(
                ProductAlias(
                    alias_name=alias_name,
                    normalized_alias=normalized_alias,
                    product_master_id=int(linked_master_id),
                    created_by=current_user.id,
                )
            )
            action = 'created'

        log_audit_event(
            action='admin.product_alias.link',
            entity_type='ProductAlias',
            entity_id=normalized_alias,
            reason='Linked detected product name to product masterlist.',
            details={
                'alias_name': alias_name,
                'normalized_alias': normalized_alias,
                'master_product_id': int(linked_master_id),
                'master_product_name': linked_master_name,
                'previous_master_id': previous_master_id,
                'action': action,
            },
        )
        db.session.commit()
        return jsonify({
            'type': 'success',
            'message': f'Linked "{alias_name}" to "{linked_master_name}". POS and RSO matching will now use the master product.',
            'data': {
                'alias_name': alias_name,
                'master_product_name': linked_master_name,
                'action': action,
            },
        })
    except Exception as exc:
        db.session.rollback()
        return jsonify({'type': 'error', 'message': f'Error linking product alias: {str(exc)}'}), 500



# ================================
# System Analyzer Section End
# ================================
 

# ================================
# Inv Sync Section Start
# ================================


def _serialize_update_status(status):
    
    if not status:
        return None
    latest_date = status.get('latest_date')
    return {
        'is_up_to_date': status.get('is_up_to_date', False),
        'latest_date': latest_date.strftime('%b %d, %Y') if latest_date else None,
        'missing_count': status.get('missing_count', 0),
        'missing_dates': [
            {'label': d.get('label') if isinstance(d, dict) else str(d)}
            for d in (status.get('missing_dates') or [])
        ],
        'missing_ranges': [
            {'label': r.get('label') if isinstance(r, dict) else str(r)}
            for r in (status.get('missing_ranges') or [])
        ],
    }
    


def _build_admin_invensync_update_status(store_id, month_start, cutoff_date):
    if not store_id or not month_start or not cutoff_date or cutoff_date < month_start:
        return {
            key: {
                'is_up_to_date': False,
                'missing_dates': [],
                'missing_ranges': [],
                'missing_count': 0,
                'latest_date': None,
            }
            for key in ('inventory', 'pos_sold', 'delivery')
        }

    today = date.today()
    previous_day_cutoff = min(cutoff_date, today - timedelta(days=1))
    finalized_dates = {
        row.inventory_date for row in DailyEndingInventory.query.filter(
            DailyEndingInventory.store_id == store_id,
            DailyEndingInventory.inventory_date >= month_start,
            DailyEndingInventory.inventory_date <= cutoff_date,
            DailyEndingInventory.is_finalized.is_(True),
        ).with_entities(DailyEndingInventory.inventory_date).all()
        if row.inventory_date
    }

    pos_sold_dates = set()
    delivery_dates = set()
    if previous_day_cutoff >= month_start:
        pos_sold_dates = {
            row.report_date for row in (
                db.session.query(DailyReport.report_date)
                .join(PosSold, PosSold.daily_report_id == DailyReport.id)
                .filter(
                    DailyReport.store_id == store_id,
                    DailyReport.report_date >= month_start,
                    DailyReport.report_date <= previous_day_cutoff,
                )
                .distinct()
                .all()
            )
            if row.report_date
        }
        staged_pos_dates = {
            row.report_date for row in PosSoldStaging.query.filter(
                PosSoldStaging.store_id == store_id,
                PosSoldStaging.report_date >= month_start,
                PosSoldStaging.report_date <= previous_day_cutoff,
            ).with_entities(PosSoldStaging.report_date).distinct().all()
            if row.report_date
        }
        pos_sold_dates |= staged_pos_dates
        inv_item_pos_dates = {
            row.inventory_date for row in (
                db.session.query(DailyEndingInventory.inventory_date)
                .join(DailyEndingInventoryItem, DailyEndingInventoryItem.inventory_id == DailyEndingInventory.id)
                .filter(
                    DailyEndingInventory.store_id == store_id,
                    DailyEndingInventory.inventory_date >= month_start,
                    DailyEndingInventory.inventory_date <= previous_day_cutoff,
                    func.coalesce(DailyEndingInventoryItem.quantity_sold, 0) > 0,
                )
                .distinct()
                .all()
            )
            if row.inventory_date
        }
        pos_sold_dates |= inv_item_pos_dates
        delivery_dates = {
            row.report_date for row in (
                db.session.query(RsoDelivery.report_date)
                .filter(
                    RsoDelivery.store_id == store_id,
                    RsoDelivery.report_date >= month_start,
                    RsoDelivery.report_date <= previous_day_cutoff,
                )
                .distinct()
                .all()
            )
            if row.report_date
        }

    inventory_status = _build_single_update_status(finalized_dates, today, month_start, cutoff_date, 'inventory')
    pos_sold_status = _build_single_update_status(pos_sold_dates, today, month_start, previous_day_cutoff, 'pos_sold')
    delivery_status = _build_single_update_status(delivery_dates, today, month_start, previous_day_cutoff, 'delivery')
    return {
        'inventory': inventory_status,
        'pos_sold': pos_sold_status,
        'delivery': delivery_status,
    }




def _build_admin_invensync_update_status_v2(store_id, month_start, cutoff_date):
    if not store_id or not month_start or not cutoff_date or cutoff_date < month_start:
        return {
            key: {
                'is_up_to_date': False,
                'missing_dates': [],
                'missing_ranges': [],
                'missing_count': 0,
                'latest_date': None,
            }
            for key in ('inventory', 'pos_sold', 'delivery')
        }

    today = date.today()
    previous_day_cutoff = min(cutoff_date, today - timedelta(days=1))

    
    finalized_dates = {
        row[0] for row in db.session.query(DailyEndingInventory.inventory_date)
        .filter(
            DailyEndingInventory.store_id == store_id,
            DailyEndingInventory.inventory_date >= month_start,
            DailyEndingInventory.inventory_date <= cutoff_date,
            DailyEndingInventory.is_finalized.is_(True),
        ).all()
        if row[0]
    }

    pos_sold_dates = set()
    delivery_dates = set()

    if previous_day_cutoff >= month_start:
        
        q_daily_report = (
            db.session.query(DailyReport.report_date)
            .join(PosSold, PosSold.daily_report_id == DailyReport.id)
            .filter(
                DailyReport.store_id == store_id,
                DailyReport.report_date >= month_start,
                DailyReport.report_date <= previous_day_cutoff,
            )
        )
        
        q_staging = (
            db.session.query(PosSoldStaging.report_date)
            .filter(
                PosSoldStaging.store_id == store_id,
                PosSoldStaging.report_date >= month_start,
                PosSoldStaging.report_date <= previous_day_cutoff,
            )
        )
        
        q_inventory = (
            db.session.query(DailyEndingInventory.inventory_date)
            .join(DailyEndingInventoryItem, DailyEndingInventoryItem.inventory_id == DailyEndingInventory.id)
            .filter(
                DailyEndingInventory.store_id == store_id,
                DailyEndingInventory.inventory_date >= month_start,
                DailyEndingInventory.inventory_date <= previous_day_cutoff,
                func.coalesce(DailyEndingInventoryItem.quantity_sold, 0) > 0,
            )
        )
        
        # A SQL UNION inherently filters out duplicates, replacing distinct() and Python's |= operator
        pos_sold_dates = {
            row[0] for row in q_daily_report.union(q_staging).union(q_inventory).all() 
            if row[0]
        }

        
        delivery_dates = {
            row[0] for row in db.session.query(RsoDelivery.report_date)
            .filter(
                RsoDelivery.store_id == store_id,
                RsoDelivery.report_date >= month_start,
                RsoDelivery.report_date <= previous_day_cutoff,
            ).all()
            if row[0]
        }

    return {
        'inventory': _build_single_update_status(finalized_dates, today, month_start, cutoff_date, 'inventory'),
        'pos_sold': _build_single_update_status(pos_sold_dates, today, month_start, previous_day_cutoff, 'pos_sold'),
        'delivery': _build_single_update_status(delivery_dates, today, month_start, previous_day_cutoff, 'delivery'),
    }
    
    
    

def _build_single_update_status(dates_set, today, month_start, cutoff_date, label):
    missing_date_values = []
    missing_dates = []
    cursor = month_start
    while cursor <= cutoff_date:
        if cursor == today:
            cursor += timedelta(days=1)
            continue
        if cursor not in dates_set:
            missing_date_values.append(cursor)
            missing_dates.append({
                'iso': cursor.strftime('%Y-%m-%d'),
                'label': cursor.strftime('%b %d, %Y'),
            })
        cursor += timedelta(days=1)

    def format_missing_range(start, end):
        if start == end:
            return f"{start.strftime('%b')} {start.day}, {start.year}"
        if start.year == end.year and start.month == end.month:
            return f"{start.strftime('%b')} {start.day}-{end.day}, {start.year}"
        if start.year == end.year:
            return f"{start.strftime('%b')} {start.day} - {end.strftime('%b')} {end.day}, {start.year}"
        return f"{start.strftime('%b')} {start.day}, {start.year} - {end.strftime('%b')} {end.day}, {end.year}"

    missing_ranges = []
    if missing_date_values:
        range_start = missing_date_values[0]
        previous = missing_date_values[0]
        for missing_date in missing_date_values[1:]:
            if missing_date == previous + timedelta(days=1):
                previous = missing_date
                continue
            missing_ranges.append({
                'start': range_start.strftime('%Y-%m-%d'),
                'end': previous.strftime('%Y-%m-%d'),
                'label': format_missing_range(range_start, previous),
            })
            range_start = missing_date
            previous = missing_date
        missing_ranges.append({
            'start': range_start.strftime('%Y-%m-%d'),
            'end': previous.strftime('%Y-%m-%d'),
            'label': format_missing_range(range_start, previous),
        })

    latest_date = max(dates_set) if dates_set else None
    return {
        'is_up_to_date': len(missing_dates) == 0,
        'missing_dates': missing_dates,
        'missing_ranges': missing_ranges,
        'missing_count': len(missing_dates),
        'latest_date': latest_date,
    }



def _get_global_invensync_config():
    config = GlobalInvenSyncConfig.query.first()
    if not config:
        default_data = {
            'hidden_rows': [],
            'hidden_columns': [],
            'hidden_cells': [],
            'locked_rows': [],
            'locked_columns': [],
            'locked_cells': [],
            'editable_columns': [],
            'force_beginning_store_ids': [],
            'store_configs': {},
            'admin_unlocks': {},
        }
        config = GlobalInvenSyncConfig(config_data=json.dumps(default_data))
        db.session.add(config)
        db.session.commit()

    try:
        config_data = json.loads(config.config_data or '{}')
    except ValueError:
        config_data = {
            'hidden_rows': [],
            'hidden_columns': [],
            'hidden_cells': [],
            'locked_rows': [],
            'locked_columns': [],
            'locked_cells': [],
            'editable_columns': [],
            'force_beginning_store_ids': [],
            'store_configs': {},
            'admin_unlocks': {},
        }

    if not isinstance(config_data.get('store_configs'), dict):
        config_data['store_configs'] = {}
    if not isinstance(config_data.get('admin_unlocks'), dict):
        config_data['admin_unlocks'] = {}

    from .views import _seed_forecast_invensync_defaults, _apply_expired_store_invensync_auto_relocks
    _seed_forecast_invensync_defaults(config, config_data)
    _apply_expired_store_invensync_auto_relocks(config, config_data)
    return config, config_data

def _build_admin_invensync_update_status_bulk(store_ids, month_start, cutoff_date):
    """Processes multiple stores in exactly 3 database queries total."""
    if not store_ids or not month_start or not cutoff_date or cutoff_date < month_start:
        return {}

    today = date.today()
    previous_day_cutoff = min(cutoff_date, today - timedelta(days=1))

    # Initialize result dictionaries
    finalized_dates_by_store = defaultdict(set)
    pos_sold_dates_by_store = defaultdict(set)
    delivery_dates_by_store = defaultdict(set)

    # 1. Bulk Finalized Inventory Dates
    finalized_rows = db.session.query(
        DailyEndingInventory.store_id, DailyEndingInventory.inventory_date
    ).filter(
        DailyEndingInventory.store_id.in_(store_ids),
        DailyEndingInventory.inventory_date >= month_start,
        DailyEndingInventory.inventory_date <= cutoff_date,
        DailyEndingInventory.is_finalized.is_(True),
    ).all()
    
    for store_id, inv_date in finalized_rows:
        if inv_date:
            finalized_dates_by_store[store_id].add(inv_date)

    if previous_day_cutoff >= month_start:
        # 2. Bulk POS Sold Dates (EXISTS + UNION avoids scanning duplicate item rows)
        q_daily_report = db.session.query(DailyReport.store_id, DailyReport.report_date)\
            .filter(
                DailyReport.store_id.in_(store_ids),
                DailyReport.report_date.between(month_start, previous_day_cutoff),
                db.session.query(PosSold.id).filter(PosSold.daily_report_id == DailyReport.id).exists(),
            )
            
        q_staging = db.session.query(PosSoldStaging.store_id, PosSoldStaging.report_date)\
            .filter(PosSoldStaging.store_id.in_(store_ids), PosSoldStaging.report_date.between(month_start, previous_day_cutoff))\
            .distinct()
            
        q_inventory = db.session.query(DailyEndingInventory.store_id, DailyEndingInventory.inventory_date)\
            .filter(
                DailyEndingInventory.store_id.in_(store_ids),
                DailyEndingInventory.inventory_date.between(month_start, previous_day_cutoff),
                db.session.query(DailyEndingInventoryItem.id).filter(
                    DailyEndingInventoryItem.inventory_id == DailyEndingInventory.id,
                    func.coalesce(DailyEndingInventoryItem.quantity_sold, 0) > 0,
                ).exists(),
            )
            
        pos_rows = q_daily_report.union(q_staging).union(q_inventory).all()
        for store_id, rep_date in pos_rows:
            if rep_date:
                pos_sold_dates_by_store[store_id].add(rep_date)

        # 3. Bulk Delivery Dates
        delivery_rows = db.session.query(RsoDelivery.store_id, RsoDelivery.report_date)\
            .filter(
                RsoDelivery.store_id.in_(store_ids),
                RsoDelivery.report_date.between(month_start, previous_day_cutoff)
            ).distinct().all()
            
        for store_id, rep_date in delivery_rows:
            if rep_date:
                delivery_dates_by_store[store_id].add(rep_date)

    # Build final payload per store
    results = {}
    for store_id in store_ids:
        results[store_id] = {
            'inventory': _build_single_update_status(finalized_dates_by_store.get(store_id, set()), today, month_start, cutoff_date, 'inventory'),
            'pos_sold': _build_single_update_status(pos_sold_dates_by_store.get(store_id, set()), today, month_start, previous_day_cutoff, 'pos_sold'),
            'delivery': _build_single_update_status(delivery_dates_by_store.get(store_id, set()), today, month_start, previous_day_cutoff, 'delivery'),
        }

    return results
    
    

@api_handles.route('/get_invensync_data', methods=['GET','POST'])
@login_required
def get_invensync_data():

    role = (current_user.role or '').strip()
    if role not in ('Superadmin', 'Admin', 'General Manager', 'Auditor', 'Area Manager', 'Operations Manager', 'Cluster Manager'):
        return {'type': 'error', 'message': 'Access denied.'}

    from .views import (
        _apply_store_scope_filter,
        _get_area_manager_cluster_ids,
        _get_invensync_data_state,
        _get_latest_meaningful_invensync_by_store_v2,
        _get_user_presence_states,
    )

    try:
        selected_date = date.today()
        update_cutoff_date = selected_date - timedelta(days=1)
        month_start = selected_date.replace(day=1)

        cluster_id = request.args.get('cluster_id', type=int) or request.form.get('cluster_id', type=int)
        if role == 'Cluster Manager':
            managed_cluster = Cluster.query.filter_by(manager_id=current_user.id).first()
            if not managed_cluster:
                return {'type': 'error', 'message': 'You are not assigned to any cluster yet.'}
            stores = Store.query.filter_by(cluster_id=managed_cluster.id).order_by(Store.name.asc()).all()
        elif cluster_id:
            if role == 'Area Manager':
                allowed_cids = _get_area_manager_cluster_ids(current_user) or set()
                if cluster_id not in allowed_cids:
                    return {'type': 'error', 'message': 'Access denied.'}
            stores = Store.query.filter_by(cluster_id=cluster_id).order_by(Store.name.asc()).all()
        elif role == 'Area Manager':
            allowed_cids = _get_area_manager_cluster_ids(current_user) or set()
            stores = Store.query.filter(Store.cluster_id.in_(list(allowed_cids))).order_by(Store.name.asc()).all() if allowed_cids else []
        else:
            stores = Store.query.order_by(Store.name.asc()).all()
        stores = _apply_store_scope_filter(stores, request)

        inventory_by_store = _get_latest_meaningful_invensync_by_store_v2(
            [store.id for store in stores]
        )
        manager_presence = _get_user_presence_states(store.manager_id for store in stores)
        
        store_ids = [store.id for store in stores]

        bulk_update_statuses = _build_admin_invensync_update_status_bulk(
            store_ids, 
            month_start, 
            update_cutoff_date
        )

        store_summaries = []
        for store in stores:
            inventory = inventory_by_store.get(store.id)
            data_state = _get_invensync_data_state(inventory)
            
            # 3. Retrieve from the pre-calculated dictionary (O(1) memory lookup, 0 DB queries)
            update_status = bulk_update_statuses.get(store.id, {})

            store_summaries.append({
                'store': {
                    'id': store.id,
                    'name': store.name,
                    'manager_id': store.manager_id,
                    'store_group': store.store_group,
                },
                'inventory': {
                    'inventory_date': inventory.inventory_date.strftime('%b %d, %Y') if inventory and inventory.inventory_date else None,
                    'inventory_date_iso': inventory.inventory_date.strftime('%Y-%m-%d') if inventory and inventory.inventory_date else None,
                } if inventory else None,
                'has_data': data_state != 'empty',
                'data_state': data_state,
                'presence_state': manager_presence.get(store.manager_id, 'offline'),
                'update_status': {
                    'inventory': _serialize_update_status(update_status.get('inventory')),
                    'pos_sold': _serialize_update_status(update_status.get('pos_sold')),
                    'delivery': _serialize_update_status(update_status.get('delivery')),
                },
            })

        is_admin_config = role in ('Superadmin', 'Admin')
        if is_admin_config:
            config, config_data = _get_global_invensync_config()
        else:
            config_data = {}

        config_fields = [
            {'value': 'beginning_qty', 'label': 'Beg'},
            {'value': 'delivery_qty', 'label': 'Delivery'},
            {'value': 'trans_in_qty', 'label': 'Trans-In'},
            {'value': 'bo_qty', 'label': 'BO'},
            {'value': 'adv_del_qty', 'label': 'Booth Sales'},
            {'value': 'starlink_sold_qty', 'label': 'Starlink Sold'},
            {'value': 'trans_out_qty', 'label': 'Trans-Out'},
            {'value': 'wastage_qty', 'label': 'Waste Qty'},
            {'value': 'wastage_amount', 'label': 'Waste Amt'},
            {'value': 'csi_qty', 'label': 'CSI'},
            {'value': 'quantity_sold', 'label': 'Sold'},
            {'value': 'ending_d5_qty', 'label': 'D+5'},
            {'value': 'ending_d4_qty', 'label': 'D+4'},
            {'value': 'ending_d3_qty', 'label': 'D+3'},
            {'value': 'total_ending_qty', 'label': 'Total EI'},
            {'value': 'total_peso_srp', 'label': 'Total Peso'},
            {'value': 'theo_ending_qty', 'label': 'THEO'},
            {'value': 'variance_qty', 'label': 'Var'},
            {'value': 'variance_peso', 'label': 'Var Peso'},
            {'value': 'remarks', 'label': 'Remarks'},
            {'value': 'pre_end_qty', 'label': 'Pre-End'},
            {'value': 'adq_qty', 'label': 'ADQ (Override)'},
            {'value': 'initial_order_qty', 'label': 'Init. Ord'},
            {'value': 'final_order_qty', 'label': 'Final Ord'},
            {'value': 'tp_peso_value', 'label': 'TP Val'},
            {'value': 'sp_peso_value', 'label': 'SP Val'},
            {'value': 'forecast_del_tom_qty', 'label': 'Del Tom'},
            {'value': 'forecast_del_tom_peso', 'label': 'Del Tom ₱'},
        ]

        return {
            'type': 'success',
            'stores': [{'id': s.id, 'name': s.name} for s in stores],
            'store_summaries': store_summaries,
            'selected_date': selected_date.strftime('%Y-%m-%d'),
            'update_cutoff_date': update_cutoff_date.strftime('%Y-%m-%d'),
            'today': date.today().strftime('%Y-%m-%d'),
            'global_invensync_config': config_data,
            'store_invensync_configs': config_data.get('store_configs', {}),
            'config_fields': config_fields,
        }
    except Exception as e:
        return {'type': 'error', 'message': str(e)} 



@api_handles.route('/update_invensync_config', methods=['POST'])
@login_required
def update_invensync_config():
    if current_user.role not in ('Superadmin', 'Admin'):
        return {'type': 'error', 'message': 'Access denied.'}

    try:
        data = request.get_json(force=True) or {}
        config, existing_data = _get_global_invensync_config()

        normalized_data = {
            'hidden_rows': [str(item).strip() for item in data.get('hidden_rows', []) if str(item).strip()],
            'hidden_columns': [str(item).strip() for item in data.get('hidden_columns', []) if str(item).strip()],
            'hidden_cells': [str(item).strip() for item in data.get('hidden_cells', []) if str(item).strip()],
            'locked_rows': [str(item).strip() for item in data.get('locked_rows', []) if str(item).strip()],
            'locked_columns': [str(item).strip() for item in data.get('locked_columns', []) if str(item).strip()],
            'locked_cells': [str(item).strip() for item in data.get('locked_cells', []) if str(item).strip()],
            'editable_columns': [str(item).strip() for item in data.get('editable_columns', []) if str(item).strip()],
            'force_beginning_store_ids': [
                int(item)
                for item in data.get('force_beginning_store_ids', existing_data.get('force_beginning_store_ids', []))
                if str(item).isdigit()
            ],
            'store_configs': existing_data.get('store_configs', {}) if isinstance(existing_data.get('store_configs'), dict) else {},
            'admin_unlocks': existing_data.get('admin_unlocks', {}) if isinstance(existing_data.get('admin_unlocks'), dict) else {},
            'forecast_defaults_seeded': True,
        }

        config.config_data = json.dumps(normalized_data)
        db.session.commit()

        return {'type': 'success', 'message': 'Global Invensync settings updated.'}
    except Exception as exc:
        db.session.rollback()
        return {'type': 'error', 'message': str(exc)}


@api_handles.route('/update_store_invensync_config', methods=['POST'])
@login_required
def update_store_invensync_config():
    if current_user.role not in ('Superadmin', 'Admin'):
        return {'type': 'error', 'message': 'Access denied.'}

    try:
        data = request.get_json(force=True) or {}
        store_id = int(data.get('store_id', 0) or 0)
        store = Store.query.get(store_id)
        if not store:
            return {'type': 'error', 'message': 'Store not found.'}

        config, config_data = _get_global_invensync_config()
        store_configs = config_data.get('store_configs', {})
        if not isinstance(store_configs, dict):
            store_configs = {}

        from .views import _build_store_invensync_config_with_auto_relock
        store_cfg, newly_scheduled = _build_store_invensync_config_with_auto_relock(
            config_data,
            store_id,
            data.get('hidden_columns', []),
            data.get('locked_columns', []),
            data.get('editable_columns', []),
        )
        store_configs[str(store_id)] = store_cfg

        config_data['store_configs'] = store_configs
        config.config_data = json.dumps(config_data)
        db.session.commit()

        msg = f'Invensync settings saved for {store.name}.'
        if newly_scheduled:
            msg += f' {len(newly_scheduled)} unlocked column(s) will auto-lock in 12 hours.'

        return {
            'type': 'success',
            'message': msg,
            'store_config': store_cfg,
            'auto_relock_columns': newly_scheduled,
        }
    except (TypeError, ValueError):
        return {'type': 'error', 'message': 'Select a valid store.'}
    except Exception as exc:
        db.session.rollback()
        return {'type': 'error', 'message': str(exc)}


@api_handles.route('/save_invensync_inventory_correction', methods=['POST'])
@login_required
def save_invensync_inventory_correction():
    """Apply explicit, cell-level corrections without changing the day's lock state."""
    if current_user.role not in ('Superadmin', 'Admin'):
        return {'type': 'error', 'message': 'Access denied.'}

    editable_fields = {
        'beginning_qty', 'delivery_qty', 'trans_in_qty', 'bo_qty',
        'adv_del_qty', 'starlink_sold_qty', 'trans_out_qty', 'wastage_qty', 'csi_qty',
        'quantity_sold', 'ending_d5_qty', 'ending_d4_qty',
        'ending_d3_qty', 'remarks',
    }
    numeric_fields = editable_fields - {'remarks'}

    try:
        data = request.get_json(force=True) or {}
        inventory_id = int(data.get('inventory_id', 0) or 0)
        inventory = DailyEndingInventory.query.get(inventory_id)
        if not inventory:
            return {'type': 'error', 'message': 'Inventory not found.'}

        changes = data.get('changes', [])
        if not isinstance(changes, list) or not changes:
            return {'type': 'error', 'message': 'No changes were submitted.'}

        changed_items = {}
        audit_changes = []
        for change in changes:
            field = str(change.get('field', '')).strip()
            if field not in editable_fields:
                return {'type': 'error', 'message': f'{field or "Unknown field"} cannot be edited.'}

            item_id = int(change.get('item_id', 0) or 0)
            item = DailyEndingInventoryItem.query.filter_by(
                id=item_id,
                inventory_id=inventory.id,
            ).first()
            if not item:
                return {'type': 'error', 'message': 'An inventory item was not found.'}

            old_value = getattr(item, field)
            if field in numeric_fields:
                raw_value = change.get('value', 0)
                new_value = int(float(raw_value)) if str(raw_value).strip() else 0
            else:
                new_value = str(change.get('value', '') or '').strip()

            if field == 'quantity_sold' and new_value in (None, 0):
                new_value = None

            setattr(item, field, new_value)
            changed_items[item.id] = item
            audit_changes.append({
                'item_id': item.id,
                'product': item.product_description,
                'field': field,
                'old': old_value,
                'new': new_value,
            })

        from .views import _recalculate_inventory_item
        for item in changed_items.values():
            _recalculate_inventory_item(item)

        # log_audit_event not available in api_handles — import separately if needed
        # log_audit_event(
        #     action='UPDATE',
        #     entity_type='InvenSync Admin Correction',
        #     entity_id=inventory.id,
        #     details={
        #         'store_id': inventory.store_id,
        #         'inventory_date': str(inventory.inventory_date),
        #         'changes': audit_changes,
        #     },
        # )
        db.session.commit()
        return {'type': 'success', 'message': f'{len(audit_changes)} inventory cell change(s) saved.'}
    except (TypeError, ValueError):
        db.session.rollback()
        return {'type': 'error', 'message': 'Enter a valid whole number.'}
    except Exception as exc:
        db.session.rollback()
        return {'type': 'error', 'message': str(exc)}


@api_handles.route('/update_invensync_unlock_scope', methods=['POST'])
@login_required
def update_invensync_unlock_scope():
    if current_user.role not in ('Superadmin', 'Admin'):
        return {'type': 'error', 'message': 'Access denied.'}

    try:
        data = request.get_json(force=True) or {}
        inventory_id = int(data.get('inventory_id', 0) or 0)
        action = str(data.get('action') or '').strip().lower()
        scope = str(data.get('scope') or '').strip().lower()
        raw_cells = data.get('cells', [])

        if action not in ('unlock', 'lock') or scope not in ('all', 'cells'):
            return {'type': 'error', 'message': 'Invalid lock action.'}

        inventory = DailyEndingInventory.query.get(inventory_id)
        if not inventory:
            return {'type': 'error', 'message': 'Inventory not found.'}

        allowed_fields = {
            'beginning_qty', 'delivery_qty', 'trans_in_qty', 'bo_qty',
            'adv_del_qty', 'starlink_sold_qty', 'trans_out_qty', 'wastage_qty', 'csi_qty',
            'quantity_sold', 'ending_d5_qty', 'ending_d4_qty',
            'ending_d3_qty', 'remarks',
        }
        valid_item_ids = {
            int(item_id)
            for item_id, in (
                db.session.query(DailyEndingInventoryItem.id)
                .filter(DailyEndingInventoryItem.inventory_id == inventory.id)
                .all()
            )
        }

        normalized_cells = []
        if isinstance(raw_cells, list):
            for cell in raw_cells:
                if not isinstance(cell, dict):
                    continue
                item_id = int(cell.get('item_id', 0) or 0)
                field = str(cell.get('field') or '').strip()
                if item_id in valid_item_ids and field in allowed_fields:
                    normalized_cells.append(f'{item_id}|{field}')

        is_admin_config = current_user.role in ('Superadmin', 'Admin')
        if is_admin_config:
            config, config_data = _get_global_invensync_config()
        else:
            config_data = {}
        admin_unlocks = config_data.get('admin_unlocks', {})
        if not isinstance(admin_unlocks, dict):
            admin_unlocks = {}
        store_key = str(inventory.store_id)
        date_key = inventory.inventory_date.isoformat()
        store_unlocks = admin_unlocks.get(store_key, {})
        if not isinstance(store_unlocks, dict):
            store_unlocks = {}
        unlock_data = store_unlocks.get(date_key, {})
        if not isinstance(unlock_data, dict):
            unlock_data = {}

        current_cells = {
            str(item).strip()
            for item in unlock_data.get('cells', [])
            if str(item).strip()
        }

        if action == 'unlock' and scope == 'all':
            unlock_data['all'] = True
            unlock_data['cells'] = []
        elif action == 'lock' and scope == 'all':
            unlock_data = {}
        elif action == 'unlock' and scope == 'cells':
            if not normalized_cells:
                return {'type': 'error', 'message': 'No valid cells selected.'}
            current_cells.update(normalized_cells)
            unlock_data['all'] = bool(unlock_data.get('all'))
            unlock_data['cells'] = sorted(current_cells)
        elif action == 'lock' and scope == 'cells':
            current_cells.difference_update(normalized_cells)
            unlock_data['all'] = bool(unlock_data.get('all'))
            unlock_data['cells'] = sorted(current_cells)

        if unlock_data.get('all') or unlock_data.get('cells'):
            unlock_data['updated_by'] = current_user.id
            unlock_data['updated_at'] = datetime.now().isoformat()
            store_unlocks[date_key] = unlock_data
            admin_unlocks[store_key] = store_unlocks
        else:
            store_unlocks.pop(date_key, None)
            if store_unlocks:
                admin_unlocks[store_key] = store_unlocks
            else:
                admin_unlocks.pop(store_key, None)

        cutoff_date = (datetime.now() - timedelta(days=30)).date()
        for s_key in list(admin_unlocks.keys()):
            s_unlocks = admin_unlocks.get(s_key, {})
            if not isinstance(s_unlocks, dict):
                continue
            for d_key in list(s_unlocks.keys()):
                try:
                    d = datetime.strptime(d_key, '%Y-%m-%d').date()
                    if d < cutoff_date:
                        del s_unlocks[d_key]
                except (ValueError, TypeError):
                    del s_unlocks[d_key]
            if s_unlocks:
                admin_unlocks[s_key] = s_unlocks
            else:
                admin_unlocks.pop(s_key, None)

        config_data['admin_unlocks'] = admin_unlocks
        config.config_data = json.dumps(config_data)
        db.session.commit()

        # log_audit_event not available in api_handles — import separately if needed
        # log_audit_event(
        #     action=f'admin.invensync.{action}_{scope}',
        #     entity_type='DailyEndingInventory',
        #     entity_id=inventory.id,
        #     details={
        #         'store_id': inventory.store_id,
        #         'inventory_date': date_key,
        #         'scope': scope,
        #         'cell_count': len(normalized_cells),
        #     },
        #     commit=True,
        # )

        message = (
            'All InvenSync cells are now unlocked for this store/date.'
            if action == 'unlock' and scope == 'all'
            else 'All InvenSync cells are now locked again for this store/date.'
            if action == 'lock' and scope == 'all'
            else f'{len(normalized_cells)} selected cell(s) {"unlocked" if action == "unlock" else "locked"} for this store/date.'
        )
        return {'type': 'success', 'message': message}
    except (TypeError, ValueError):
        return {'type': 'error', 'message': 'Invalid unlock request.'}
    except Exception as exc:
        db.session.rollback()
        return {'type': 'error', 'message': str(exc)}


@api_handles.route('/force_invensync_beginning', methods=['POST'])
@login_required
def force_invensync_beginning():
    if current_user.role not in ('Superadmin', 'Admin'):
        return {'type': 'error', 'message': 'Access denied.'}

    try:
        data = request.get_json(force=True) or {}
        store_id = int(data.get('store_id', 0) or 0)
        store = Store.query.get(store_id)
        if not store:
            return {'type': 'error', 'message': 'Store not found.'}

        is_admin_config = role in ('Superadmin', 'Admin')
        if is_admin_config:
            config, config_data = _get_global_invensync_config()
        else:
            config_data = {}
        forced_ids = {
            int(item) for item in config_data.get('force_beginning_store_ids', [])
            if str(item).isdigit()
        }
        forced_ids.add(store_id)
        config_data['force_beginning_store_ids'] = sorted(forced_ids)
        config.config_data = json.dumps(config_data)
        db.session.commit()
        return {
            'type': 'success',
            'message': f'Beginning entry enabled for {store.name}. It will turn off after Beginning is saved.',
        }
    except (TypeError, ValueError):
        return {'type': 'error', 'message': 'Select a valid store.'}
    except Exception as exc:
        db.session.rollback()
        return {'type': 'error', 'message': str(exc)}


@api_handles.route('/backfill_pos_sold', methods=['POST'])
@login_required
def backfill_pos_sold():
    if current_user.role not in ('Superadmin', 'Admin'):
        return {'type': 'error', 'message': 'Access denied.'}

    try:
        from .views import backfill_pos_sold_from_staging
        result = backfill_pos_sold_from_staging(user_id=current_user.id)
        db.session.commit()
        return {
            'type': 'success',
            'message': (
                f'Backfill complete. {result["created"]} date(s) had PosSold created from staging. '
                f'{result["skipped"]} already had PosSold or had no data. '
                f'{result["total_staging"]} total staging record(s) checked.'
            ),
        }
    except Exception as exc:
        db.session.rollback()
        return {'type': 'error', 'message': str(exc)}


@api_handles.route('/unfinalize_inventory', methods=['POST'])
@login_required
def unfinalize_inventory():
    if current_user.role not in ('Superadmin', 'Admin'):
        return {'type': 'error', 'message': 'Access denied.'}

    try:
        data = request.get_json(force=True) or {}
        inventory_id = int(data.get('inventory_id', 0) or 0)
        if not inventory_id:
            return {'type': 'error', 'message': 'Missing inventory_id.'}

        inventory = DailyEndingInventory.query.get(inventory_id)
        if not inventory:
            return {'type': 'error', 'message': 'Inventory record not found.'}
        if not inventory.is_finalized:
            return {'type': 'error', 'message': 'This inventory is not finalized.'}

        inventory.is_finalized = False
        inventory.finalized_at = None
        inventory.finalized_by = None

        is_admin_config = role in ('Superadmin', 'Admin')
        if is_admin_config:
            config, config_data = _get_global_invensync_config()
        else:
            config_data = {}
        admin_unlocks = config_data.get('admin_unlocks', {})
        store_key = str(inventory.store_id)
        date_key = inventory.inventory_date.isoformat() if hasattr(inventory.inventory_date, 'isoformat') else str(inventory.inventory_date)
        if store_key in admin_unlocks and isinstance(admin_unlocks[store_key], dict):
            admin_unlocks[store_key].pop(date_key, None)
            if not admin_unlocks[store_key]:
                del admin_unlocks[store_key]
        config.config_data = json.dumps(config_data)

        db.session.commit()
        return {
            'type': 'success',
            'message': f'Inventory for {inventory.inventory_date.strftime("%b %d, %Y")} has been unfinalized. Store can now edit and save.',
        }
    except Exception as exc:
        db.session.rollback()
        return {'type': 'error', 'message': str(exc)}


@api_handles.route('/update_store_pricing', methods=['POST'])
@login_required
def update_store_pricing():
    """Update store pricing tier (premium/non_premium)"""
    if current_user.role not in ('Superadmin', 'Admin'):
        return {'type': 'error', 'message': 'Access denied.'}

    try:
        data = request.get_json(force=True) or {}
        store_id = data.get('store_id')
        tier = data.get('tier')

        if not store_id or tier not in ('5_percent', '10_percent', '30_percent'):
            return {'type': 'error', 'message': 'Invalid data.'}

        store = Store.query.get(store_id)
        if not store:
            return {'type': 'error', 'message': 'Store not found.'}

        old_tier = store.store_group
        store.store_group = tier
        db.session.commit()

        try:
            from .views import log_audit_event
            log_audit_event(
                action='UPDATE_STORE_PRICING',
                entity_type='Store',
                entity_id=store.id,
                details=f'Changed store "{store.name}" pricing tier from {old_tier} to {tier}',
                actor_user=current_user.id
            )
        except Exception as audit_error:
            print(f'Audit logging error: {audit_error}')

        return {'type': 'success', 'message': f'Updated to {tier.replace("_", " ")}'}
    except Exception as e:
        db.session.rollback()
        return {'type': 'error', 'message': f'Server error: {str(e)}'}


def _serialize_inventory_item(item):
    """Convert a DailyEndingInventoryItem into a JSON-safe dict."""
    if not item:
        return None
    srp_price = float(item.srp_price or 0)
    total_ending_qty = int(item.total_ending_qty or 0)
    theo_ending_qty = int(item.theo_ending_qty or 0)
    wastage_qty = int(item.wastage_qty or 0)
    variance_qty = total_ending_qty - theo_ending_qty

    return {
        'id': item.id,
        'product_master_id': item.product_master_id,
        'srp_price': srp_price,
        'beginning_qty': item.beginning_qty,
        'delivery_qty': item.delivery_qty,
        'trans_in_qty': item.trans_in_qty,
        'bo_qty': item.bo_qty,
        'adv_del_qty': item.adv_del_qty,
        'starlink_sold_qty': getattr(item, 'starlink_sold_qty', 0),
        'trans_out_qty': item.trans_out_qty,
        'wastage_qty': item.wastage_qty,
        'wastage_amount': round(wastage_qty * srp_price, 2),
        'csi_qty': item.csi_qty,
        'quantity_sold': item.quantity_sold,
        'draft_quantity_sold': getattr(item, 'draft_quantity_sold', None),
        'ending_d5_qty': item.ending_d5_qty,
        'ending_d4_qty': item.ending_d4_qty,
        'ending_d3_qty': item.ending_d3_qty,
        'pre_end_qty': getattr(item, 'pre_end_qty', 0) or 0,
        'adq_qty': getattr(item, 'adq_qty', 0) or 0,
        'final_order_qty': getattr(item, 'final_order_qty', 0) or 0,
        'total_ending_qty': item.total_ending_qty,
        'total_peso_srp': round(total_ending_qty * srp_price, 2),
        'theo_ending_qty': item.theo_ending_qty,
        'variance_qty': variance_qty,
        'variance_peso': round(variance_qty * srp_price, 2),
        'remarks': item.remarks or '',
        'adjustment_type': getattr(item, 'adjustment_type', '') or '',
        'adjustment_product_master_id': getattr(item, 'adjustment_product_master_id', None),
        'adjustment_qty': getattr(item, 'adjustment_qty', None),
        'adjustment_charges': getattr(item, 'adjustment_charges', '') or '',
        'pos_reviewed_source': getattr(item, 'pos_reviewed_source', None),
        'pos_reviewed_date': item.pos_reviewed_date.strftime('%Y-%m-%d') if getattr(item, 'pos_reviewed_date', None) else None,
        'bitbit_sold_tags': getattr(item, 'bitbit_sold_tags', None) or [],
        'motif_sold_tags': getattr(item, 'motif_sold_tags', None) or [],
    }


def _serialize_product_row(product, inv_item):
    """Combine a ProductMaster row with its inventory item for this date."""
    return {
        'id': product.id,
        'description': product.description or 'No Description',
        'code': product.code or '',
        'category': product.category or '',
        'tp': float(product.tp) if product.tp else 0,
        'inventory_item': _serialize_inventory_item(inv_item),
    }




@api_handles.route('/get_invensync_detail_data', methods=['GET','POST'])
@login_required
def get_invensync_detail_data():

    if current_user.role not in ['Store Manager', 'Inventory Staff', 'Cluster Manager', 'Admin', 'Superadmin', 'Auditor', 'Area Manager', 'Operations Manager']:
        return {'type': 'error', 'message': 'Access denied.'}

    if current_user.role == 'Inventory Staff':
        store_id = request.args.get('store_id', type=int) or request.form.get('store_id', type=int)
        if not store_id:
            return {'type': 'error', 'message': 'store_id is required for Inventory Staff.', 'redirect': 'inventory_staff_dashboard'}

    try:
        role = (current_user.role or '').strip()
        if role == 'Store Manager':
            store = Store.query.filter_by(manager_id=current_user.id).first()
        elif role == 'Inventory Staff':
            store_id = request.args.get('store_id', type=int) or request.form.get('store_id', type=int)
            assigned_store_ids = _inventory_staff_assigned_store_ids()
            store = Store.query.get(store_id) if store_id in assigned_store_ids else None
        elif role == 'Cluster Manager':
            store_id = request.args.get('store_id', type=int) or request.form.get('store_id', type=int)
            if not store_id:
                return {'type': 'error', 'message': 'store_id is required for Cluster Manager.', 'redirect': 'cluster_manager_invensync'}
            from .models import Cluster
            cluster = Cluster.query.filter_by(manager_id=current_user.id).first()
            store = Store.query.get(store_id) if store_id else None
            if store and cluster and store.cluster_id != cluster.id:
                return {'type': 'error', 'message': 'Access denied. Store does not belong to your cluster.'}
        else:
            store_id = request.args.get('store_id', type=int) or request.form.get('store_id', type=int)
            if not store_id:
                return {'type': 'error', 'message': 'store_id is required.', 'redirect': 'admin_dashboard'}
            store = Store.query.get(store_id) if store_id else None

        if not store:
            return {'type': 'error', 'message': 'Store not found or not assigned.'}

        selected_date_str = request.args.get('date', '')
        if selected_date_str:
            try:
                selected_date = datetime.strptime(selected_date_str, '%Y-%m-%d').date()
            except ValueError:
                selected_date = date.today()
        else:
            selected_date = date.today()

        missing_invensync_dates = []
        if current_user.role == 'Store Manager' and not selected_date_str:
            today_date = date.today()
            month_start = today_date.replace(day=1)
            cutoff_date = today_date - timedelta(days=1)
            missing_invensync_dates = _build_missing_invensync_dates(store.id, month_start, cutoff_date)

        inventory = DailyEndingInventory.query.filter_by(
            store_id=store.id,
            inventory_date=selected_date
        ).first()

        if not inventory:
            inventory = DailyEndingInventory(
                store_id=store.id,
                inventory_date=selected_date,
                created_by=current_user.id
            )
            db.session.add(inventory)
            db.session.commit()

        products = ProductMaster.query.all()
        motif_product_options = [
            {
                'id': int(product.id),
                'code': product.code,
                'description': product.description,
                'price': float(product.sp_p or product.sp_np or 0.0),
            }
            for product in sorted(products, key=lambda item: (item.description or '').lower())
            if (
                (product.description or '').strip()
                and not (
                    'additional charge' in (product.description or '').strip().lower()
                    and 'motif' in (product.description or '').strip().lower()
                )
            )
        ]

        category_order = {
            'breads': 1, 'trayproducts': 2, 'rolls': 3, 'greetingcakes': 4,
            'premium': 5, 'cremadefruta': 6, 'gmproducts': 7, 'candles': 8, 'addons': 9,
        }

        def _product_category_label(product):
            return (product.category or '').strip() or 'Uncategorized'

        def _category_dom_id(category_name):
            normalized = re.sub(r'[^a-z0-9]+', '', (category_name or '').lower())
            return normalized or 'uncategorized'

        def _product_category_key(product):
            return _category_dom_id(_product_category_label(product))

        products.sort(key=lambda p: (
            category_order.get(_product_category_key(p), 99),
            _product_category_key(p),
            p.id,
        ))

        category_groups_by_key = OrderedDict()
        for product in products:
            category_label = _product_category_label(product)
            category_key = _product_category_key(product)
            group = category_groups_by_key.setdefault(category_key, {
                'id': _category_dom_id(category_label),
                'display_name': category_label,
                'products': [],
            })
            group['products'].append(product)
        category_groups = list(category_groups_by_key.values())

        prev_inventory = DailyEndingInventory.query.filter_by(
            store_id=store.id,
            inventory_date=selected_date - timedelta(days=1),
        ).first()
        finalized_prev_totals = {}
        if prev_inventory and prev_inventory.is_finalized:
            finalized_prev_totals = {
                prev_item.product_master_id: int(prev_item.total_ending_qty or 0)
                for prev_item in prev_inventory.items
                if prev_item.product_master_id is not None
            }

        existing_items = {
            int(item.product_master_id): item
            for item in DailyEndingInventoryItem.query.filter_by(inventory_id=inventory.id).all()
            if item.product_master_id is not None
        }
        inventory_items = {}
        new_items_to_add = []
        products_by_id = {p.id: p for p in products}

        beginning_dirty = False
        for product in products:
            item = existing_items.get(product.id)
            beginning_qty = finalized_prev_totals.get(product.id, 0)
            if not item:
                srp = Store.price_for_product(product, store.store_group)
                item = DailyEndingInventoryItem(
                    inventory_id=inventory.id,
                    product_master_id=product.id,
                    product_code=str(product.code) if product.code else '',
                    product_description=product.description,
                    srp_price=srp or 0,
                    beginning_qty=beginning_qty,
                )
                new_items_to_add.append(item)
            elif product.id in finalized_prev_totals and int(item.beginning_qty or 0) != beginning_qty:
                item.beginning_qty = beginning_qty
                beginning_dirty = True
            inventory_items[product.id] = item

        if new_items_to_add:
            db.session.add_all(new_items_to_add)
        if new_items_to_add or beginning_dirty:
            db.session.commit()

        if not inventory.is_finalized:
            tier_srp_by_product = {
                p.id: Store.price_for_product(p, store.store_group)
                for p in products
            }
            price_dirty = False
            for inv_item in inventory_items.values():
                if not inv_item.product_master_id:
                    continue
                tier_srp = tier_srp_by_product.get(inv_item.product_master_id)
                if tier_srp is not None and float(inv_item.srp_price or 0.0) != tier_srp:
                    inv_item.srp_price = tier_srp
                    price_dirty = True
            if price_dirty:
                db.session.commit()

        rso_deliveries = RsoDelivery.query.filter_by(
            store_id=store.id,
            report_date=selected_date
        ).filter(RsoDelivery.delivery_reviewed_date.isnot(None)).all()

        if rso_deliveries:
            rso_alias_master_lookup = {
                str(normalized_alias or '').strip(): int(product_master_id)
                for normalized_alias, product_master_id in (
                    db.session.query(ProductAlias.normalized_alias, ProductAlias.product_master_id)
                    .all()
                )
                if str(normalized_alias or '').strip()
            }

            for inv_item in inventory_items.values():
                if inv_item.product_master_id:
                    product = products_by_id.get(inv_item.product_master_id)
                    if product:
                        regular_delivery_qty = 0
                        bulk_order_qty = 0
                        has_regular_delivery = False
                        has_bulk_order = False
                        latest_reviewed_date = None

                        for rso_item in rso_deliveries:
                            if not _match_rso_to_inventory(rso_item, product, rso_alias_master_lookup):
                                continue

                            reviewed_qty = int(
                                rso_item.received_quantity
                                if rso_item.received_quantity is not None
                                else (rso_item.quantity or 0)
                            )
                            upload_source = str(rso_item.upload_source or 'delivery').strip().lower()
                            if upload_source == 'bulk':
                                bulk_order_qty += reviewed_qty
                                has_bulk_order = True
                            else:
                                regular_delivery_qty += reviewed_qty
                                has_regular_delivery = True
                                if (
                                    rso_item.delivery_reviewed_date
                                    and (
                                        latest_reviewed_date is None
                                        or rso_item.delivery_reviewed_date > latest_reviewed_date
                                    )
                                ):
                                    latest_reviewed_date = rso_item.delivery_reviewed_date

                        if has_regular_delivery:
                            if int(inv_item.delivery_qty or 0) == 0:
                                inv_item.delivery_qty = regular_delivery_qty
                                inv_item.delivery_reviewed_date = latest_reviewed_date
                        elif has_bulk_order and int(inv_item.delivery_qty or 0) == bulk_order_qty:
                            inv_item.delivery_qty = 0

                        if has_bulk_order:
                            inv_item.bo_qty = bulk_order_qty

        taf_trans_out_map = _build_taf_trans_out_quantity_by_master_id(store, selected_date)
        for inv_item in inventory_items.values():
            if not inv_item.product_master_id:
                continue
            inv_item.trans_out_qty = int(taf_trans_out_map.get(inv_item.product_master_id, 0) or 0)

        taf_trans_in_map = _build_taf_trans_in_quantity_by_master_id(store, selected_date)
        for inv_item in inventory_items.values():
            if not inv_item.product_master_id:
                continue
            inv_item.trans_in_qty = int(taf_trans_in_map.get(inv_item.product_master_id, 0) or 0)

        taf_csi_map = _build_taf_csi_quantity_by_master_id(store, selected_date)
        for inv_item in inventory_items.values():
            if not inv_item.product_master_id:
                continue
            inv_item.csi_qty = int(taf_csi_map.get(inv_item.product_master_id, 0) or 0)

        taf_wastage_map = _build_taf_wastage_quantity_by_master_id(store, selected_date)
        for inv_item in inventory_items.values():
            if not inv_item.product_master_id:
                continue
            inv_item.wastage_qty = int(taf_wastage_map.get(inv_item.product_master_id, 0) or 0)

        saved_sales_map = {}
        saved_bitbit_sold_details = {}
        saved_motif_sold_details = {}
        motif_charge_payload = None

        for item in inventory_items.values():
            _recalculate_inventory_item(item)

        saved_report = DailyReport.query.filter_by(
            store_id=store.id,
            report_date=selected_date,
        ).first()
        saved_report_id = saved_report.id if saved_report else None
        final_pos_items = PosSold.query.filter_by(daily_report_id=saved_report_id).all() if saved_report_id else []
        pos_staging = _get_pos_sold_staging(store.id, selected_date)
        staged_pos_items = _get_staged_pos_sold_items(pos_staging)

        if final_pos_items:
            saved_motif_items = [
                {
                    'product_name': item.product_name,
                    'quantity': item.quantity,
                    'gross_sales': item.gross_sales,
                    'discount': item.discount,
                    'net_sales': item.net_sales,
                }
                for item in final_pos_items
            ]
            saved_motif_rows = _get_saved_motif_rows(saved_report.pos_motif_breakdown_json)
            saved_sales_map, saved_bitbit_sold_details = _build_complete_pos_quantities(
                saved_motif_items, saved_motif_rows, include_bitbit_details=True,
            )
            saved_motif_sold_details = _build_motif_sold_details(saved_motif_rows)
        elif staged_pos_items:
            saved_motif_rows = _get_saved_motif_rows(pos_staging.motif_breakdown_json)
            saved_sales_map, saved_bitbit_sold_details = _build_complete_pos_quantities(
                staged_pos_items, saved_motif_rows, include_bitbit_details=True,
            )
            saved_motif_sold_details = _build_motif_sold_details(saved_motif_rows)

        motif_source_items = final_pos_items if final_pos_items else (staged_pos_items if staged_pos_items else [])

        if motif_source_items:
            motif_payload_items = []
            for item in motif_source_items:
                if isinstance(item, dict):
                    motif_payload_items.append({
                        'product_name': item.get('product_name'),
                        'quantity': item.get('quantity'),
                        'gross_sales': item.get('gross_sales'),
                        'discount': item.get('discount'),
                        'net_sales': item.get('net_sales'),
                    })
                else:
                    motif_payload_items.append({
                        'product_name': getattr(item, 'product_name', None),
                        'quantity': getattr(item, 'quantity', None),
                        'gross_sales': getattr(item, 'gross_sales', None),
                        'discount': getattr(item, 'discount', None),
                        'net_sales': getattr(item, 'net_sales', None),
                    })
            motif_charge_payload = _build_motif_charge_payload_from_pos_items(motif_payload_items)

        if final_pos_items or staged_pos_items:
            for inv_item in inventory_items.values():
                if inv_item.product_master_id:
                    sold_qty = saved_sales_map.get(inv_item.product_master_id)
                    inv_item.quantity_sold = int(sold_qty) if sold_qty else None
                    inv_item.pos_reviewed_source = 'saved'
                    inv_item.pos_reviewed_date = selected_date
                    _recalculate_inventory_item(inv_item)
                if inv_item.product_master_id and inv_item.product_master_id in saved_bitbit_sold_details:
                    inv_item.bitbit_sold_tags = saved_bitbit_sold_details[inv_item.product_master_id]
                if inv_item.product_master_id and inv_item.product_master_id in saved_motif_sold_details:
                    inv_item.motif_sold_tags = saved_motif_sold_details[inv_item.product_master_id]

        db.session.commit()

        _, global_config_data = _get_or_create_global_invensync_config()
        effective_config_data = _get_effective_invensync_config(global_config_data, store.id)
        admin_unlock_scope = _get_invensync_admin_unlock(global_config_data, store.id, selected_date)
        force_beginning_entry = store.id in {
            int(item) for item in global_config_data.get('force_beginning_store_ids', [])
            if str(item).isdigit()
        }
        store_beginning_baseline_finalized = DailyEndingInventory.query.filter(
            DailyEndingInventory.store_id == store.id,
            DailyEndingInventory.is_beginning_finalized.is_(True),
        ).first() is not None

        has_any_beginning = any(
            item.beginning_qty and item.beginning_qty > 0
            for item in inventory_items.values()
        )
        prev_inventory_exists = DailyEndingInventory.query.filter(
            DailyEndingInventory.store_id == store.id,
            DailyEndingInventory.inventory_date < selected_date
        ).first() is not None
        is_first_time = (not store_beginning_baseline_finalized) and not has_any_beginning and not prev_inventory_exists
        allow_beginning_stock_entry = (is_first_time or force_beginning_entry) and current_user.role in ('Store Manager', 'Cluster Manager')
        has_no_wastage = all(int(item.wastage_qty or 0) == 0 for item in inventory_items.values())

        # Daily Forecasting Tool data: Oracle min/center/max for next_date + previous day's Final Order
        import math as _math
        from .models import OracleOrder
        from .views import _build_oracle_pos_sales_data
        next_inv_date = selected_date + timedelta(days=1)
        prev_inv_date = selected_date - timedelta(days=1)
        oracle_initial_map = {}
        for o in OracleOrder.query.filter(
            OracleOrder.store_id == store.id,
            OracleOrder.delivery_date == next_inv_date,
            OracleOrder.status != 'rejected',
        ).all():
            cur = oracle_initial_map.setdefault(str(o.product_id), {'min': 0, 'center': 0, 'max': 0})
            cur['min'] += int(o.min_suggested_qty or 0)
            cur['center'] += int(o.suggested_qty or 0)
            cur['max'] += int(o.max_suggested_qty or 0)

        # Auto-calculate Oracle min/center/max for products without a submitted OracleOrder for next_inv_date
        store_buffers = {
            b.product_id: float(b.buffer_pct if b.buffer_pct is not None else 20.0)
            for b in StoreProductBuffer.query.filter_by(store_id=store.id).all()
        }
        pos_sales_data = _build_oracle_pos_sales_data(store, products, selected_date)
        next_day_idx = (next_inv_date.weekday() + 1) % 7

        # Fallback: 28-day InvenSync quantity_sold per product when PosSold has no rows for a product/store
        inv_sold_start = selected_date - timedelta(days=27)
        inv_sold_by_pid_weekday = {}
        inv_sold_by_pid_all = {}
        for inv_dt, pm_id, q_sold in (
            db.session.query(
                DailyEndingInventory.inventory_date,
                DailyEndingInventoryItem.product_master_id,
                DailyEndingInventoryItem.quantity_sold,
            )
            .join(DailyEndingInventory, DailyEndingInventory.id == DailyEndingInventoryItem.inventory_id)
            .filter(
                DailyEndingInventory.store_id == store.id,
                DailyEndingInventory.inventory_date >= inv_sold_start,
                DailyEndingInventory.inventory_date <= selected_date,
                DailyEndingInventoryItem.product_master_id.isnot(None),
                DailyEndingInventoryItem.quantity_sold > 0,
            )
            .all()
        ):
            val = float(q_sold or 0)
            if val <= 0:
                continue
            pid_s = str(pm_id)
            inv_sold_by_pid_all.setdefault(pid_s, []).append(val)
            if ((inv_dt.weekday() + 1) % 7) == next_day_idx:
                inv_sold_by_pid_weekday.setdefault(pid_s, []).append(val)

        auto_adq_map = {}
        for p in products:
            pid_key = str(p.id)
            p_weeks = pos_sales_data.get(pid_key) or []
            day_vals = [
                float(wk[next_day_idx] or 0)
                for wk in p_weeks
                if isinstance(wk, (list, tuple)) and len(wk) > next_day_idx and float(wk[next_day_idx] or 0) > 0
            ]
            if not day_vals:
                day_vals = [
                    float(v or 0)
                    for wk in p_weeks
                    if isinstance(wk, (list, tuple))
                    for v in wk
                    if float(v or 0) > 0
                ]
            if not day_vals:
                day_vals = inv_sold_by_pid_weekday.get(pid_key) or inv_sold_by_pid_all.get(pid_key) or []
            avg = (sum(day_vals) / len(day_vals)) if day_vals else 0.0
            auto_adq_map[pid_key] = int(round(avg)) if avg > 0 else 0
            if pid_key in oracle_initial_map and oracle_initial_map[pid_key]['center'] > 0:
                continue
            if avg <= 0:
                inv_item = inventory_items.get(p.id)
                avg = float(getattr(inv_item, 'adq_qty', 0) or 0) if inv_item else 0.0
            buf = store_buffers.get(p.id, 20.0) / 100.0
            inv_item = inventory_items.get(p.id)
            cur_ending = max(0, int(getattr(inv_item, 'total_ending_qty', 0) or 0)) if inv_item else 0
            target = _math.ceil(avg * (1.0 + buf)) if avg > 0 else 0
            min_ord = max(1, int(getattr(p, 'min_order', 1) or 1))
            raw_sug = max(0, target - cur_ending)
            sug = int(_math.ceil(raw_sug / min_ord) * min_ord) if raw_sug > 0 else 0
            oracle_initial_map[pid_key] = {
                'min': max(0, int(_math.floor(sug * 0.8))),
                'center': sug,
                'max': int(_math.ceil(sug * 1.2)),
            }

        prev_final_order_map = {}
        prev_inv = DailyEndingInventory.query.filter_by(store_id=store.id, inventory_date=prev_inv_date).first()
        if prev_inv:
            for p_item in DailyEndingInventoryItem.query.filter_by(inventory_id=prev_inv.id).all():
                if p_item.product_master_id and (getattr(p_item, 'final_order_qty', 0) or 0) > 0:
                    prev_final_order_map[str(p_item.product_master_id)] = int(p_item.final_order_qty or 0)

        next_tgt_row = StoreTarget.query.filter_by(store_id=store.id, target_date=next_inv_date).first()
        forecast_day_target = float(next_tgt_row.target_net or 0.0) if next_tgt_row else 0.0
        forecast_ly_same_date = float(next_tgt_row.last_year_net or 0.0) if next_tgt_row else 0.0

        cluster_sidebar_ctx = {}
        if role == 'Cluster Manager':
            from .models import Cluster
            cm_cluster = Cluster.query.filter_by(manager_id=current_user.id).first()
            if cm_cluster:
                cm_stores = Store.query.filter_by(cluster_id=cm_cluster.id).all()
                cluster_sidebar_ctx = {
                    'cluster': {'id': cm_cluster.id, 'name': cm_cluster.name},
                    'team_name': _get_team_name(cm_cluster),
                    'cluster_sidebar_stores': _build_cluster_sidebar_stores(cm_stores),
                }

        category_groups_payload = [
            {
                'id': group['id'],
                'display_name': group['display_name'],
                'products': [
                    _serialize_product_row(product, inventory_items.get(product.id))
                    for product in group['products']
                    if product.id not in global_config_data.get('hidden_rows', [])
                ],
            }
            for group in category_groups
        ]

        adj_product_options = [
            {
                'id': int(p.id),
                'description': p.description,
                'code': str(p.code or ''),
                'price': Store.price_for_product(p, store.store_group),
            }
            for p in sorted(products, key=lambda x: (x.description or '').lower())
            if (p.description or '').strip()
        ]

        return {
            'type': 'success',
            'store': {
                'id': store.id,
                'name': store.name,
                'store_group': store.store_group,
                'manager_id': store.manager_id,
                'cluster_id': store.cluster_id,
            },
            'inventory': {
                'id': inventory.id,
                'inventory_date': inventory.inventory_date.strftime('%Y-%m-%d'),
                'is_finalized': bool(inventory.is_finalized),
                'is_beginning_finalized': bool(getattr(inventory, 'is_beginning_finalized', False)),
            },
            'category_groups': category_groups_payload,
            'selected_date': selected_date.strftime('%Y-%m-%d'),
            'today': date.today().strftime('%Y-%m-%d'),
            'global_config_data': effective_config_data,
            'admin_unlock_scope': admin_unlock_scope,
            'is_first_time': is_first_time,
            'allow_beginning_stock_entry': allow_beginning_stock_entry,
            'store_beginning_baseline_finalized': store_beginning_baseline_finalized,
            'has_no_wastage': has_no_wastage,
            'missing_dates': missing_invensync_dates,
            'next_missing_date': missing_invensync_dates[0]['iso'] if missing_invensync_dates else None,
            'motif_charge_payload': motif_charge_payload,
            'motif_product_options': motif_product_options,
            'adj_product_options': adj_product_options,
            'forecast_data': {
                'oracle_initial_map': oracle_initial_map,
                'prev_final_order_map': prev_final_order_map,
                'auto_adq_map': auto_adq_map,
                'day_target': forecast_day_target,
                'ly_same_date': forecast_ly_same_date,
            },
            'show_trans_trace': current_user.role in ('Superadmin', 'Admin', 'General Manager', 'Auditor', 'Area Manager'),
            'is_edit_adjustments': (current_user.role == 'Inventory Staff'),
            'is_view_only': current_user.role in ['Inventory Staff', 'Admin', 'Superadmin', 'Auditor', 'Area Manager', 'Operations Manager', 'General Manager'],
            **cluster_sidebar_ctx,
        }
    except Exception as e:
        db.session.rollback()
        return {'type': 'error', 'message': str(e)}



def _build_missing_invensync_dates(store_id, month_start, cutoff_date):
    if not store_id or not month_start or not cutoff_date or cutoff_date < month_start:
        return []

    first_inventory_date = (
        DailyEndingInventory.query
        .filter(
            DailyEndingInventory.store_id == store_id,
            DailyEndingInventory.is_finalized.is_(True),
        )
        .with_entities(func.min(DailyEndingInventory.inventory_date))
        .scalar()
    )
    if not first_inventory_date or first_inventory_date > cutoff_date:
        return []

    start_date = max(month_start, first_inventory_date)
    existing_dates = {
        row.inventory_date for row in DailyEndingInventory.query.filter(
            DailyEndingInventory.store_id == store_id,
            DailyEndingInventory.inventory_date >= start_date,
            DailyEndingInventory.inventory_date <= cutoff_date,
            DailyEndingInventory.is_finalized.is_(True),
        ).all()
        if row.inventory_date
    }

    missing_dates = []
    cursor = start_date
    while cursor <= cutoff_date:
        if cursor not in existing_dates:
            missing_dates.append({
                'iso': cursor.strftime('%Y-%m-%d'),
                'label': cursor.strftime('%b %d, %Y'),
            })
        cursor += timedelta(days=1)
    return missing_dates



def _build_taf_trans_out_quantity_by_master_id(store, transaction_date):
    if not store or not transaction_date:
        return {}

    transfer_rows = (
        db.session.query(TafTransferItem.item_name, TafTransferItem.quantity)
        .join(TafTransfer, TafTransfer.id == TafTransferItem.transfer_id)
        .filter(TafTransfer.store_id == store.id)
        .filter(TafTransfer.transaction_date == transaction_date)
        .filter(func.lower(func.trim(TafTransfer.transaction_type)).in_(['product transfer', 'egi plant transfer']))
        .all()
    )
    if not transfer_rows:
        return {}

    alias_lookup, master_lookup = _build_pos_sold_master_lookups()
    master_quantities = {}
    for item_name, quantity in transfer_rows:
        master_id = _resolve_pos_sold_master_id(item_name, alias_lookup, master_lookup)
        if not master_id:
            continue

        quantity = int(quantity or 0)
        if quantity <= 0:
            continue

        master_quantities[master_id] = int(master_quantities.get(master_id, 0) or 0) + quantity

    return master_quantities



def _build_taf_trans_in_quantity_by_master_id(store, transaction_date):
    if not store or not transaction_date:
        return {}

    normalized_store_name = str(store.name or '').strip().lower()
    if not normalized_store_name:
        return {}

    transfer_rows = (
        db.session.query(
            TafTransferItem.item_name,
            TafTransferItem.quantity,
            TafTransferItem.received_quantity,
        )
        .join(TafTransfer, TafTransfer.id == TafTransferItem.transfer_id)
        .filter(func.coalesce(TafTransfer.received_date, TafTransfer.transaction_date) == transaction_date)
        .filter(func.lower(func.trim(TafTransfer.transaction_type)) == 'product transfer')
        .filter(func.lower(func.trim(TafTransfer.transfer_to)) == normalized_store_name)
        .filter(func.lower(func.trim(TafTransfer.status)) != 'pending')
        .all()
    )
    if not transfer_rows:
        return {}

    alias_lookup, master_lookup = _build_pos_sold_master_lookups()
    master_quantities = {}
    for item_name, sent_quantity, received_quantity in transfer_rows:
        master_id = _resolve_pos_sold_master_id(item_name, alias_lookup, master_lookup)
        if not master_id:
            continue

        quantity = int(received_quantity if received_quantity is not None else (sent_quantity or 0))
        if quantity <= 0:
            continue

        master_quantities[master_id] = int(master_quantities.get(master_id, 0) or 0) + quantity

    return master_quantities




def _build_taf_csi_quantity_by_master_id(store, transaction_date):
    """Return CSI quantities from Charge Slips (charge_type != 'Spoilage')."""
    if not store or not transaction_date:
        return {}

    transfer_rows = (
        db.session.query(TafTransferItem.item_name, TafTransferItem.quantity)
        .join(TafTransfer, TafTransfer.id == TafTransferItem.transfer_id)
        .filter(TafTransfer.store_id == store.id)
        .filter(TafTransfer.transaction_date == transaction_date)
        .filter(func.lower(func.trim(TafTransfer.transaction_type)) == 'charge slip')
        .filter(func.lower(func.trim(func.coalesce(TafTransfer.charge_type, 'charge'))) != 'spoilage')
        .all()
    )
    if not transfer_rows:
        return {}

    alias_lookup, master_lookup = _build_pos_sold_master_lookups()
    master_quantities = {}
    for item_name, quantity in transfer_rows:
        master_id = _resolve_pos_sold_master_id(item_name, alias_lookup, master_lookup)
        if not master_id:
            continue

        quantity = int(quantity or 0)
        if quantity <= 0:
            continue

        master_quantities[master_id] = int(master_quantities.get(master_id, 0) or 0) + quantity

    return master_quantities



def _build_taf_wastage_quantity_by_master_id(store, transaction_date):
    """Return sent wastage quantities, including TAFs that are still pending."""
    if not store or not transaction_date:
        return {}

    transfer_rows = (
        db.session.query(TafTransferItem.item_name, TafTransferItem.quantity)
        .join(TafTransfer, TafTransfer.id == TafTransferItem.transfer_id)
        .filter(TafTransfer.store_id == store.id)
        .filter(TafTransfer.transaction_date == transaction_date)
        .filter(
            (func.lower(func.trim(TafTransfer.transaction_type)) == 'wastage transfer') |
            (
                (func.lower(func.trim(TafTransfer.transaction_type)) == 'charge slip') &
                (func.lower(func.trim(func.coalesce(TafTransfer.charge_type, ''))) == 'spoilage')
            )
        )
        .all()
    )
    if not transfer_rows:
        return {}

    alias_lookup, master_lookup = _build_pos_sold_master_lookups()
    master_quantities = {}
    for item_name, sent_quantity in transfer_rows:
        master_id = _resolve_pos_sold_master_id(item_name, alias_lookup, master_lookup)
        quantity = int(sent_quantity or 0)
        if not master_id or quantity <= 0:
            continue
        master_quantities[master_id] = int(master_quantities.get(master_id, 0) or 0) + quantity

    return master_quantities



def _recalculate_inventory_item(item, sold_override=None):
    """Recalculate all derived fields for an inventory item"""
    sold_qty = int(sold_override) if sold_override is not None else int(item.quantity_sold or 0)

    # Wastage amount
    item.wastage_amount = (item.wastage_qty or 0) * (item.srp_price or 0)

    # Total ending
    item.total_ending_qty = (
        int(item.ending_d5_qty or 0)
        + int(item.ending_d4_qty or 0)
        + int(item.ending_d3_qty or 0)
    )
    item.total_peso_srp = item.total_ending_qty * (item.srp_price or 0)

    # THEO ending
    item.theo_ending_qty = (
        int(item.beginning_qty or 0)
        + int(item.delivery_qty or 0)
        + int(item.trans_in_qty or 0)
        + int(item.bo_qty or 0)
        + int(item.adv_del_qty or 0)
        + int(getattr(item, 'starlink_sold_qty', 0) or 0)
        - int(item.trans_out_qty or 0)
        - int(item.wastage_qty or 0)
        - int(item.csi_qty or 0)
        - sold_qty
    )

    # Variance
    item.variance_qty = item.total_ending_qty - item.theo_ending_qty
    item.variance_peso = item.variance_qty * (item.srp_price or 0)

    

def _get_pos_sold_staging(store_id, report_date):
    return PosSoldStaging.query.filter_by(store_id=store_id, report_date=report_date).first()


def _get_staged_pos_sold_items(staging):
    if not staging:
        return []
    try:
        raw_items = json.loads(staging.items_json or '[]')
    except (TypeError, ValueError):
        raw_items = []
    return _sanitize_pos_sold_items(raw_items if isinstance(raw_items, list) else [])




def _get_or_create_global_invensync_config():
    default_data = {
        'hidden_rows': [],
        'hidden_columns': [],
        'hidden_cells': [],
        'locked_rows': [],
        'locked_columns': [],
        'locked_cells': [],
        'editable_columns': [],
        'force_beginning_store_ids': [],
        'store_configs': {},
        'admin_unlocks': {},
    }
    config = GlobalInvenSyncConfig.query.first()
    if not config:
        config = GlobalInvenSyncConfig(config_data=json.dumps(default_data))
        db.session.add(config)
        return config, default_data

    try:
        config_data = json.loads(config.config_data or '{}')
    except ValueError:
        config_data = {}

    for key, value in default_data.items():
        expected_type = dict if isinstance(value, dict) else list
        if key not in config_data or not isinstance(config_data.get(key), expected_type):
            config_data[key] = dict(value) if isinstance(value, dict) else list(value)

    from .views import _apply_expired_store_invensync_auto_relocks
    _apply_expired_store_invensync_auto_relocks(config, config_data)
    return config, config_data



def _get_effective_invensync_config(global_config_data, store_id):
    effective_config = dict(global_config_data or {})
    store_configs = effective_config.get('store_configs', {})
    store_config = store_configs.get(str(store_id), {}) if isinstance(store_configs, dict) else {}
    if not isinstance(store_config, dict):
        store_config = {}

    for key in ['hidden_columns', 'locked_columns', 'editable_columns']:
        if key in store_config and isinstance(store_config.get(key), list):
            effective_config[key] = store_config.get(key, [])

    return effective_config




def _get_invensync_admin_unlock(global_config_data, store_id, inventory_date):
    admin_unlocks = (global_config_data or {}).get('admin_unlocks', {})
    if not isinstance(admin_unlocks, dict):
        return {'all': False, 'cells': []}

    store_unlocks = admin_unlocks.get(str(store_id), {})
    if not isinstance(store_unlocks, dict):
        return {'all': False, 'cells': []}

    date_key = inventory_date.isoformat() if hasattr(inventory_date, 'isoformat') else str(inventory_date or '')
    unlock_data = store_unlocks.get(date_key, {})
    if not isinstance(unlock_data, dict):
        return {'all': False, 'cells': []}

    return {
        'all': bool(unlock_data.get('all')),
        'cells': [str(item).strip() for item in unlock_data.get('cells', []) if str(item).strip()],
    }


def _normalize_product_name(name):
    """Normalize product name for comparison: lowercase, strip, collapse spaces."""
    if not name:
        return ''
    # Convert to lowercase, strip whitespace, collapse multiple spaces
    normalized = ' '.join(str(name).lower().strip().split())
    return normalized


def _match_rso_to_inventory(rso_item, product, alias_master_lookup=None):
    """
    Match RSO delivery item to inventory product.
    Priority: Product Code > Full Product Name (exact normalized match)
    
    Rules:
    - Do NOT use partial/substring matching
    - Only accept exact full name matches after normalization
    - Case-insensitive, trim spaces, normalize formatting
    """
    # Normalize both names
    rso_name_normalized = _normalize_product_name(rso_item.product_name)
    rso_alias_key = _normalize_product_text(rso_item.product_name)
    product_desc_normalized = _normalize_product_name(product.description)
    product_desc_key = _normalize_product_text(product.description)
    product_code_str = str(product.code or '').strip()

    # Product aliases are linked to a master product in System Analyzer. Resolve
    # them at display time so aliases also apply to RSO rows uploaded before the
    # link was created.
    if (
        rso_alias_key
        and alias_master_lookup
        and alias_master_lookup.get(rso_alias_key) == product.id
    ):
        return True
    
    # Try matching by product code if RSO item has a code embedded in product_name
    # Some Excel files might have format: "CODE - Product Name" or "CODE Product Name"
    rso_name_upper = str(rso_item.product_name).strip()
    
    # Check if RSO product_name starts with a number (potential product code)
    code_match = re.match(r'^(\d+)\s*[-–—]?\s*(.+)$', rso_name_upper)
    if code_match:
        rso_code_from_name = code_match.group(1).strip()
        if rso_code_from_name == product_code_str:
            return True
    
    # Primary matching: Exact normalized product name comparison
    if rso_name_normalized and product_desc_normalized:
        if rso_name_normalized == product_desc_normalized:
            return True

    # Treat formatting-only differences the same way System Analyzer does.
    # Example: "Pizza Bread - Cheeseburger" and
    # "Pizza Bread (Cheese Burger)" both become "pizzabreadcheeseburger".
    if rso_alias_key and product_desc_key and rso_alias_key == product_desc_key:
        return True
    
    # Secondary matching: If product code in RSO matches product.code exactly
    # (for cases where RSO product_name IS the product code)
    if rso_name_normalized == product_code_str.lower():
        return True
    
    return False


# ================================
# Inv Sync Section End
# ================================
 
 
 
# ================================
# Oracle Section Start
# ================================
@api_handles.route('/cluster_oracle_daily_averages', methods=['GET'])
@login_required
def cluster_oracle_daily_averages():
    from datetime import datetime, date as _date, timedelta as _timedelta
    from .models import Cluster, ProductMaster, Store, DailyReport
    from .views import (
        _apply_store_scope_filter,
        _build_oracle_pos_sales_data,
        _build_oracle_bulk_order_weeks,
        _build_oracle_bulk_order_product_data,
    )

    role = (current_user.role or '').strip()
    if role not in ('Cluster Manager', 'Admin', 'Superadmin', 'General Manager', 'Auditor', 'Area Manager'):
        return jsonify({'type': 'error', 'message': 'Access denied.'}), 403

    store_id = request.args.get('store_id', type=int)
    store = Store.query.filter_by(id=store_id).first() if store_id else None
    if not store:
        return jsonify({'type': 'error', 'message': 'Store not found.'}), 404

    if role == 'Cluster Manager':
        cluster = Cluster.query.filter_by(manager_id=current_user.id).first()
        if not cluster:
            return jsonify({'type': 'error', 'message': 'No cluster is assigned to this account.'}), 403
    else:
        cluster_id = request.args.get('cluster_id', type=int)
        cluster = Cluster.query.filter_by(id=cluster_id).first() if cluster_id else None
        if not cluster:
            return jsonify({'type': 'error', 'message': 'Cluster not found.'}), 404

    if store.cluster_id != cluster.id:
        return jsonify({'type': 'error', 'message': 'This store is outside the selected cluster.'}), 403

    scoped_stores = _apply_store_scope_filter(Store.query.filter_by(cluster_id=cluster.id).all(), request)
    if store.id not in {scoped_store.id for scoped_store in scoped_stores}:
        return jsonify({'type': 'error', 'message': 'This store is outside the active store scope.'}), 403

    anchor_date = _date.today()
    date_value = request.args.get('date', '')
    if date_value:
        try:
            anchor_date = datetime.strptime(date_value, '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'type': 'error', 'message': 'Invalid date.'}), 400

    products = ProductMaster.query.order_by(ProductMaster.category, ProductMaster.description).all()
    product_rows = [{
        'id': product.id,
        'name': product.description,
        'category': product.category or '',
        'selling_price': Store.price_for_product(product, store.store_group),
        'min_order': product.min_order or 1,
    } for product in products]

    # Build 8 weeks of data (current 4 + previous 4) to match store manager structure
    period_start = anchor_date - _timedelta(days=27)
    previous_start = anchor_date - _timedelta(days=55)
    previous_end = period_start - _timedelta(days=1)
    all_sales = _build_oracle_pos_sales_data(store, products, anchor_date, weeks=8)

    all_report_dates = [
        report_date.isoformat()
        for (report_date,) in db.session.query(DailyReport.report_date)
        .filter(DailyReport.store_id == store.id)
        .filter(DailyReport.report_date >= previous_start)
        .filter(DailyReport.report_date <= anchor_date)
        .distinct()
        .all()
    ]
    report_date_set = set(all_report_dates)
    current_dates = [period_start + _timedelta(days=index) for index in range(28)]
    previous_dates = [previous_start + _timedelta(days=index) for index in range(28)]

    def period_report_counts(period_dates):
        counts = [0] * 7
        for report_date in period_dates:
            if report_date.isoformat() in report_date_set:
                counts[(report_date.weekday() + 1) % 7] += 1
        return counts

    current_counts = period_report_counts(current_dates)
    previous_counts = period_report_counts(previous_dates)
    current_week_coverage = [
        sum(1 for report_date in current_dates[index * 7:(index + 1) * 7] if report_date.isoformat() in report_date_set)
        for index in range(4)
    ]
    previous_week_coverage = [
        sum(1 for report_date in previous_dates[index * 7:(index + 1) * 7] if report_date.isoformat() in report_date_set)
        for index in range(4)
    ]

    current_week_totals = []
    for week_index in range(4, 8):
        units = sum(
            all_sales.get(str(product.id), [[0] * 7 for _ in range(8)])[week_index][day_index]
            for product in products for day_index in range(7)
        )
        revenue = sum(
            sum(all_sales.get(str(product.id), [[0] * 7 for _ in range(8)])[week_index])
            * Store.price_for_product(product, store.store_group)
            for product in products
        )
        current_week_totals.append({'units': units, 'revenue': revenue})

    product_summaries = {}
    for product in products:
        weekly_sales = all_sales.get(str(product.id), [[0] * 7 for _ in range(8)])
        current_averages = []
        previous_averages = []
        for day_index in range(7):
            current_total = sum(weekly_sales[week_index][day_index] for week_index in range(4, 8))
            previous_total = sum(weekly_sales[week_index][day_index] for week_index in range(0, 4))
            current_avg = current_total / 4.0
            previous_avg = previous_total / 4.0
            current_averages.append(current_avg)
            previous_averages.append(previous_avg)

        product_summaries[str(product.id)] = {
            'current_averages': current_averages,
            'previous_averages': previous_averages,
            'total_current_average': sum(current_averages),
            'total_previous_average': sum(previous_averages),
        }

    weekday_revenue_totals = [0.0] * 7
    for product in products:
        sp = Store.price_for_product(product, store.store_group)
        weekly_sales = all_sales.get(str(product.id), [[0] * 7 for _ in range(8)])
        for day_index in range(7):
            current_avg = sum(weekly_sales[week_index][day_index] for week_index in range(4, 8)) / 4.0
            weekday_revenue_totals[day_index] += current_avg * sp

    total_revenue = sum(weekday_revenue_totals)

    return jsonify({
        'type': 'success',
        'store': {'id': store.id, 'name': store.name},
        'cluster': {'id': cluster.id, 'name': cluster.name},
        'anchor_date': anchor_date.isoformat(),
        'period_start': period_start.isoformat(),
        'products': product_rows,
        'pos_sales_data': _build_oracle_pos_sales_data(store, products, anchor_date),
        'bulk_order_weeks': _build_oracle_bulk_order_weeks(store, anchor_date),
        'bulk_order_product_data': _build_oracle_bulk_order_product_data(store, products, anchor_date),
        # Add store-manager compatible fields
        'current_period': {
            'report_dates': [d.isoformat() for d in current_dates],
            'report_counts': current_counts,
            'week_coverage': current_week_coverage,
            'week_totals': current_week_totals,
        },
        'previous_period': {
            'report_dates': [d.isoformat() for d in previous_dates],
            'report_counts': previous_counts,
            'week_coverage': previous_week_coverage,
        },
        'product_summaries': product_summaries,
        'weekday_revenue_totals': weekday_revenue_totals,
        'total_revenue': total_revenue,
    })



ORACLE_STORE_VIEW_ROLES = ('Cluster Manager', 'Admin', 'Superadmin', 'General Manager', 'Auditor', 'Area Manager')
@api_handles.route('/get_oracle_data', methods=['GET', 'POST'])
@login_required
def get_oracle_data():
    from datetime import datetime, date as _date
    from sqlalchemy.orm import joinedload
    from .models import DailyReport, OracleOrder, ProductMaster, Store, StoreProductBuffer
    from .views import (
        _fetch_oracle_invensync_data,
        _build_oracle_pos_sales_data,
        _build_oracle_bulk_order_weeks,
        _build_oracle_bulk_order_product_data,
    )
    
    role = (current_user.role or '').strip()
    
    if role == 'Store Manager':
        store = Store.query.filter_by(manager_id=current_user.id).first()
        if not store:
            return {'type': 'error', 'message': 'Store not found or not assigned.'}
    elif role in ORACLE_STORE_VIEW_ROLES:
        try:
            store_id = int(request.form.get('store_id') or request.args.get('store_id') or 0)
        except (ValueError, TypeError):
            store_id = 0
        store = Store.query.filter_by(id=store_id).first() if store_id else None
        if not store:
            return {'type': 'error', 'message': 'Store not found.'}
        if role == 'Cluster Manager':
            cluster = Cluster.query.filter_by(manager_id=current_user.id).first()
            if not cluster or store.cluster_id != cluster.id:
                return {'type': 'error', 'message': 'Access denied. Store not assigned to you.'}
    else:
        return {'type': 'error', 'message': 'Access denied.'}

    oracle_date = None
    date_str = request.form.get('date') or request.args.get('date') or ''
    if date_str:
        try:
            oracle_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            oracle_date = None
    if oracle_date is None:
        oracle_date = _date.today()

    products = ProductMaster.query.all()
    product_rows = [{
        'id': p.id,
        'code': p.code if p.code is not None else p.id,
        'name': p.description,
        'category': p.category,
        'plantPrice': float(p.tp or 0),
        'sellingPrice': Store.price_for_product(p, store.store_group),
        'minOrder': p.min_order or 1,
    } for p in products]

    saved = StoreProductBuffer.query.filter_by(store_id=store.id).all()
    store_buffers = {
        str(b.product_id): float(b.buffer_pct)
        for b in saved if b.buffer_pct is not None
    }

    incoming_orders = OracleOrder.query.filter(
        OracleOrder.store_id == store.id,
        OracleOrder.status.in_(('approved', 'pending')),
        OracleOrder.delivery_date >= oracle_date,
    ).all()
    oracle_incoming_orders = {}
    for order in incoming_orders:
        product_orders = oracle_incoming_orders.setdefault(str(order.product_id), {})
        delivery_key = order.delivery_date.isoformat()
        product_orders[delivery_key] = product_orders.get(delivery_key, 0) + order.quantity

    history_orders = (
        OracleOrder.query
        .options(joinedload(OracleOrder.product), joinedload(OracleOrder.creator))
        .filter_by(store_id=store.id)
        .order_by(OracleOrder.created_at.desc())
        .all()
    )
    oracle_order_history = [{
        'id': f'ORD-{order.id}',
        'orderDateActual': order.order_date.isoformat(),
        'delivDate': order.delivery_date.isoformat(),
        'dayName': order.delivery_date.strftime('%A'),
        'mode': 'Avg Consumption',
        'productId': order.product_id,
        'productName': order.product.description if order.product else str(order.product_id),
        'suggested': order.suggested_qty,
        'minSug': order.min_suggested_qty,
        'maxSug': order.max_suggested_qty,
        'finalOrder': order.quantity,
        'unitCost': float(order.product.tp or 0) if order.product else 0,
        'totalCost': float(order.quantity * (order.product.tp or 0)) if order.product else 0,
        'multiplier': 1,
        'manager': order.creator.username if order.creator else '',
        'timestamp': order.created_at.isoformat() if order.created_at else '',
        'status': order.status,
    } for order in history_orders]

    invensync_data, prev_inventory_date = _fetch_oracle_invensync_data(store, products, oracle_date=oracle_date)
    pos_sales_data = _build_oracle_pos_sales_data(store, products, oracle_date)
    coverage_start = oracle_date - timedelta(days=27)
    sales_report_dates = [
        report_date.isoformat()
        for (report_date,) in db.session.query(DailyReport.report_date)
        .filter(DailyReport.store_id == store.id)
        .filter(DailyReport.report_date >= coverage_start)
        .filter(DailyReport.report_date <= oracle_date)
        .distinct()
        .all()
    ]
    bulk_order_weeks = _build_oracle_bulk_order_weeks(store, oracle_date)
    bulk_order_product_data = _build_oracle_bulk_order_product_data(store, products, oracle_date)

    return {
        'type': 'success',
        'store': {'id': store.id, 'name': store.name, 'store_group': store.store_group},
        'oracle_date': oracle_date.isoformat(),
        'products': product_rows,
        'store_buffers': store_buffers,
        'oracle_incoming_orders': oracle_incoming_orders,
        'oracle_order_history': oracle_order_history,
        'invensync_data': invensync_data,
        'prev_inventory_date': prev_inventory_date,
        'pos_sales_data': pos_sales_data,
        'sales_report_dates': sales_report_dates,
        'bulk_order_weeks': bulk_order_weeks,
        'bulk_order_product_data': bulk_order_product_data,
    }


@api_handles.route('/oracle_daily_averages', methods=['GET'])
@login_required
def oracle_daily_averages_data():
    from datetime import datetime, date as _date, timedelta as _timedelta
    from .models import DailyReport, ProductMaster, Store
    from .views import (
        _build_oracle_pos_sales_data,
        _build_oracle_bulk_order_weeks,
        _build_oracle_bulk_order_product_data,
    )

    if current_user.role != 'Store Manager':
        return {'type': 'error', 'message': 'Access denied.'}, 403
    store = Store.query.filter_by(manager_id=current_user.id).first()
    if not store:
        return {'type': 'error', 'message': 'Store not found or not assigned.'}, 403

    try:
        anchor_date = datetime.strptime(request.args.get('date', ''), '%Y-%m-%d').date()
    except ValueError:
        anchor_date = _date.today()

    products = ProductMaster.query.order_by(ProductMaster.description.asc()).all()
    week_value = request.args.get('week')
    if week_value is not None:
        try:
            week_index = int(week_value)
        except (TypeError, ValueError):
            return {'type': 'error', 'message': 'Invalid week.'}, 400
        if week_index < 0 or week_index > 3:
            return {'type': 'error', 'message': 'Invalid week.'}, 400

        week_start = anchor_date - _timedelta(days=27 - (week_index * 7))
        week_end = week_start + _timedelta(days=6)
        daily_sales = _build_oracle_pos_sales_data(store, products, week_end, weeks=1)
        bulk_weeks = _build_oracle_bulk_order_weeks(store, week_end)
        bulk_products = _build_oracle_bulk_order_product_data(store, products, week_end)
        report_dates = [
            report_date.isoformat()
            for (report_date,) in db.session.query(DailyReport.report_date)
            .filter(DailyReport.store_id == store.id)
            .filter(DailyReport.report_date >= week_start)
            .filter(DailyReport.report_date <= week_end)
            .distinct()
            .all()
        ]
        return {
            'type': 'success',
            'store_id': store.id,
            'week_index': week_index,
            'week_start': week_start.isoformat(),
            'week_end': week_end.isoformat(),
            'report_dates': report_dates,
            'sales_data': {product_id: values[0] for product_id, values in daily_sales.items()},
            'bulk_order_week': bulk_weeks[-1] if bulk_weeks else {},
            'bulk_order_product_data': {
                product_id: values[-1]
                for product_id, values in bulk_products.items()
                if values
            },
        }

    period_start = anchor_date - _timedelta(days=27)
    previous_start = anchor_date - _timedelta(days=55)
    previous_end = period_start - _timedelta(days=1)
    all_sales = _build_oracle_pos_sales_data(store, products, anchor_date, weeks=8)
    all_report_dates = [
        report_date.isoformat()
        for (report_date,) in db.session.query(DailyReport.report_date)
        .filter(DailyReport.store_id == store.id)
        .filter(DailyReport.report_date >= previous_start)
        .filter(DailyReport.report_date <= anchor_date)
        .distinct()
        .all()
    ]
    report_date_set = set(all_report_dates)
    current_dates = [period_start + _timedelta(days=index) for index in range(28)]
    previous_dates = [previous_start + _timedelta(days=index) for index in range(28)]

    def period_report_counts(period_dates):
        counts = [0] * 7
        for report_date in period_dates:
            if report_date.isoformat() in report_date_set:
                counts[(report_date.weekday() + 1) % 7] += 1
        return counts

    current_counts = period_report_counts(current_dates)
    previous_counts = period_report_counts(previous_dates)
    current_week_coverage = [
        sum(1 for report_date in current_dates[index * 7:(index + 1) * 7] if report_date.isoformat() in report_date_set)
        for index in range(4)
    ]
    previous_week_coverage = [
        sum(1 for report_date in previous_dates[index * 7:(index + 1) * 7] if report_date.isoformat() in report_date_set)
        for index in range(4)
    ]
    current_week_totals = []
    for week_index in range(4, 8):
        units = sum(
            all_sales.get(str(product.id), [[0] * 7 for _ in range(8)])[week_index][day_index]
            for product in products for day_index in range(7)
        )
        revenue = sum(
            sum(all_sales.get(str(product.id), [[0] * 7 for _ in range(8)])[week_index])
            * Store.price_for_product(product, store.store_group)
            for product in products
        )
        current_week_totals.append({'units': units, 'revenue': revenue})

    product_summaries = {}
    for product in products:
        weekly_sales = all_sales.get(str(product.id), [[0] * 7 for _ in range(8)])
        current_averages = []
        previous_averages = []
        for day_index in range(7):
            current_total = sum(weekly_sales[week_index][day_index] for week_index in range(4, 8))
            previous_total = sum(weekly_sales[week_index][day_index] for week_index in range(0, 4))
            current_averages.append(current_total / current_counts[day_index] if current_counts[day_index] else None)
            previous_averages.append(previous_total / previous_counts[day_index] if previous_counts[day_index] else None)
        current_total_average = sum(value or 0 for value in current_averages) if sum(current_counts) else None
        previous_total_average = sum(value or 0 for value in previous_averages) if sum(previous_counts) else None
        trend_percent = (
            ((current_total_average - previous_total_average) / previous_total_average) * 100
            if current_total_average is not None and previous_total_average
            else None
        )
        product_summaries[str(product.id)] = {
            'current_weekday_averages': current_averages,
            'previous_weekday_averages': previous_averages,
            'current_total_average': current_total_average,
            'previous_total_average': previous_total_average,
            'trend_percent': trend_percent,
        }

    return {
        'type': 'success',
        'store_id': store.id,
        'anchor_date': anchor_date.isoformat(),
        'current_period': {'start': period_start.isoformat(), 'end': anchor_date.isoformat(), 'report_dates': [day for day in all_report_dates if period_start.isoformat() <= day <= anchor_date.isoformat()]},
        'previous_period': {'start': previous_start.isoformat(), 'end': previous_end.isoformat(), 'report_dates': [day for day in all_report_dates if previous_start.isoformat() <= day <= previous_end.isoformat()]},
        'current_week_coverage': current_week_coverage,
        'previous_week_coverage': previous_week_coverage,
        'current_week_totals': current_week_totals,
        'current_weekday_report_counts': current_counts,
        'previous_weekday_report_counts': previous_counts,
        'products': product_summaries,
    }
 
 
 
# ================================
# Oracle Section End
# ================================ 



 
# ================================
# Audit Log Section Start
# ================================ 



def _audit_category(action):
    if action.startswith('auth.'):
        return 'auth'
    if action.startswith('admin.'):
        return 'admin'
    if action.startswith('report.'):
        return 'report'
    return 'other'



@api_handles.route('/admin/audit-logs', methods=['GET', 'POST'])
@login_required
def get_audit_logs():
    if current_user.role not in ('Superadmin', 'Admin'):
        return {'type': 'error', 'message': 'Access denied. Only Admin or Superadmin can access audit logs.'}

    try:
        page = int(request.form.get('page') or request.args.get('page') or 1)
    except (ValueError, TypeError):
        page = 1

    search = (request.form.get('search') or request.args.get('search') or '').strip()
    active_filter = request.form.get('filter') or request.args.get('filter') or 'all'
    per_page = 50

    tampered_ids = list(set(verify_audit_chain()))
    is_tampered = AuditLog.id.in_(
        bindparam('tampered_ids', tampered_ids, expanding=True, literal_execute=True)
    )
    category_patterns = {'auth': 'auth.%', 'admin': 'admin.%', 'report': 'report.%'}

    query = AuditLog.query

    if search:
        like = '%' + search + '%'
        query = query.filter(or_(
            AuditLog.actor_username.ilike(like),
            AuditLog.action.ilike(like),
            AuditLog.reason.ilike(like),
            AuditLog.endpoint.ilike(like),
            AuditLog.entity_type.ilike(like),
            AuditLog.entity_id.ilike(like),
        ))

    if active_filter == 'verified':
        query = query.filter(~is_tampered)
    elif active_filter == 'tampered':
        query = query.filter(is_tampered)
    elif active_filter == 'issues':
        query = query.filter(or_(is_tampered, AuditLog.action.ilike('%failed%')))
    elif active_filter in category_patterns:
        query = query.filter(AuditLog.action.like(category_patterns[active_filter]))

    total_results = query.count()
    total_pages = max(1, (total_results + per_page - 1) // per_page)
    page = max(1, min(page, total_pages))
    offset = (page - 1) * per_page

    sortby = request.form.get('sort') or request.args.get('sort')
    order = (request.form.get('order_by') or request.args.get('order_by') or 'asc').lower()

    sortable_columns = {
        'event_time': AuditLog.event_time,
        'actor_username': AuditLog.actor_username,
        'action': AuditLog.action,
        'endpoint': AuditLog.endpoint,
        'tampered': case((is_tampered, 1), else_=0),
    }

    if sortby in sortable_columns:
        sort_col = sortable_columns[sortby]
        query = query.order_by(desc(sort_col) if order == 'desc' else asc(sort_col), AuditLog.id.desc())
    else:
        query = query.order_by(AuditLog.id.desc())

    logs = query.offset(offset).limit(per_page).all()

    def count_where(condition):
        return func.coalesce(func.sum(case((condition, 1), else_=0)), 0)

    total_count, tampered_count, auth_count, admin_count, data_count = db.session.query(
        func.count(AuditLog.id),
        count_where(is_tampered),
        count_where(AuditLog.action.like('auth.%')),
        count_where(AuditLog.action.like('admin.%')),
        count_where(AuditLog.action.like('report.%')),
    ).one()
    stats = {
        'total': total_count,
        'tampered': int(tampered_count),
        'verified': total_count - int(tampered_count),
        'auth_events': int(auth_count),
        'admin_events': int(admin_count),
        'data_events': int(data_count),
    }

    tampered_lookup = set(tampered_ids)
    results = []
    for log in logs:
        action = log.action or ''
        tampered = log.id in tampered_lookup
        results.append({
            'id': log.id,
            'event_date': log.event_time.strftime('%Y-%m-%d') if log.event_time else None,
            'event_clock': log.event_time.strftime('%H:%M:%S') if log.event_time else None,
            'actor_username': log.actor_username,
            'actor_user_id': log.actor_user_id,
            'ip_address': log.ip_address,
            'action': action,
            'category': _audit_category(action),
            'entity_type': log.entity_type,
            'entity_id': log.entity_id,
            'http_method': log.http_method,
            'endpoint': log.endpoint,
            'reason': log.reason,
            'details': log.details or '{}',
            'hash_short': log.current_hash[:18],
            'tampered': tampered,
            'is_issue': tampered or 'failed' in action.lower(),
        })

    return {
        'type': 'success',
        'results': results,
        'stats': stats,
        'current_page': page,
        'total_pages': total_pages,
        'total_results': total_results,
    }
 
@api_handles.route('/admin/audit-logs/purge', methods=['POST','GET'])
@login_required
def purge_audit_logs():
    if current_user.role not in ('Superadmin', 'Admin'):
        return {'type': 'error', 'message': 'Access denied. Only Admin or Superadmin can purge audit logs.'}

    raw_weeks = request.form.get('weeks') or request.args.get('weeks')

    try:
        weeks = int(raw_weeks) if raw_weeks else 26
    except (ValueError, TypeError):
        return {'type': 'error', 'message': 'Weeks must be a whole number.'}

    if weeks < 1 or weeks > 5200:
        return {'type': 'error', 'message': 'Weeks must be between 1 and 5200.'}

    cutoff = datetime.now(timezone.utc) - timedelta(weeks=weeks)

    try:
        deleted = AuditLog.query.filter(AuditLog.event_time < cutoff).delete(synchronize_session=False)
        db.session.commit()
    except Exception:
        db.session.rollback()
        return {'type': 'error', 'message': 'Failed to purge audit logs.'}

    try:
        log_audit_event(
            action='admin.audit_logs.purge',
            entity_type='AuditLog',
            reason='Audit logs older than %d week(s) purged by administrator.' % weeks,
            details={
                'weeks': weeks,
                'cutoff': cutoff.isoformat(),
                'deleted_count': deleted,
            },
        )
        db.session.commit()
    except Exception:
        db.session.rollback()

    return {
        'type': 'success',
        'message': 'Purged %d audit log(s) older than %d week(s).' % (deleted, weeks),
        'deleted': deleted,
    }

    
# ================================
# Audit Log Section End
# ================================

    
    
# ================================
# POS Sold Section Start
# ================================
POS_SOLD_ROLES = ('Superadmin', 'Admin', 'General Manager', 'Auditor', 'Area Manager', 'Operations Manager')
POS_SOLD_READONLY_ROLES = ('Auditor', 'Area Manager')

POS_SOLD_CONSOLIDATED_SORT = {
    'product_name': lambda r: (r.get('product_name') or '').lower(),
    'category':     lambda r: (r.get('category') or '').lower(),
    'quantity':     lambda r: int(r.get('quantity') or 0),
    'gross_sales':  lambda r: float(r.get('gross_sales') or 0.0),
    'discount':     lambda r: float(r.get('discount') or 0.0),
    'net_sales':    lambda r: float(r.get('net_sales') or 0.0),
}

POS_SOLD_REVIEW_SORT = {
    'product_name': lambda r: (r.get('product_name') or '').lower(),
    'quantity':     lambda r: int(r.get('quantity') or 0),
    'gross_sales':  lambda r: float(r.get('gross_sales') or 0.0),
    'discount':     lambda r: float(r.get('discount') or 0.0),
    'net_sales':    lambda r: float(r.get('net_sales') or 0.0),
}


def _pos_sold_consolidated_default(row):
    return (
        (row.get('store_name') or '').lower(),
        -int(row.get('quantity') or 0),
        (row.get('product_name') or '').lower(),
    )


def _pos_sold_review_default(row):
    return (
        (row.get('product_name') or '').lower(),
        row.get('id') or 0,
        row.get('staged_index') or 0,
    )


def _pos_sold_apply_sort(rows, sortable, default_key):
    sortby = _pos_sold_param('sort')
    order = (_pos_sold_param('order_by') or 'asc').lower()
    rows = sorted(rows, key=default_key)
    if sortby in sortable:
        rows = sorted(rows, key=sortable[sortby], reverse=(order == 'desc'))
    return rows


def _pos_sold_param(name):
    value = request.form.get(name)
    if value is None or str(value).strip() == '':
        value = request.args.get(name)
    if value is None or str(value).strip() == '':
        return None
    return str(value).strip()


def _pos_sold_int(name):
    try:
        return int(_pos_sold_param(name))
    except (TypeError, ValueError):
        return None


def _pos_sold_date(value):
    try:
        return datetime.strptime(value, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None


def _pos_sold_num(value, cast):
    try:
        return cast(value or 0)
    except (TypeError, ValueError):
        return cast(0)

def _pos_sold_scope():
    from .views import _apply_store_scope_filter, _get_area_manager_cluster_ids
    allowed = _get_area_manager_cluster_ids(current_user)
    clusters = Cluster.query.order_by(Cluster.name.asc()).all()
    if allowed is not None:
        clusters = [c for c in clusters if int(c.id) in allowed]

    stores = Store.query.order_by(Store.name.asc()).all()
    store_scope = (_pos_sold_param('store_scope') or '').lower()
    if store_scope == 'starlink':
        stores = [s for s in stores if 'starlink' in (s.name or '').lower()]
    elif store_scope == 'official':
        stores = [s for s in stores if 'starlink' not in (s.name or '').lower()]
    else:
        stores = _apply_store_scope_filter(stores, request)

    if allowed is not None:
        stores = [s for s in stores if int(s.cluster_id or 0) in allowed]
    return allowed, clusters, stores


@api_handles.route('/pos_sold_filters', methods=['GET', 'POST'])
@login_required
def pos_sold_filters():
    if current_user.role not in POS_SOLD_ROLES:
        return {'type': 'error', 'message': 'Access denied.'}

    allowed, clusters, stores = _pos_sold_scope()
    warning = None
    if allowed is not None and not stores:
        warning = 'No stores are assigned to your clusters yet. Please contact your administrator.'

    today = datetime.today().date()
    return {
        'type': 'success',
        'clusters': [{'id': c.id, 'name': c.name} for c in clusters],
        'stores': [{'id': s.id, 'name': s.name, 'cluster_id': s.cluster_id} for s in stores],
        'can_edit': current_user.role not in POS_SOLD_READONLY_ROLES,
        'default_start_date': today.replace(day=1).strftime('%Y-%m-%d'),
        'today': today.strftime('%Y-%m-%d'),
        'warning': warning,
    }


@api_handles.route('/pos_sold_consolidated', methods=['GET', 'POST'])
@login_required
def pos_sold_consolidated():
    if current_user.role not in POS_SOLD_ROLES:
        return {'type': 'error', 'message': 'Access denied.'}

    allowed, clusters, stores = _pos_sold_scope()
    cluster_ids = {int(c.id) for c in clusters}
    cluster_id = _pos_sold_int('cluster_id')
    store_id = _pos_sold_int('store_id')
    
    try:
        per_page = int(request.form.get('rows') or request.args.get('rows') or 50)
    except (ValueError, TypeError):
        per_page = 50
        
    per_page = max(1, min(per_page, 500))

    try:
        page = int(request.form.get('page') or request.args.get('page') or 1)
    except (ValueError, TypeError):
        page = 1


    if not cluster_id:
        return {'type': 'error', 'message': 'Please select a cluster first.'}
    if allowed is not None and cluster_id not in allowed:
        return {'type': 'error', 'message': 'Selected cluster is not assigned to you.'}
    if cluster_id not in cluster_ids:
        return {'type': 'error', 'message': 'Selected cluster does not exist.'}

    start_date = _pos_sold_date(_pos_sold_param('start_date'))
    end_date = _pos_sold_date(_pos_sold_param('end_date'))
    if not start_date or not end_date:
        return {'type': 'error', 'message': 'Please select valid start and end dates.'}
    if start_date > end_date:
        start_date, end_date = end_date, start_date

    warning = None
    allowed_store_ids = {int(s.id) for s in stores if int(s.cluster_id or 0) == cluster_id}
    if store_id and store_id not in allowed_store_ids:
        warning = 'Selected store does not belong to the chosen cluster.'
        store_id = None

    alias_lookup = _get_product_alias_lookup()
    master_rows = ProductMaster.query.with_entities(ProductMaster.description, ProductMaster.category).all()
    master_category_by_name = {
        _normalize_product_text(description): (category or '').strip() or 'Uncategorized'
        for description, category in master_rows
        if _normalize_product_text(description)
    }

    pos_query = (
        db.session.query(
            Store.id.label('store_id'),
            Store.name.label('store_name'),
            Cluster.name.label('cluster_name'),
            PosSold.product_name.label('product_name'),
            DailyReport.report_date.label('report_date'),
            func.sum(PosSold.quantity).label('daily_qty'),
            func.sum(PosSold.gross_sales).label('daily_gross_sales'),
            func.sum(PosSold.discount).label('daily_discount'),
            func.sum(PosSold.net_sales).label('daily_net_sales'),
        )
        .join(DailyReport, DailyReport.id == PosSold.daily_report_id)
        .join(Store, Store.id == DailyReport.store_id)
        .outerjoin(Cluster, Cluster.id == Store.cluster_id)
        .filter(
            Store.cluster_id == cluster_id,
            DailyReport.report_date >= start_date,
            DailyReport.report_date <= end_date,
        )
    )
    if store_id:
        pos_query = pos_query.filter(Store.id == store_id)

    pos_rows = (
        pos_query
        .group_by(Store.id, Store.name, Cluster.name, PosSold.product_name, DailyReport.report_date)
        .order_by(Store.name.asc(), DailyReport.report_date.asc(), PosSold.product_name.asc())
        .all()
    )

    consolidated_map = {}
    for row in pos_rows:
        raw_name = (row.product_name or '').strip() or 'Unnamed Product'
        canonical_name = alias_lookup.get(_normalize_product_text(raw_name), raw_name)
        canonical_name = (canonical_name or '').strip() or 'Unnamed Product'
        row_store_id = int(row.store_id)

        bucket_key = (row_store_id, canonical_name.lower())
        if bucket_key not in consolidated_map:
            consolidated_map[bucket_key] = {
                'cluster_name': row.cluster_name or 'Unassigned',
                'store_id': row_store_id,
                'store_name': row.store_name or f'Store {row.store_id}',
                'product_name': canonical_name,
                'days_set': set(),
                'quantity': 0,
                'gross_sales': 0.0,
                'discount': 0.0,
                'net_sales': 0.0,
            }
        bucket = consolidated_map[bucket_key]
        bucket['days_set'].add(row.report_date.strftime('%Y-%m-%d') if row.report_date else '')
        bucket['quantity'] += int(row.daily_qty or 0)
        bucket['gross_sales'] += float(row.daily_gross_sales or 0.0)
        bucket['discount'] += float(row.daily_discount or 0.0)
        bucket['net_sales'] += float(row.daily_net_sales or 0.0)

    table_rows = [
        {
            'cluster_name': payload['cluster_name'],
            'store_id': payload['store_id'],
            'store_name': payload['store_name'],
            'product_name': payload['product_name'],
            'in_masterlist': _normalize_product_text(payload['product_name']) in master_category_by_name,
            'category': master_category_by_name.get(_normalize_product_text(payload['product_name']), 'Uncategorized'),
            'days_count': len([day for day in payload['days_set'] if day]),
            'quantity': int(payload['quantity'] or 0),
            'gross_sales': float(payload['gross_sales'] or 0.0),
            'discount': float(payload['discount'] or 0.0),
            'net_sales': float(payload['net_sales'] or 0.0),
        }
        for payload in consolidated_map.values()
    ]
    table_rows = _pos_sold_apply_sort(table_rows, POS_SOLD_CONSOLIDATED_SORT, _pos_sold_consolidated_default)

    summary = {
        'rows_count': len(table_rows),
        'stores_count': len({int(r['store_id']) for r in table_rows}),
        'total_qty': sum(r['quantity'] for r in table_rows),
        'total_gross_sales': sum(r['gross_sales'] for r in table_rows),
        'total_discount': sum(r['discount'] for r in table_rows),
        'total_net_sales': sum(r['net_sales'] for r in table_rows),
    }

    category_totals = {}
    for row in table_rows:
        category_name = (row.get('category') or '').strip() or 'Uncategorized'
        bucket = category_totals.get(category_name)
        if not bucket:
            parts = [part for part in category_name.replace('-', ' ').split() if part]
            if len(parts) >= 2:
                short_name = ''.join(part[0] for part in parts[:3]).upper()
            else:
                short_name = category_name[:4].upper()
            bucket = {
                'category': category_name,
                'short': short_name or 'UNC',
                'rows': 0,
                'quantity': 0,
                'net_sales': 0.0,
            }
            category_totals[category_name] = bucket
        bucket['rows'] += 1
        bucket['quantity'] += int(row.get('quantity') or 0)
        bucket['net_sales'] += float(row.get('net_sales') or 0.0)

    category_metrics = sorted(
        category_totals.values(),
        key=lambda item: (-int(item.get('quantity') or 0), (item.get('category') or '').lower()),
    )

    total_results = len(table_rows)
    total_pages = math.ceil(total_results / per_page) if total_results > 0 else 1
    page = max(1, min(page, total_pages))

    return {
        'type': 'success',
        'data': table_rows[(page - 1) * per_page: page * per_page],
        'summary': summary,
        'category_metrics': category_metrics,
        'start_date': start_date.strftime('%Y-%m-%d'),
        'end_date': end_date.strftime('%Y-%m-%d'),
        'warning': warning,
        'current_page': page,
        'total_pages': total_pages,
        'total_results': total_results,
    }


@api_handles.route('/pos_sold_review', methods=['GET', 'POST'])
@login_required
def pos_sold_review():
    if current_user.role not in POS_SOLD_ROLES:
        return {'type': 'error', 'message': 'Access denied.'}

    allowed, clusters, stores = _pos_sold_scope()
    store_id = _pos_sold_int('review_store_id')
    review_date = _pos_sold_date(_pos_sold_param('review_date')) or datetime.today().date()

    if not store_id:
        return {'type': 'error', 'message': 'Please select a store first.'}

    store = Store.query.get(store_id)
    if not store:
        return {'type': 'error', 'message': 'Selected review store does not exist.'}
    if allowed is not None and int(store.cluster_id or 0) not in allowed:
        return {'type': 'error', 'message': 'Selected review store is not assigned to you.'}

    report = DailyReport.query.filter_by(store_id=store_id, report_date=review_date).first()
    rows = []
    is_staged = False
    staging_id = None

    if report:
        pos_rows = (
            PosSold.query
            .filter_by(daily_report_id=report.id)
            .order_by(PosSold.product_name.asc(), PosSold.id.asc())
            .all()
        )
        rows = [
            {
                'id': r.id,
                'staged_index': None,
                'product_name': r.product_name,
                'quantity': int(r.quantity or 0),
                'gross_sales': float(r.gross_sales or 0.0),
                'discount': float(r.discount or 0.0),
                'net_sales': float(r.net_sales or 0.0),
            }
            for r in pos_rows
        ]

    if not rows:
        staging = PosSoldStaging.query.filter_by(store_id=store_id, report_date=review_date).first()
        if staging:
            try:
                staged_items = json.loads(staging.items_json or '[]')
            except (TypeError, ValueError):
                staged_items = []
            if isinstance(staged_items, list):
                rows = [
                    {
                        'id': None,
                        'staged_index': index,
                        'product_name': str(item.get('product_name') or '').strip(),
                        'quantity': _pos_sold_num(item.get('quantity'), int),
                        'gross_sales': _pos_sold_num(item.get('gross_sales'), float),
                        'discount': _pos_sold_num(item.get('discount'), float),
                        'net_sales': _pos_sold_num(item.get('net_sales'), float),
                    }
                    for index, item in enumerate(staged_items)
                    if isinstance(item, dict) and str(item.get('product_name') or '').strip()
                ]
                rows = _pos_sold_apply_sort(rows, POS_SOLD_REVIEW_SORT, _pos_sold_review_default)
                is_staged = True
                staging_id = staging.id

    return {
        'type': 'success',
        'data': rows,
        'summary': {
            'rows_count': len(rows),
            'total_qty': sum(r['quantity'] for r in rows),
            'total_gross_sales': sum(r['gross_sales'] for r in rows),
            'total_discount': sum(r['discount'] for r in rows),
            'total_net_sales': sum(r['net_sales'] for r in rows),
        },
        'review_date': review_date.strftime('%Y-%m-%d'),
        'report_id': report.id if report else None,
        'is_staged': is_staged,
        'staging_id': staging_id,
        'can_edit': current_user.role not in POS_SOLD_READONLY_ROLES,
    }
    
# ================================
# POS Sold Section End
# ================================
 
 
# ================================
# Delivery Section Start
# ================================
DELIVERY_ROLES = ('Superadmin', 'Admin', 'General Manager', 'Auditor', 'Area Manager')
DELIVERY_READONLY_ROLES = ('Auditor', 'Area Manager')

DELIVERY_REVIEW_SORT = {
    'rso_no':            func.lower(func.coalesce(RsoDelivery.rso_no, '')),
    'product_name':      func.lower(RsoDelivery.product_name),
    'quantity':          RsoDelivery.quantity,
    'received_quantity': func.coalesce(RsoDelivery.received_quantity, RsoDelivery.quantity),
    'upload_source':     func.lower(func.coalesce(RsoDelivery.upload_source, 'delivery')),
    'reviewed_date':     RsoDelivery.delivery_reviewed_date,
}


def _delivery_per_page():
    try:
        value = int(request.form.get('rows') or request.args.get('rows') or 50)
    except (ValueError, TypeError):
        value = 50
    return max(1, min(value, 500))


def _delivery_order_clauses(sort_map, tie_breakers):
    sortby = _pos_sold_param('sort')
    order = (_pos_sold_param('order_by') or 'asc').lower()
    clauses = [asc(col) for col in tie_breakers]
    if sortby in sort_map:
        column = sort_map[sortby]
        primary = desc(column) if order == 'desc' else asc(column)
        clauses = [primary] + clauses
    return clauses


@api_handles.route('/delivery_filters', methods=['GET', 'POST'])
@login_required
def delivery_filters():
    if current_user.role not in DELIVERY_ROLES:
        return {'type': 'error', 'message': 'Access denied.'}

    allowed, clusters, stores = _pos_sold_scope()
    warning = None
    if allowed is not None and not stores:
        warning = 'No stores are assigned to your clusters yet. Please contact your administrator.'

    today = datetime.today().date()
    return {
        'type': 'success',
        'clusters': [{'id': c.id, 'name': c.name} for c in clusters],
        'stores': [{'id': s.id, 'name': s.name, 'cluster_id': s.cluster_id} for s in stores],
        'can_edit': current_user.role not in DELIVERY_READONLY_ROLES,
        'default_start_date': today.replace(day=1).strftime('%Y-%m-%d'),
        'today': today.strftime('%Y-%m-%d'),
        'warning': warning,
    }


@api_handles.route('/delivery_consolidated', methods=['GET', 'POST'])
@login_required
def delivery_consolidated():
    if current_user.role not in DELIVERY_ROLES:
        return {'type': 'error', 'message': 'Access denied.'}

    allowed, clusters, stores = _pos_sold_scope()
    cluster_ids = {int(c.id) for c in clusters}
    cluster_id = _pos_sold_int('cluster_id')
    store_id = _pos_sold_int('store_id')
    per_page = _delivery_per_page()

    try:
        page = int(request.form.get('page') or request.args.get('page') or 1)
    except (ValueError, TypeError):
        page = 1

    if not cluster_id:
        return {'type': 'error', 'message': 'Please select a cluster first.'}
    if allowed is not None and cluster_id not in allowed:
        return {'type': 'error', 'message': 'Selected cluster is not assigned to you.'}
    if cluster_id not in cluster_ids:
        return {'type': 'error', 'message': 'Selected cluster does not exist.'}

    start_date = _pos_sold_date(_pos_sold_param('start_date'))
    end_date = _pos_sold_date(_pos_sold_param('end_date'))
    if not start_date or not end_date:
        return {'type': 'error', 'message': 'Please select valid start and end dates.'}
    if start_date > end_date:
        start_date, end_date = end_date, start_date

    warning = None
    allowed_store_ids = {int(s.id) for s in stores if int(s.cluster_id or 0) == cluster_id}
    if store_id and store_id not in allowed_store_ids:
        warning = 'Selected store does not belong to the chosen cluster.'
        store_id = None

    grouped_query = (
        db.session.query(
            Store.id.label('store_id'),
            Store.name.label('store_name'),
            Cluster.name.label('cluster_name'),
            RsoDelivery.product_name.label('product_name'),
            RsoDelivery.report_date.label('report_date'),
            RsoDelivery.upload_source.label('upload_source'),
            func.count(RsoDelivery.id).label('entry_count'),
            func.sum(RsoDelivery.quantity).label('total_qty'),
            func.sum(func.coalesce(RsoDelivery.received_quantity, RsoDelivery.quantity)).label('total_received_qty'),
            func.max(case((RsoDelivery.rso_no == 'Manual Entry', 1), else_=0)).label('manual_entry_count'),
            func.max(RsoDelivery.manual_note).label('manual_note'),
        )
        .join(Store, Store.id == RsoDelivery.store_id)
        .outerjoin(Cluster, Cluster.id == Store.cluster_id)
        .filter(
            Store.cluster_id == cluster_id,
            RsoDelivery.report_date >= start_date,
            RsoDelivery.report_date <= end_date,
        )
    )
    if store_id:
        grouped_query = grouped_query.filter(Store.id == store_id)

    grouped = (
        grouped_query
        .group_by(Store.id, Store.name, Cluster.name, RsoDelivery.product_name, RsoDelivery.report_date, RsoDelivery.upload_source)
        .subquery()
    )

    total_results = db.session.query(func.count()).select_from(grouped).scalar() or 0
    totals = (
        db.session.query(
            func.count(func.distinct(grouped.c.store_id)),
            func.coalesce(func.sum(grouped.c.total_qty), 0),
            func.coalesce(func.sum(grouped.c.total_received_qty), 0),
        )
        .select_from(grouped)
        .one()
    )

    total_pages = math.ceil(total_results / per_page) if total_results > 0 else 1
    page = max(1, min(page, total_pages))

    sort_map = {
        'store_name':        func.lower(grouped.c.store_name),
        'report_date':       grouped.c.report_date,
        'product_name':      func.lower(grouped.c.product_name),
        'upload_source':     func.lower(func.coalesce(grouped.c.upload_source, 'delivery')),
        'entry_count':       grouped.c.entry_count,
        'quantity':          grouped.c.total_qty,
        'received_quantity': grouped.c.total_received_qty,
    }
    tie_breakers = [
        func.lower(grouped.c.store_name),
        grouped.c.report_date,
        func.lower(grouped.c.product_name),
        func.lower(func.coalesce(grouped.c.upload_source, '')),
    ]

    delivery_rows = (
        db.session.query(grouped)
        .order_by(*_delivery_order_clauses(sort_map, tie_breakers))
        .limit(per_page)
        .offset((page - 1) * per_page)
        .all()
    )

    data = [
        {
            'cluster_name': row.cluster_name or 'Unassigned',
            'store_id': int(row.store_id),
            'store_name': row.store_name or f'Store {row.store_id}',
            'report_date': row.report_date.strftime('%Y-%m-%d') if row.report_date else None,
            'product_name': (row.product_name or '').strip() or 'Unnamed Product',
            'upload_source': row.upload_source or 'delivery',
            'has_manual': bool(row.manual_entry_count),
            'manual_note': row.manual_note,
            'entry_count': int(row.entry_count or 0),
            'quantity': int(row.total_qty or 0),
            'received_quantity': int(row.total_received_qty or 0),
        }
        for row in delivery_rows
    ]

    return {
        'type': 'success',
        'data': data,
        'summary': {
            'rows_count': int(total_results),
            'stores_count': int(totals[0] or 0),
            'total_qty': int(totals[1] or 0),
            'total_received_qty': int(totals[2] or 0),
        },
        'start_date': start_date.strftime('%Y-%m-%d'),
        'end_date': end_date.strftime('%Y-%m-%d'),
        'warning': warning,
        'current_page': page,
        'total_pages': total_pages,
        'total_results': int(total_results),
    }


@api_handles.route('/delivery_review', methods=['GET', 'POST'])
@login_required
def delivery_review():
    if current_user.role not in DELIVERY_ROLES:
        return {'type': 'error', 'message': 'Access denied.'}

    allowed, clusters, stores = _pos_sold_scope()
    store_id = _pos_sold_int('review_store_id')
    review_date = _pos_sold_date(_pos_sold_param('review_date')) or datetime.today().date()

    if not store_id:
        return {'type': 'error', 'message': 'Please select a store first.'}

    store = Store.query.get(store_id)
    if not store:
        return {'type': 'error', 'message': 'Selected review store does not exist.'}
    if allowed is not None and int(store.cluster_id or 0) not in allowed:
        return {'type': 'error', 'message': 'Selected review store is not assigned to you.'}

    tie_breakers = [RsoDelivery.rso_no, RsoDelivery.product_name, RsoDelivery.id]
    review_rows = (
        RsoDelivery.query
        .filter_by(store_id=store_id, report_date=review_date)
        .order_by(*_delivery_order_clauses(DELIVERY_REVIEW_SORT, tie_breakers))
        .all()
    )

    rows = []
    for r in review_rows:
        raw_received = r.received_quantity
        rows.append({
            'id': r.id,
            'rso_no': r.rso_no,
            'product_name': r.product_name,
            'is_manual': (r.rso_no or '').strip().lower() == 'manual entry',
            'manual_note': r.manual_note,
            'quantity': int(r.quantity or 0),
            'received_quantity': int(raw_received if raw_received is not None else (r.quantity or 0)),
            'received_quantity_raw': int(raw_received) if raw_received is not None else None,
            'upload_source': r.upload_source or 'delivery',
            'reviewed_date': r.delivery_reviewed_date.strftime('%Y-%m-%d') if r.delivery_reviewed_date else None,
        })

    return {
        'type': 'success',
        'data': rows,
        'summary': {
            'rows_count': len(rows),
            'total_qty': sum(r['quantity'] for r in rows),
            'total_received_qty': sum(r['received_quantity'] for r in rows),
        },
        'review_date': review_date.strftime('%Y-%m-%d'),
        'can_edit': current_user.role not in DELIVERY_READONLY_ROLES,
    }

# ================================
# Delivery Section End
# ================================ 


# ================================
# Charge Slips Section Start
# ================================ 
CHARGE_SLIP_ROLES = ('Superadmin', 'Admin', 'Inventory Staff')


def _charge_slip_param(name):
    value = (request.form.get(name) or request.args.get(name) or '').strip()
    return '' if value.lower() in ('undefined', 'null') else value


def _charge_slip_date(value):
    try:
        return datetime.strptime(value, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return None


@api_handles.route('/charge_slips', methods=['GET', 'POST'])
@login_required
def charge_slips_list():
    if current_user.role not in CHARGE_SLIP_ROLES:
        return {'type': 'error', 'message': 'Access denied.'}

    try:
        page = int(request.form.get('page') or request.args.get('page') or 1)
    except (ValueError, TypeError):
        page = 1

    try:
        per_page = int(request.form.get('rows') or request.args.get('rows') or 20)
    except (ValueError, TypeError):
        per_page = 20
    per_page = max(1, min(per_page, 200))

    selected_date = _charge_slip_date(_charge_slip_param('date'))
    search_query = _charge_slip_param('search').lower()
    charge_type_filter = _charge_slip_param('charge_type').lower()
    status_filter = _charge_slip_param('status').lower()
    try:
        store_id = int(_charge_slip_param('store_id') or 0)
    except ValueError:
        store_id = 0

    store_expr = func.coalesce(Store.name, TafTransfer.transfer_from)
    type_expr = func.coalesce(func.nullif(func.trim(TafTransfer.charge_type), ''), 'Charge')
    status_expr = func.coalesce(func.nullif(func.trim(TafTransfer.status), ''), 'Pending')
    items_expr = (
        db.session.query(func.count(TafTransferItem.id))
        .filter(TafTransferItem.transfer_id == TafTransfer.id)
        .correlate(TafTransfer)
        .scalar_subquery()
    )

    query = (
        db.session.query(
            TafTransfer.id.label('id'),
            TafTransfer.transaction_date.label('transaction_date'),
            TafTransfer.control_no.label('control_no'),
            store_expr.label('store_name'),
            TafTransfer.customer_name.label('customer_name'),
            type_expr.label('charge_type'),
            items_expr.label('items_count'),
            TafTransfer.grand_total.label('grand_total'),
            TafTransfer.discount_percent.label('discount_percent'),
            TafTransfer.net_total.label('net_total'),
            status_expr.label('status'),
        )
        .outerjoin(Store, TafTransfer.store_id == Store.id)
        .filter(func.lower(func.trim(TafTransfer.transaction_type)) == 'charge slip')
    )

    if selected_date:
        query = query.filter(TafTransfer.transaction_date == selected_date)

    if search_query:
        like_query = f'%{search_query}%'
        query = query.filter(or_(
            func.lower(TafTransfer.control_no).like(like_query),
            func.lower(TafTransfer.customer_name).like(like_query),
            func.lower(TafTransfer.prepared_by_name).like(like_query),
            func.lower(TafTransfer.approved_by_name).like(like_query),
            func.lower(TafTransfer.received_by_name).like(like_query),
            func.lower(Store.name).like(like_query),
        ))

    if charge_type_filter:
        query = query.filter(func.lower(func.trim(TafTransfer.charge_type)) == charge_type_filter)

    if status_filter:
        query = query.filter(func.lower(status_expr) == status_filter)

    if store_id:
        query = query.filter(TafTransfer.store_id == store_id)

    sort_columns = {
        'transaction_date': TafTransfer.transaction_date,
        'control_no': TafTransfer.control_no,
        'store_name': store_expr,
        'customer_name': TafTransfer.customer_name,
        'charge_type': type_expr,
        'items_count': items_expr,
        'grand_total': TafTransfer.grand_total,
        'discount_percent': TafTransfer.discount_percent,
        'net_total': TafTransfer.net_total,
        'status': status_expr,
    }
    sort_column = sort_columns.get(_charge_slip_param('sort'))
    if sort_column is None:
        order_clauses = [TafTransfer.transaction_date.desc(), TafTransfer.id.desc()]
    else:
        ascending = _charge_slip_param('order_by').lower() == 'asc'
        order_clauses = [sort_column.asc() if ascending else sort_column.desc(), TafTransfer.id.desc()]
    query = query.order_by(*order_clauses)

    total_results = (
        query.order_by(None)
        .with_entities(func.count(TafTransfer.id))
        .scalar()
    ) or 0
    total_pages = math.ceil(total_results / per_page) if total_results > 0 else 1
    page = max(1, min(page, total_pages))

    rows = query.offset((page - 1) * per_page).limit(per_page).all()

    data = [
        {
            'id': int(row.id),
            'transaction_date': row.transaction_date.strftime('%Y-%m-%d') if row.transaction_date else '',
            'date_label': row.transaction_date.strftime('%b %d, %Y') if row.transaction_date else '',
            'control_no': row.control_no or '',
            'store_name': row.store_name or '-',
            'customer_name': row.customer_name or '',
            'charge_type': row.charge_type,
            'items_count': int(row.items_count or 0),
            'grand_total': float(row.grand_total or 0.0),
            'discount_percent': float(row.discount_percent or 0.0),
            'net_total': float(row.net_total or 0.0),
            'status': row.status,
        }
        for row in rows
    ]

    net_amount_expr = case(
        (func.coalesce(TafTransfer.net_total, 0) != 0, TafTransfer.net_total),
        else_=func.coalesce(TafTransfer.grand_total, 0),
    )
    stats = (
        db.session.query(
            func.count(TafTransfer.id),
            func.coalesce(func.sum(net_amount_expr), 0),
            func.coalesce(func.sum(case(
                (func.lower(func.trim(TafTransfer.charge_type)) == 'spoilage', 1),
                else_=0,
            )), 0),
        )
        .filter(func.lower(func.trim(TafTransfer.transaction_type)) == 'charge slip')
        .one()
    )
    

    
    return {
        'type': 'success',
        'data': data,
        'summary': {
            'total_count': int(stats[0] or 0),
            'total_net_amount': float(stats[1] or 0.0),
            'total_spoilage_count': int(stats[2] or 0),
        },
        'current_page': page,
        'total_pages': total_pages,
        'total_results': total_results,
    }


@api_handles.route('/charge_slips_filters', methods=['GET', 'POST'])
@login_required
def charge_slips_filters():
    if current_user.role not in CHARGE_SLIP_ROLES:
        return {'type': 'error', 'message': 'Access denied.'}

    stores = Store.query.order_by(Store.name.asc()).all()
    return {
        'type': 'success',
        'stores': [{'id': int(s.id), 'name': s.name or f'Store {s.id}'} for s in stores],
    }


# ================================
# Charge Slips Section End
# ================================ 
 

# ================================
# TAF v2 Section Start
# ================================ 
TAF_LIST_ROLES = ('Superadmin', 'Admin', 'Auditor', 'Area Manager')
TAF_LIST_MANAGE_ROLES = ('Superadmin', 'Admin')


def _taf_list_param(name):
    value = (request.form.get(name) or request.args.get(name) or '').strip()
    return '' if value.lower() in ('undefined', 'null') else value


@api_handles.route('/taf_transfers', methods=['GET', 'POST'])
@login_required
def taf_transfers_list():
    if current_user.role not in TAF_LIST_ROLES:
        return {'type': 'error', 'message': 'Access denied.'}

    try:
        page = int(request.form.get('page') or request.args.get('page') or 1)
    except (ValueError, TypeError):
        page = 1

    try:
        per_page = int(request.form.get('rows') or request.args.get('rows') or 20)
    except (ValueError, TypeError):
        per_page = 20
    per_page = max(1, min(per_page, 200))

    search_query = _taf_list_param('search').lower()
    type_filter = _taf_list_param('type').lower()
    status_filter = _taf_list_param('status').lower()
    try:
        store_id = int(_taf_list_param('store_id') or 0)
    except ValueError:
        store_id = 0

    type_expr = case(
        (TafTransfer.transaction_type == 'Supplies Transfer', 'EGI Plant Transfer'),
        else_=TafTransfer.transaction_type,
    )
    status_expr = func.coalesce(func.nullif(func.trim(TafTransfer.status), ''), 'Pending')
    items_expr = (
        db.session.query(func.count(TafTransferItem.id))
        .filter(TafTransferItem.transfer_id == TafTransfer.id)
        .correlate(TafTransfer)
        .scalar_subquery()
    )

    query = (
        db.session.query(
            TafTransfer.id.label('id'),
            TafTransfer.transaction_date.label('transaction_date'),
            TafTransfer.control_no.label('control_no'),
            type_expr.label('transaction_type'),
            TafTransfer.transfer_from.label('transfer_from'),
            TafTransfer.transfer_to.label('transfer_to'),
            items_expr.label('items_count'),
            TafTransfer.grand_total.label('grand_total'),
            status_expr.label('status'),
            Store.name.label('store_name'),
        )
        .outerjoin(Store, TafTransfer.store_id == Store.id)
        .filter(func.lower(func.trim(TafTransfer.transaction_type)) != 'charge slip')
    )

    if search_query:
        like_query = f'%{search_query}%'
        query = query.filter(or_(
            func.lower(TafTransfer.control_no).like(like_query),
            func.lower(TafTransfer.transaction_type).like(like_query),
            func.lower(TafTransfer.transfer_from).like(like_query),
            func.lower(TafTransfer.transfer_to).like(like_query),
            func.lower(Store.name).like(like_query),
        ))

    if type_filter:
        type_values = [type_filter]
        if type_filter == 'egi plant transfer':
            type_values.append('supplies transfer')
        query = query.filter(func.lower(func.trim(TafTransfer.transaction_type)).in_(type_values))

    if status_filter:
        query = query.filter(func.lower(status_expr) == status_filter)

    if store_id:
        query = query.filter(TafTransfer.store_id == store_id)

    sort_columns = {
        'transaction_date': TafTransfer.transaction_date,
        'control_no': TafTransfer.control_no,
        'transaction_type': type_expr,
        'transfer_from': TafTransfer.transfer_from,
        'transfer_to': TafTransfer.transfer_to,
        'items_count': items_expr,
        'grand_total': TafTransfer.grand_total,
        'status': status_expr,
        'store_name': Store.name,
    }
    sort_column = sort_columns.get(_taf_list_param('sort'))
    if sort_column is None:
        order_clauses = [TafTransfer.transaction_date.desc(), TafTransfer.id.desc()]
    else:
        ascending = _taf_list_param('order_by').lower() == 'asc'
        order_clauses = [sort_column.asc() if ascending else sort_column.desc(), TafTransfer.id.desc()]
    query = query.order_by(*order_clauses)

    total_results = (
        query.order_by(None)
        .with_entities(func.count(TafTransfer.id))
        .scalar()
    ) or 0
    total_pages = math.ceil(total_results / per_page) if total_results > 0 else 1
    page = max(1, min(page, total_pages))

    rows = query.offset((page - 1) * per_page).limit(per_page).all()

    data = [
        {
            'id': int(row.id),
            'transaction_date': row.transaction_date.strftime('%Y-%m-%d') if row.transaction_date else '',
            'date_label': row.transaction_date.strftime('%b %d, %Y') if row.transaction_date else '',
            'control_no': row.control_no or '',
            'transaction_type': row.transaction_type or '',
            'transfer_from': row.transfer_from or '',
            'transfer_to': row.transfer_to or '',
            'items_count': int(row.items_count or 0),
            'grand_total': float(row.grand_total or 0.0),
            'status': row.status,
            'store_name': row.store_name or '-',
        }
        for row in rows
    ]

    stats = (
        db.session.query(
            func.count(TafTransfer.id),
            func.coalesce(func.sum(case(
                (func.lower(status_expr) == 'pending', 1),
                else_=0,
            )), 0),
        )
        .filter(func.lower(func.trim(TafTransfer.transaction_type)) != 'charge slip')
        .one()
    )
    total_transfers = int(stats[0] or 0)
    pending_transfers = int(stats[1] or 0)

    return {
        'type': 'success',
        'data': data,
        'summary': {
            'total_transfers': total_transfers,
            'pending_transfers': pending_transfers,
            'received_transfers': max(0, total_transfers - pending_transfers),
        },
        'can_manage': current_user.role in TAF_LIST_MANAGE_ROLES,
        'current_page': page,
        'total_pages': total_pages,
        'total_results': total_results,
    }


@api_handles.route('/taf_transfers_filters', methods=['GET', 'POST'])
@login_required
def taf_transfers_filters():
    if current_user.role not in TAF_LIST_ROLES:
        return {'type': 'error', 'message': 'Access denied.'}

    stores = Store.query.order_by(Store.name.asc()).all()
    return {
        'type': 'success',
        'stores': [{'id': int(s.id), 'name': s.name or f'Store {s.id}'} for s in stores],
    }

# ================================
# TAF v2 Section End
# ================================ 
 

 
# ================================
# TAF edit Start
# ================================ 
TAF_EDIT_ROLES = ('Superadmin', 'Admin', 'Inventory Staff')


def _taf_edit_denied():
    if current_user.role not in TAF_EDIT_ROLES:
        return {'type': 'error', 'message': 'Access denied.'}
    return None


def _taf_store_for(transfer):
    return transfer.store or Store.query.filter_by(name=transfer.transfer_from).first()


def _taf_product_price_map(transfer):
    product_rows = (
        ProductMaster.query
        .filter(ProductMaster.description.isnot(None))
        .order_by(ProductMaster.description.asc())
        .all()
    )
    store_obj = _taf_store_for(transfer)
    store_group = store_obj.store_group if store_obj else '10_percent'
    product_names = []
    price_map = {}
    for row in product_rows:
        p_name = str(getattr(row, 'description', '') or '').strip()
        if not p_name:
            continue
        if p_name not in product_names:
            product_names.append(p_name)
        price_val = Store.price_for_product(row, store_group)
        if price_val is None or price_val == 0.0:
            price_val = getattr(row, 'tp', 0.0)
        price_map[p_name] = float(price_val or 0.0)
    return product_names, price_map


@api_handles.route('/taf/get/<int:transfer_id>', methods=['GET', 'POST'])
@login_required
def get_taf_edit(transfer_id):
    denied = _taf_edit_denied()
    if denied:
        return denied

    transfer = TafTransfer.query.options(selectinload(TafTransfer.items)).get(transfer_id)
    if not transfer:
        return {'type': 'error', 'message': 'Transfer not found.'}

    product_names, price_map = _taf_product_price_map(transfer)
    return {
        'type': 'success',
        'transfer': {
            'id': transfer.id,
            'control_no': transfer.control_no,
            'transaction_date': transfer.transaction_date.strftime('%Y-%m-%d') if transfer.transaction_date else '',
            'transaction_type': transfer.transaction_type,
            'transfer_from': transfer.transfer_from,
            'transfer_to': transfer.transfer_to,
            'customer_name': transfer.customer_name,
            'charge_type': transfer.charge_type,
            'discount_percent': transfer.discount_percent,
            'approved_by_name': transfer.approved_by_name,
            'prepared_by_name': transfer.prepared_by_name,
            'received_by_name': transfer.received_by_name,
            'status': transfer.status,
            'grand_total': transfer.grand_total,
            'net_total': transfer.net_total,
        },
        'items': [
            {
                'id': item.id,
                'item_name': item.item_name,
                'unit_cost': item.unit_cost,
                'quantity': item.quantity,
                'received_quantity': item.received_quantity,
                'short_over_qty': item.short_over_qty,
                'line_total': item.line_total,
                'remarks': item.remarks,
            }
            for item in transfer.items
        ],
        'stores': [{'id': s.id, 'name': s.name} for s in Store.query.order_by(Store.name.asc()).all()],
        'product_names': product_names,
        'product_price_map': price_map,
    }


@api_handles.route('/taf/update/<int:transfer_id>', methods=['POST'])
@login_required
def update_taf_edit(transfer_id):
    denied = _taf_edit_denied()
    if denied:
        return denied

    transfer = TafTransfer.query.options(selectinload(TafTransfer.items)).get(transfer_id)
    if not transfer:
        return {'type': 'error', 'message': 'Transfer not found.'}

    try:
        new_date = datetime.strptime(request.form.get('transaction_date') or '', '%Y-%m-%d').date()
    except ValueError:
        return {'type': 'error', 'message': 'A valid transaction date is required.'}

    try:
        from .views import _sync_taf_csi_inventory_for_store_date

        old_store = _taf_store_for(transfer)
        old_date = transfer.transaction_date
        old_charge_type = str(transfer.charge_type or 'Charge').strip()
        old_transaction_type = str(transfer.transaction_type or '').strip()

        _reverse_inventory_trans_quantities(transfer)
        transfer.transaction_date = new_date
        transfer.control_no = (request.form.get('control_no') or '').strip()
        transfer.transaction_type = (request.form.get('transaction_type') or '').strip()

        if transfer.transaction_type == 'Charge Slip':
            transfer.transfer_to = 'Charge Slip'
            transfer.customer_name = (request.form.get('customer_name') or '').strip()
            transfer.charge_type = (request.form.get('charge_type') or 'Charge').strip()
            try:
                transfer.discount_percent = max(0.0, float(request.form.get('discount_percent') or 0))
            except ValueError:
                transfer.discount_percent = 0.0
            transfer.approved_by_name = (request.form.get('approved_by_name') or '').strip() or None
        else:
            transfer_to = (request.form.get('transfer_to') or '').strip()
            if transfer.transaction_type == 'Wastage Transfer':
                transfer_to = 'Main Office'
            elif transfer.transaction_type in ('EGI Plant Transfer', 'Supplies Transfer'):
                transfer_to = 'EGI Plant'
            transfer.transfer_to = transfer_to

        transfer.prepared_by_name = (request.form.get('prepared_by_name') or '').strip()
        transfer.received_by_name = (request.form.get('received_by_name') or '').strip() or None
        transfer.status = (request.form.get('status') or 'Pending').strip()

        item_ids = request.form.getlist('item_id[]')
        item_names = request.form.getlist('item_name[]')
        unit_costs = request.form.getlist('unit_cost[]')
        quantities = request.form.getlist('quantity[]') or request.form.getlist('qty[]')
        received_quantities = request.form.getlist('received_quantity[]')
        remarks = request.form.getlist('remarks[]')
        existing_items = {str(item.id): item for item in transfer.items}
        kept_ids = set()
        grand_total = 0.0

        for index, item_name in enumerate(item_names):
            item_name = item_name.strip()
            if not item_name:
                continue
            item_id = item_ids[index] if index < len(item_ids) else ''
            item = existing_items.get(item_id) or TafTransferItem(transfer=transfer)
            if item.id:
                kept_ids.add(item.id)
            try:
                unit_cost = max(0.0, float(unit_costs[index])) if index < len(unit_costs) and unit_costs[index] else 0.0
            except (ValueError, TypeError):
                unit_cost = 0.0
            try:
                quantity = max(0, int(quantities[index])) if index < len(quantities) and quantities[index] else 0
            except (ValueError, TypeError):
                quantity = 0

            received_raw = received_quantities[index].strip() if index < len(received_quantities) else ''
            item.item_name = item_name
            item.unit_cost = unit_cost
            item.quantity = quantity
            item.received_quantity = max(0, int(received_raw)) if received_raw else None
            item.short_over_qty = (item.received_quantity - quantity) if item.received_quantity is not None else 0
            item.line_total = unit_cost * quantity
            item.remarks = remarks[index].strip() if index < len(remarks) else None
            grand_total += item.line_total

        for old_item in list(transfer.items):
            if old_item.id and old_item.id not in kept_ids:
                db.session.delete(old_item)

        transfer.grand_total = grand_total
        if transfer.transaction_type == 'Charge Slip':
            discount_amount = grand_total * ((transfer.discount_percent or 0.0) / 100.0)
            transfer.net_total = max(0.0, grand_total - discount_amount)

        db.session.flush()

        if old_transaction_type == 'Charge Slip' and old_store and old_date:
            if old_date != transfer.transaction_date or old_charge_type != transfer.charge_type or transfer.transaction_type != 'Charge Slip':
                if old_charge_type == 'Spoilage':
                    _sync_taf_wastage_inventory_for_store_date(old_store, old_date)
                else:
                    _sync_taf_csi_inventory_for_store_date(old_store, old_date)

        _apply_inventory_trans_quantities(transfer)

        try:
            log_audit_event(
                action='taf.edit', entity_type='TafTransfer', entity_id=transfer.id,
                reason=f'Admin edited TAF transfer {transfer.control_no}',
                details={'control_no': transfer.control_no, 'item_count': len(item_names)},
            )
        except Exception:
            pass

        db.session.commit()
        return {
            'type': 'success',
            'message': 'TAF updated successfully.',
            'next': 'charge_slips' if transfer.transaction_type == 'Charge Slip' else 'taf',
        }
    except Exception as exc:
        db.session.rollback()
        return {'type': 'error', 'message': f'Unable to update TAF: {str(exc)}'}

 
# ================================
# TAF edit END
# ================================ 





# ================================
# Users Section Start
# ================================

_common_file = Path(__file__).parent / 'common_passwords_.txt'
if _common_file.exists():
    COMMON_PASSWORDS = [l.strip().lower() for l in _common_file.read_text(encoding='utf-8').splitlines() if l.strip()]
else:
    COMMON_PASSWORDS = ['password', 'qwerty', 'letmein', 'welcome', 'admin', 'iloveyou', 'monkey', 'dragon', 'football', 'abc123']
COMMON_SET = set(COMMON_PASSWORDS)



def is_common_password(password):
    lowered = password.lower()
    core = re.sub(r'[^a-z]+$', '', lowered).translate(LEET)
    core = re.sub(r'^[^a-z]+', '', core)

    candidates = {lowered, lowered.translate(LEET), core}
    candidates.discard('')

    if any(c in COMMON_SET for c in candidates):
        return True
    return any(get_close_matches(c, COMMON_PASSWORDS, n=1, cutoff=0.85) for c in candidates if len(c) >= 4)
    
    

@api_handles.route('/users', methods=['POST', 'GET'])
@login_required
def api_users():
    if not _can_manage_users():
        return {'type': 'error', 'message': 'Access denied. Only Admin or Superadmin can access this page.'}, 403

    try:
        current_page = int(request.form.get('page') or request.args.get('page') or 1)
    except (ValueError, TypeError):
        current_page = 1

    per_page = post_per_page

    query = User.query.options(
        selectinload(User.assigned_stores),
        selectinload(User.assigned_clusters),
        selectinload(User.managed_stores),
        selectinload(User.managed_clusters),
    )

    # -- Search -----------------------------------------------
    search = request.form.get('search')
    if search:
        pattern = f'%{search}%'
        query = query.filter(
            or_(
                User.full_name.ilike(pattern),
                User.username.ilike(pattern),
                User.email.ilike(pattern),
                User.role.ilike(pattern),
            )
        )

    # -- Sorting ----------------------------------------------
    sortby = request.form.get('sort')
    order = request.form.get('order_by', 'asc').lower()

    sortable_columns = {
        'id':         User.id,
        'full_name':  User.full_name,
        'username':   User.username,
        'email':      User.email,
        'role':       User.role,
        'date_added': User.date_added,
    }

    if sortby in sortable_columns:
        sort_col = sortable_columns[sortby]
        query = query.order_by(desc(sort_col) if order == 'desc' else asc(sort_col))
    else:
        query = query.order_by(User.date_added.desc(), User.id.desc())

    # -- Pagination -------------------------------------------
    pagination = query.paginate(page=current_page, per_page=per_page, error_out=False)
    results      = pagination.items
    total_pages  = pagination.pages
    total_results = pagination.total

    # -- Serialize --------------------------------------------
    user_list = []
    for u in results:
        # assigned store display — mirrors the Jinja logic
        if u.role == 'Store Manager':
            managed_store = u.managed_stores[0].name if u.managed_stores else None
        else:
            managed_store = None

        if u.role == 'Cluster Manager':
            managed_cluster = u.managed_clusters[0].name if u.managed_clusters else None
        else:
            managed_cluster = None

        user_list.append({
            'id':                  u.id,
            'full_name':           u.full_name  or '',
            'username':            u.username   or '',
            'email':               u.email      or '',
            'role':                u.role       or '',
            'date_added':          u.date_added.strftime('%b %d, %Y') if u.date_added else None,
            # for display in the assigned store column
            'managed_store':       managed_store,
            'managed_cluster':     managed_cluster,
            'assigned_clusters':   [c.name for c in u.assigned_clusters],
            'assigned_stores':     [s.name for s in u.assigned_stores],
            # for edit modal checkbox pre-selection
            'assigned_store_ids':  [s.id   for s in u.assigned_stores],
            'assigned_cluster_ids':[c.id   for c in u.assigned_clusters],
        })

    return {
        'type': 'success',
        'users': user_list,
        'pagination_data': {
            'current_page':  current_page,
            'total_pages':   total_pages,
            'total_results': total_results,
        }
    }

def is_strong_password(password):
    return (
        any(c.isdigit() for c in password)
        and any(c.isupper() for c in password)
        and any(c in string.punctuation for c in password)
    )



@api_handles.route('/users/create', methods=['POST'])
@login_required
def api_create_user():
    if not _can_manage_users():
        return {'type': 'error', 'message': 'Access denied. Only Admin or Superadmin can manage users.'}, 403

    try:
        full_name        = (request.form.get('full_name')        or '').strip()
        username         = (request.form.get('username')         or '').strip()
        email            = (request.form.get('email')            or '').strip()
        role             = (request.form.get('role')             or '').strip()
        password         = request.form.get('password')          or ''
        confirm_password = request.form.get('confirm_password')  or ''
        assigned_store_ids_raw   = request.form.getlist('assigned_store_ids')
        assigned_cluster_ids_raw = request.form.getlist('assigned_cluster_ids')

        # -- Validation -------------------------------------------
        if not full_name or not username or not email or not role or not password:
            return {'type': 'error', 'message': 'All required fields must be filled.'}, 400


        if not is_strong_password(password):
            return {'type': 'error', 'message': 'Password must contain a number, an uppercase letter, and a symbol.'}, 400
        
        if is_common_password(password):
            return {'type': 'error', 'message': 'That password is too common. Please choose a different one.'}, 400
        
        if password != confirm_password:
            return {'type': 'error', 'message': 'Passwords do not match.'}, 400

        if len(password) < 6:
            return {'type': 'error', 'message': 'Password must be at least 6 characters.'}, 400

        if User.query.filter_by(email=email).first():
            return {'type': 'error', 'message': 'Email already exists.'}, 409

        if User.query.filter_by(username=username).first():
            return {'type': 'error', 'message': 'Username already exists.'}, 409

        # -- Assigned stores ---------------------------------------
        assigned_store_id = None
        assigned_stores   = []
        if role == 'Inventory Staff':
            assigned_store_ids = [int(v) for v in assigned_store_ids_raw if str(v).isdigit()]
            assigned_stores = Store.query.filter(Store.id.in_(assigned_store_ids)).order_by(Store.name.asc()).all() if assigned_store_ids else []
            if not assigned_stores:
                return {'type': 'error', 'message': 'At least one Assigned Store is required for Inventory Staff.'}, 400
            assigned_store_id = assigned_stores[0].id

        # -- Assigned clusters -------------------------------------
        assigned_clusters = []
        if role == 'Area Manager':
            assigned_cluster_ids = [int(v) for v in assigned_cluster_ids_raw if str(v).isdigit()]
            assigned_clusters = Cluster.query.filter(Cluster.id.in_(assigned_cluster_ids)).order_by(Cluster.name.asc()).all() if assigned_cluster_ids else []
            if not assigned_clusters:
                return {'type': 'error', 'message': 'At least one Cluster must be assigned to an Area Manager.'}, 400
            if len(assigned_clusters) > 6:
                return {'type': 'error', 'message': 'An Area Manager can be assigned a maximum of 6 clusters.'}, 400

        # -- Create ------------------------------------------------
        new_user = User(
            full_name        = full_name,
            username         = username,
            email            = email,
            role             = role,
            assigned_store_id= assigned_store_id,
            password         = generate_password_hash(password, method='pbkdf2:sha256')
        )

        db.session.add(new_user)
        db.session.flush()
        new_user.assigned_stores   = assigned_stores
        new_user.assigned_clusters = assigned_clusters

        log_audit_event(
            action='admin.user.create',
            entity_type='User',
            entity_id=new_user.id,
            reason='New user account created by administrator.',
            details={
                'username':            new_user.username,
                'email':               new_user.email,
                'role':                new_user.role,
                'assigned_store_id':   new_user.assigned_store_id,
                'assigned_store_ids':  [s.id for s in new_user.assigned_stores],
                'assigned_cluster_ids':[c.id for c in new_user.assigned_clusters],
            },
        )

        db.session.commit()
        return {'type': 'success', 'message': f'User {username} created successfully.'}

    except Exception as e:
        db.session.rollback()
        return {'type': 'error', 'message': f'Error creating user: {str(e)}'}, 500
 
 
@api_handles.route('/users/<int:user_id>/update', methods=['POST'])
@login_required
def api_update_user(user_id):
    if not _can_manage_users():
        return {'type': 'error', 'message': 'Access denied. Only Admin or Superadmin can manage users.'}, 403

    try:
        user = User.query.get_or_404(user_id)

        previous_state = {
            'full_name':           user.full_name,
            'username':            user.username,
            'email':               user.email,
            'role':                user.role,
            'assigned_store_id':   user.assigned_store_id,
            'assigned_store_ids':  [s.id for s in user.assigned_stores],
            'assigned_cluster_ids':[c.id for c in user.assigned_clusters],
        }

        full_name = (request.form.get('full_name') or '').strip()
        username  = (request.form.get('username')  or '').strip()
        email     = (request.form.get('email')     or '').strip()
        role      = (request.form.get('role')      or '').strip()
        new_password         = request.form.get('new_password')         or ''
        confirm_new_password = request.form.get('confirm_new_password') or ''
        assigned_store_ids_raw   = request.form.getlist('assigned_store_ids')
        assigned_cluster_ids_raw = request.form.getlist('assigned_cluster_ids')

        # -- Validation ----------------------------------------
        if not full_name or not username or not email or not role:
            return {'type': 'error', 'message': 'Full name, username, email, and role are required.'}, 400

        if User.query.filter(User.email == email, User.id != user_id).first():
            return {'type': 'error', 'message': 'Email already exists.'}, 409

        if User.query.filter(User.username == username, User.id != user_id).first():
            return {'type': 'error', 'message': 'Username already exists.'}, 409

        # -- Apply fields --------------------------------------
        user.full_name = full_name
        user.username  = username
        user.email     = email
        user.role      = role

        # -- Assigned stores -----------------------------------
        if role == 'Inventory Staff':
            assigned_store_ids = [int(v) for v in assigned_store_ids_raw if str(v).isdigit()]
            assigned_stores = Store.query.filter(Store.id.in_(assigned_store_ids)).order_by(Store.name.asc()).all() if assigned_store_ids else []
            if not assigned_stores:
                return {'type': 'error', 'message': 'At least one Assigned Store is required for Inventory Staff.'}, 400
            user.assigned_stores    = assigned_stores
            user.assigned_store_id  = assigned_stores[0].id
        else:
            user.assigned_stores   = []
            user.assigned_store_id = None

        # -- Assigned clusters ---------------------------------
        if role == 'Area Manager':
            assigned_cluster_ids = [int(v) for v in assigned_cluster_ids_raw if str(v).isdigit()]
            assigned_clusters = Cluster.query.filter(Cluster.id.in_(assigned_cluster_ids)).order_by(Cluster.name.asc()).all() if assigned_cluster_ids else []
            if not assigned_clusters:
                return {'type': 'error', 'message': 'At least one Cluster must be assigned to an Area Manager.'}, 400
            if len(assigned_clusters) > 6:
                return {'type': 'error', 'message': 'An Area Manager can be assigned a maximum of 6 clusters.'}, 400
            user.assigned_clusters = assigned_clusters
        else:
            user.assigned_clusters = []

        # -- Password ------------------------------------------
        if new_password or confirm_new_password:
            if new_password != confirm_new_password:
                return {'type': 'error', 'message': 'New password and confirm password do not match.'}, 400
            if len(new_password) < 6:
                return {'type': 'error', 'message': 'New password must be at least 6 characters.'}, 400
            user.password = generate_password_hash(new_password, method='pbkdf2:sha256')
        

            if not is_strong_password(new_password):
                return {'type': 'error', 'message': 'Password must contain a number, an uppercase letter, and a symbol.'}, 400
            
            if is_common_password(new_password):
                return {'type': 'error', 'message': 'That password is too common. Please choose a different one.'}, 400
        
        
        # -- Audit ---------------------------------------------
        log_audit_event(
            action='admin.user.update',
            entity_type='User',
            entity_id=user.id,
            reason='User account updated by administrator.',
            details={
                'before': previous_state,
                'after': {
                    'full_name':           user.full_name,
                    'username':            user.username,
                    'email':               user.email,
                    'role':                user.role,
                    'assigned_store_id':   user.assigned_store_id,
                    'assigned_store_ids':  [s.id for s in user.assigned_stores],
                    'assigned_cluster_ids':[c.id for c in user.assigned_clusters],
                    'password_changed':    bool(new_password),
                },
            },
        )

        db.session.commit()
        return {'type': 'success', 'message': f'User {user.username} updated successfully.'}

    except Exception as e:
        db.session.rollback()
        return {'type': 'error', 'message': f'Error updating user: {str(e)}'}, 500



@api_handles.route('/users/<int:user_id>/delete', methods=['POST'])
@login_required
def api_delete_user(user_id):
    if not _can_manage_users():
        return {'type': 'error', 'message': 'Access denied. Only Admin or Superadmin can manage users.'}, 403

    try:
        user = User.query.get_or_404(user_id)

        if current_user.id == user.id:
            return {'type': 'error', 'message': 'You cannot delete your own account.'}, 400

        deleted_snapshot = {
            'username': user.username,
            'email':    user.email,
            'role':     user.role,
        }

        log_audit_event(
            action='admin.user.delete',
            entity_type='User',
            entity_id=user.id,
            reason='User account deleted by administrator.',
            details=deleted_snapshot,
        )

        db.session.delete(user)
        db.session.commit()
        return {'type': 'success', 'message': f'User {user.username} deleted successfully.'}

    except Exception as e:
        db.session.rollback()
        return {'type': 'error', 'message': f'Error deleting user: {str(e)}'}, 500
       
# ================================
# Users Section End
# ================================








# ================================
# Dashboard Section Section
# ================================
DASHBOARD_PALETTE = [
    '#6366f1', '#10b981', '#f59e0b', '#e11d48', '#0ea5e9',
    '#14b8a6', '#84cc16', '#f97316', '#8b5cf6', '#64748b',
]

DASHBOARD_SEVERITY_ORDER = {'ICU Critical': 0, 'Critical': 1, 'Recovery': 2, 'Good': 3, 'Excellent': 4}

DASHBOARD_STATUS_META = {
    'ICU Critical': {
        'tone_card': 'bg-red-50 border-l-4 border-red-500',
        'tone_badge': 'text-red-700 bg-red-100',
        'tone_value': 'text-red-600',
        'tone_bar_bg': 'bg-red-200',
        'tone_bar_fill': 'bg-red-500',
        'note': 'Significantly below target',
    },
    'Critical': {
        'tone_card': 'bg-orange-50 border-l-4 border-orange-500',
        'tone_badge': 'text-orange-700 bg-orange-100',
        'tone_value': 'text-orange-600',
        'tone_bar_bg': 'bg-orange-200',
        'tone_bar_fill': 'bg-orange-500',
        'note': 'Below target',
    },
    'Recovery': {
        'tone_card': 'bg-amber-50 border-l-4 border-amber-500',
        'tone_badge': 'text-amber-700 bg-amber-100',
        'tone_value': 'text-amber-600',
        'tone_bar_bg': 'bg-amber-200',
        'tone_bar_fill': 'bg-amber-500',
        'note': 'Near target, monitor closely',
    },
}


_NON_ALNUM_RE = re.compile(r'[^a-z0-9]+')

_POS_QTY_FIELDS = {
    'gc': 'pos_qty_gc',
    'rolls': 'pos_qty_rolls',
    'premium': 'pos_qty_premium',
    'slices': 'pos_qty_slices',
    'mamon': 'pos_qty_mamon',
}



@api_handles.route('/admin_dashboard_data', methods=['POST','GET'])
@login_required
def api_admin_dashboard_data(scope_cluster_ids=None, cluster_name_label='All Clusters', team_name_label=None):
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager', 'Auditor', 'Area Manager', 'Operations Manager'):
        return jsonify({'error': 'Access denied'}), 403

    from .views import (
        _aggregate_targets_by_day,
        _apply_store_scope_filter,
        _build_cluster_manager_summary,
        _build_discount_performance,
        _build_wastage_performance,
        _build_ytd_overview,
        _classify_store_status,
        _format_header_date,
        _get_store_scope_from_request,
        _apply_taf_wastage_amounts,
        _build_top_products_from_reports,
        _get_dashboard_effective_today,
    )
    from sqlalchemy import func

    parsed_start_date = _parse_iso_date(request.args.get('start_date'))
    parsed_end_date = _parse_iso_date(request.args.get('end_date'))
    today = _get_dashboard_effective_today()

    if parsed_start_date or parsed_end_date:
        start_date = parsed_start_date or parsed_end_date
        end_date = parsed_end_date or parsed_start_date
        if start_date > end_date:
            start_date, end_date = end_date, start_date
    else:
        start_date = today.replace(day=1)
        end_date = today

    current_month = f'{start_date.month:02d}'
    current_year = str(start_date.year)

    if scope_cluster_ids:
        clusters = Cluster.query.filter(Cluster.id.in_(scope_cluster_ids)).order_by(Cluster.name.asc()).all()
        all_stores = Store.query.filter(Store.cluster_id.in_(scope_cluster_ids)).all()
    else:
        clusters = Cluster.query.order_by(Cluster.name.asc()).all()
        all_stores = Store.query.all()
    store_scope = _get_store_scope_from_request(request)
    stores = _apply_store_scope_filter(all_stores, request)
    dashboard_store_ids = [int(store.id) for store in stores]
    sorted_stores = sorted(stores, key=lambda item: (item.name or '').lower())

    stores_by_cluster = {}
    for store in stores:
        if store.cluster_id:
            stores_by_cluster.setdefault(store.cluster_id, []).append(store)

    reports = DailyReport.query.filter(
        DailyReport.store_id.in_(dashboard_store_ids),
        DailyReport.report_date >= start_date,
        DailyReport.report_date <= end_date,
        DailyReport.status == 'Approved',
    ).all()
    _apply_pos_qty_from_pos_categories(reports)
    _apply_taf_wastage_amounts(reports)

    def _format_tracker_date_range(range_start, range_end):
        if range_start == range_end:
            return f"{range_start.strftime('%b')} {range_start.day}, {range_start.year}"
        if range_start.year == range_end.year and range_start.month == range_end.month:
            return f"{range_start.strftime('%b')} {range_start.day}-{range_end.day}, {range_start.year}"
        if range_start.year == range_end.year:
            return f"{range_start.strftime('%b')} {range_start.day} - {range_end.strftime('%b')} {range_end.day}, {range_start.year}"
        return f"{range_start.strftime('%b')} {range_start.day}, {range_start.year} - {range_end.strftime('%b')} {range_end.day}, {range_end.year}"

    def _summarize_missing_dates(missing_dates):
        if not missing_dates:
            return []
        ranges = []
        range_start = missing_dates[0]
        previous = missing_dates[0]
        for missing_date in missing_dates[1:]:
            if missing_date == previous + timedelta(days=1):
                previous = missing_date
                continue
            ranges.append(_format_tracker_date_range(range_start, previous))
            range_start = missing_date
            previous = missing_date
        ranges.append(_format_tracker_date_range(range_start, previous))
        return ranges

    expected_dates = []
    tracker_end_date = min(end_date, today - timedelta(days=1))
    tracker_cursor = start_date
    while tracker_cursor <= tracker_end_date:
        expected_dates.append(tracker_cursor)
        tracker_cursor += timedelta(days=1)

    dashboard_store_count = len(dashboard_store_ids)
    daily_report_dates_by_store = {}
    invensync_dates_by_store = {}
    oracle_store_count = 0

    if dashboard_store_ids:
        daily_report_date_rows = (
            db.session.query(DailyReport.store_id, DailyReport.report_date)
            .filter(
                DailyReport.store_id.in_(dashboard_store_ids),
                DailyReport.report_date >= start_date,
                DailyReport.report_date <= end_date,
            )
            .distinct()
            .all()
        )
        for store_id, report_date in daily_report_date_rows:
            if store_id and report_date:
                daily_report_dates_by_store.setdefault(int(store_id), set()).add(report_date)

        invensync_date_rows = (
            db.session.query(DailyEndingInventory.store_id, DailyEndingInventory.inventory_date)
            .filter(
                DailyEndingInventory.store_id.in_(dashboard_store_ids),
                DailyEndingInventory.inventory_date >= start_date,
                DailyEndingInventory.inventory_date <= end_date,
                DailyEndingInventory.is_finalized.is_(True),
            )
            .distinct()
            .all()
        )
        for store_id, inventory_date in invensync_date_rows:
            if store_id and inventory_date:
                invensync_dates_by_store.setdefault(int(store_id), set()).add(inventory_date)

        oracle_store_count = (
            db.session.query(func.count(func.distinct(StoreProductBuffer.store_id)))
            .filter(StoreProductBuffer.store_id.in_(dashboard_store_ids))
            .scalar()
        ) or 0

    def _build_missing_tool_rows(date_map):
        rows = []
        for store in sorted_stores:
            available_dates = date_map.get(int(store.id), set())
            missing_dates = [d for d in expected_dates if d not in available_dates]
            if not missing_dates:
                continue
            rows.append({
                'store_name': store.name,
                'missing_count': len(missing_dates),
                'date_ranges': _summarize_missing_dates(missing_dates),
            })
        return rows

    daily_report_missing_rows = _build_missing_tool_rows(daily_report_dates_by_store)
    invensync_missing_rows = _build_missing_tool_rows(invensync_dates_by_store)
    from .views import _build_icount_tool_tracker
    icount_tool_tracker = _build_icount_tool_tracker(sorted_stores, start_date, end_date, today=today)

    targets = StoreTarget.query.filter(
        StoreTarget.store_id.in_(dashboard_store_ids),
        StoreTarget.target_date >= start_date,
        StoreTarget.target_date <= end_date
    ).all()

    sbase_store_ids = {int(s.id) for s in stores if bool(getattr(s, 'is_one_year_already', False))}
    daily_sales_map = {}
    daily_sbase_sales_map = {}
    store_sales_map = {}
    for report in reports:
        report_net_sales = float(report.pos_net_sales or 0) + float(report.ci_regular_net_sales or 0)
        report_store_id = int(report.store_id)
        date_key = report.report_date.isoformat()
        store_sales_map[report_store_id] = store_sales_map.get(report_store_id, 0.0) + report_net_sales
        daily_sales_map[date_key] = daily_sales_map.get(date_key, 0.0) + report_net_sales
        if report_store_id in sbase_store_ids:
            daily_sbase_sales_map[date_key] = daily_sbase_sales_map.get(date_key, 0.0) + report_net_sales

    store_target_map = {}
    store_ly_map = {}
    for target in targets:
        target_store_id = int(target.store_id)
        store_target_map[target_store_id] = store_target_map.get(target_store_id, 0.0) + float(target.target_net or 0)
        store_ly_map[target_store_id] = store_ly_map.get(target_store_id, 0.0) + float(target.last_year_net or 0)

    daily_targets = _aggregate_targets_by_day(targets)

    sales_data = []
    sbase_sales_data = []
    target_data = []
    last_year_data = []
    labels = []
    mtd_metrics_by_day = {}
    running_sales = 0.0
    running_target = 0.0
    running_ly = 0.0
    cursor = start_date
    while cursor <= end_date:
        date_key = cursor.isoformat()
        day_targets = daily_targets.get(date_key, {})
        day_sales = float(daily_sales_map.get(date_key, 0.0) or 0.0)
        day_sbase_sales = float(daily_sbase_sales_map.get(date_key, 0.0) or 0.0)
        day_target = float(day_targets.get('target_net', 0.0) or 0.0)
        day_ly = float(day_targets.get('last_year_net', 0.0) or 0.0)

        running_sales += day_sales
        running_target += day_target
        running_ly += day_ly

        sales_data.append(day_sales)
        sbase_sales_data.append(day_sbase_sales)
        target_data.append(day_target)
        last_year_data.append(day_ly)
        labels.append(cursor.strftime('%b %d'))

        mtd_metrics_by_day[date_key] = {
            'mtd_vs_tgt': (((running_sales / running_target) - 1.0) * 100) if running_target > 0 else None,
            'mtd_vs_ly': (((running_sales / running_ly) - 1.0) * 100) if running_ly > 0 else None,
        }
        cursor += timedelta(days=1)

    summary = _build_cluster_manager_summary(reports, targets)
    day_reports = [r for r in reports if r.report_date == end_date]
    day_targets = [t for t in targets if t.target_date == end_date]
    day_summary = _build_cluster_manager_summary(day_reports, day_targets)
    wastage_performance = _build_wastage_performance(
        reports, start_date, end_date,
        store_lookup={int(store.id): store.name for store in stores},
    )
    discount_performance = _build_discount_performance(reports, start_date, end_date)
    ytd_overview = _build_ytd_overview(end_date, store_ids=dashboard_store_ids)
    summary.setdefault('overview', {}).update(ytd_overview)
    top_products = _build_top_products_from_reports(reports)
    top_products_total_units = sum(item['units'] for item in top_products)

    cluster_products = {cluster.id: {} for cluster in clusters}
    category_totals_by_cluster = {}
    category_cache = {}
    alias_lookup = _get_product_alias_lookup()
    resolved_names = {}

    if dashboard_store_ids and reports:
        pos_rows = (
            db.session.query(
                Store.cluster_id,
                PosSold.product_name,
                func.sum(PosSold.quantity),
                func.sum(PosSold.net_sales),
            )
            .select_from(PosSold)
            .join(DailyReport, DailyReport.id == PosSold.daily_report_id)
            .join(Store, Store.id == DailyReport.store_id)
            .filter(
                DailyReport.store_id.in_(dashboard_store_ids),
                DailyReport.report_date >= start_date,
                DailyReport.report_date <= end_date,
                DailyReport.status == 'Approved',
                Store.cluster_id.isnot(None),
            )
            .group_by(Store.cluster_id, PosSold.product_name)
            .all()
        )

        for cluster_id, product_name, total_qty, total_net_sales in pos_rows:
            product_bucket = cluster_products.get(cluster_id)
            if product_bucket is None:
                continue
            qty = int(total_qty or 0)
            if qty <= 0:
                continue
            clean_name = (product_name or '').strip() or 'Unnamed Product'

            resolved = resolved_names.get(clean_name, False)
            if resolved is False:
                if _is_grand_total_product_name(clean_name):
                    resolved = None
                else:
                    canonical_name = alias_lookup.get(_normalize_product_text(clean_name), clean_name)
                    resolved_category = _resolve_category_fast(canonical_name, category_cache)
                    product_key = f"{_normalize_product_text(canonical_name)}|{_normalize_product_text(resolved_category)}"
                    resolved = (canonical_name, resolved_category, product_key)
                resolved_names[clean_name] = resolved
            if resolved is None:
                continue
            canonical_name, resolved_category, product_key = resolved

            category_totals = category_totals_by_cluster.setdefault(cluster_id, {})
            category_totals[resolved_category] = int(category_totals.get(resolved_category, 0) or 0) + qty

            entry = product_bucket.get(product_key)
            if entry is None:
                entry = {'name': canonical_name, 'qty': 0, 'net_sales': 0.0, 'category': resolved_category}
                product_bucket[product_key] = entry
            entry['qty'] += qty
            entry['net_sales'] += float(total_net_sales or 0.0)

    cluster_product_mix = []
    cluster_pos_sold_products = []
    for cluster in sorted(clusters, key=lambda c: (c.name or '').lower()):
        product_rows = sorted(
            [
                {
                    'name': p.get('name') or 'Unnamed Product',
                    'qty': int(p.get('qty', 0) or 0),
                    'net_sales': float(p.get('net_sales', 0.0) or 0.0),
                    'category': p.get('category') or 'Uncategorized',
                }
                for p in cluster_products[cluster.id].values()
                if int(p.get('qty', 0) or 0) > 0
            ],
            key=lambda product: (-product['qty'], product['name'].lower())
        )
        total_units = sum(p['qty'] for p in product_rows)
        sorted_categories = sorted(
            category_totals_by_cluster.get(cluster.id, {}).items(),
            key=lambda row: (-int(row[1] or 0), (row[0] or '').lower())
        )
        cluster_product_mix.append({
            'store_id': cluster.id,
            'store_name': cluster.name,
            'segments': [
                {'label': cn, 'value': int(cv or 0), 'color': DASHBOARD_PALETTE[idx % len(DASHBOARD_PALETTE)]}
                for idx, (cn, cv) in enumerate(sorted_categories)
            ],
            'products': product_rows,
            'total_units': total_units,
        })
        cluster_pos_sold_products.append({
            'store_id': cluster.id,
            'store_name': cluster.name,
            'products': product_rows,
            'total_units': total_units,
        })

    range_days = max((end_date - start_date).days + 1, 1)
    cluster_performance_data = []
    per_store_performance_data = []
    for cluster in clusters:
        cluster_stores = stores_by_cluster.get(cluster.id)
        if not cluster_stores:
            continue
        mtd_sales = 0.0
        cluster_target_mtd = 0.0
        cluster_ly_mtd = 0.0
        for store in sorted(cluster_stores, key=lambda s: (s.name or '').lower()):
            store_id = int(store.id)
            s_act = store_sales_map.get(store_id, 0.0)
            s_tgt = store_target_map.get(store_id, 0.0)
            s_ly = store_ly_map.get(store_id, 0.0)
            mtd_sales += s_act
            cluster_target_mtd += s_tgt
            cluster_ly_mtd += s_ly

            s_ads = s_act / range_days
            s_ar = (((s_act / s_tgt) - 1.0) * 100) if s_tgt > 0 else 0.0
            s_gr = ((s_act / s_ly) - 1.0) if s_ly > 0 else None
            s_status = _classify_store_status(s_ar, s_gr)
            per_store_performance_data.append({
                'store_id': store_id,
                'store_name': store.name,
                'cluster_name': cluster.name,
                'act': s_act,
                'target_mtd': s_tgt,
                'ads': s_ads,
                'ly': s_ly,
                'ar_tgt_percent': s_ar,
                'growth_percent': s_gr,
                'status': s_status,
            })

        ads = mtd_sales / range_days
        ar_tgt_percent = (((mtd_sales / cluster_target_mtd) - 1.0) * 100) if cluster_target_mtd > 0 else 0.0
        growth_percent = ((mtd_sales / cluster_ly_mtd) - 1.0) if cluster_ly_mtd > 0 else None
        status = _classify_store_status(ar_tgt_percent, growth_percent)

        cluster_performance_data.append({
            'store_name': cluster.name,
            'act': mtd_sales,
            'target_mtd': cluster_target_mtd,
            'ads': ads,
            'ly': cluster_ly_mtd,
            'ar_tgt_percent': ar_tgt_percent,
            'growth_percent': growth_percent,
            'status': status
        })

    cluster_performance_data.sort(key=lambda i: (i.get('store_name') or '').lower())

    top_stores_ads = []
    sorted_by_ads = sorted(cluster_performance_data, key=lambda i: float(i.get('ads', 0) or 0), reverse=True)[:3]
    max_ads = float(sorted_by_ads[0].get('ads', 0) or 0) if sorted_by_ads else 0.0
    for rank, item in enumerate(sorted_by_ads, start=1):
        ads_value = float(item.get('ads', 0) or 0)
        top_stores_ads.append({
            'rank': rank,
            'store_name': item.get('store_name', ''),
            'ads': ads_value,
            'ads_percent': ((ads_value / max_ads) * 100) if max_ads > 0 else 0.0,
        })

    top_attainment_ar = []
    sorted_by_ar = sorted(cluster_performance_data, key=lambda i: float(i.get('ar_tgt_percent', 0) or 0), reverse=True)[:3]
    for rank, item in enumerate(sorted_by_ar, start=1):
        ar_value = float(item.get('ar_tgt_percent', 0) or 0)
        top_attainment_ar.append({
            'rank': rank,
            'store_name': item.get('store_name', ''),
            'ar_tgt_percent': ar_value,
            'target_mtd': float(item.get('target_mtd', 0) or 0),
            'act': float(item.get('act', 0) or 0),
            'delta_percent': ar_value,
            'progress_percent': min(max(ar_value + 100.0, 0.0), 100.0),
        })

    icu_candidates = sorted(
        [item for item in cluster_performance_data if item.get('status') == 'ICU Critical'],
        key=lambda item: (
            DASHBOARD_SEVERITY_ORDER.get(item.get('status', 'Excellent'), 99),
            float(item.get('ar_tgt_percent', 0) or 0),
        )
    )[:3]

    icu_stores = []
    for item in icu_candidates:
        status = item.get('status', 'Recovery')
        meta = DASHBOARD_STATUS_META.get(status, DASHBOARD_STATUS_META['Recovery'])
        attainment_percent = max(0.0, float(item.get('ar_tgt_percent', 0) or 0) + 100.0)
        icu_stores.append({
            'store_name': item.get('store_name', ''),
            'status': status,
            'note': meta['note'],
            'act': float(item.get('act', 0) or 0),
            'target_mtd': float(item.get('target_mtd', 0) or 0),
            'attainment_percent': attainment_percent,
            'progress_percent': min(max(attainment_percent, 0.0), 100.0),
            'tone_card': meta['tone_card'],
            'tone_badge': meta['tone_badge'],
            'tone_value': meta['tone_value'],
            'tone_bar_bg': meta['tone_bar_bg'],
            'tone_bar_fill': meta['tone_bar_fill'],
        })

    return jsonify({
        'summary': summary,
        'day_summary': day_summary,
        'sales_data': sales_data,
        'sbase_sales_data': sbase_sales_data,
        'target_data': target_data,
        'last_year_data': last_year_data,
        'labels': labels,
        'current_month': current_month,
        'current_year': current_year,
        'current_date': today.isoformat(),
        'selected_start_date': start_date.strftime('%Y-%m-%d'),
        'selected_end_date': end_date.strftime('%Y-%m-%d'),
        'selected_start_date_display': _format_header_date(start_date),
        'selected_end_date_display': _format_header_date(end_date),
        'store_performance_data': cluster_performance_data,
        'per_store_performance_data': per_store_performance_data,
        'top_stores_ads': top_stores_ads,
        'top_attainment_ar': top_attainment_ar,
        'mtd_metrics_by_day': mtd_metrics_by_day,
        'top_products': top_products,
        'top_products_total_units': top_products_total_units,
        'store_product_mix': cluster_product_mix,
        'pos_sold_products_by_store': cluster_pos_sold_products,
        'icu_stores': icu_stores,
        'wastage_performance': wastage_performance,
        'discount_performance': discount_performance,
        'icount_tool_tracker': icount_tool_tracker,
        'entity_label': 'Cluster',
        'entity_label_plural': 'Clusters',
        'cluster_name': cluster_name_label,
        'team_name': team_name_label or f'CFI {store_scope.capitalize()} Dashboard',
        'store_scope': store_scope,
    })


def _normalize_pos_text(value):
    return _NON_ALNUM_RE.sub('', str(value or '').strip().lower())


def _resolve_pos_qty_bucket(category_value, sub_category_value):
    normalized_sub = _normalize_pos_text(sub_category_value)
    if normalized_sub:
        if normalized_sub == 'cakeslices' or ('cake' in normalized_sub and 'slice' in normalized_sub):
            return 'slices'
        if 'mamon' in normalized_sub:
            return 'mamon'
    normalized_category = _normalize_pos_text(category_value)
    if not normalized_category:
        return None
    if 'greetingcake' in normalized_category or normalized_category == 'gc':
        return 'gc'
    if 'roll' in normalized_category:
        return 'rolls'
    if 'premium' in normalized_category:
        return 'premium'
    return None


def _apply_pos_qty_from_pos_categories(reports):
    if not reports:
        return

    report_map = {int(report.id): report for report in reports if getattr(report, 'id', None)}
    if not report_map:
        return

    for report in report_map.values():
        report.pos_qty_gc = 0
        report.pos_qty_rolls = 0
        report.pos_qty_premium = 0
        report.pos_qty_cheesy_ensay = 0
        report.pos_qty_slices = 0
        report.pos_qty_mamon = 0

    alias_to_master_key = {}
    alias_rows = (
        db.session.query(ProductAlias.normalized_alias, ProductMaster.description)
        .join(ProductMaster, ProductMaster.id == ProductAlias.product_master_id)
        .all()
    )
    for normalized_alias, description in alias_rows:
        alias_key = str(normalized_alias or '').strip()
        description_clean = (description or '').strip()
        if alias_key and description_clean:
            alias_to_master_key[alias_key] = _normalize_pos_text(description_clean)

    bucket_by_master_key = {}
    master_rows = (
        ProductMaster.query
        .with_entities(ProductMaster.description, ProductMaster.category, ProductMaster.sub_category)
        .all()
    )
    for description, category, sub_category in master_rows:
        master_key = _normalize_pos_text(description)
        if master_key:
            bucket_by_master_key[master_key] = _resolve_pos_qty_bucket(
                (category or '').strip() or 'Uncategorized',
                (sub_category or '').strip(),
            )

    bucket_by_name = {}
    report_ids = list(report_map.keys())
    chunk_size = 800

    for chunk_start in range(0, len(report_ids), chunk_size):
        id_chunk = report_ids[chunk_start:chunk_start + chunk_size]
        pos_rows = (
            db.session.query(
                PosSold.daily_report_id,
                PosSold.product_name,
                func.sum(PosSold.quantity).label('total_qty'),
            )
            .filter(PosSold.daily_report_id.in_(id_chunk))
            .group_by(PosSold.daily_report_id, PosSold.product_name)
            .all()
        )

        for daily_report_id, product_name, total_qty in pos_rows:
            qty = int(total_qty or 0)
            if qty <= 0:
                continue
            report = report_map.get(int(daily_report_id))
            if report is None:
                continue

            clean_name = (product_name or '').strip() or 'Unnamed Product'
            if clean_name in bucket_by_name:
                bucket = bucket_by_name[clean_name]
            else:
                if _is_grand_total_product_name(clean_name):
                    bucket = None
                else:
                    normalized_clean = _normalize_pos_text(clean_name)
                    master_key = alias_to_master_key.get(normalized_clean, normalized_clean)
                    bucket = bucket_by_master_key.get(master_key)
                bucket_by_name[clean_name] = bucket

            if bucket is None:
                continue
            field_name = _POS_QTY_FIELDS[bucket]
            setattr(report, field_name, int(getattr(report, field_name) or 0) + qty)


def _resolve_category_fast(product_name, cache, similarity_threshold=0.90):
    normalized_name = _normalize_product_text(product_name)
    if not normalized_name:
        return 'Uncategorized'
    if normalized_name in cache:
        return cache[normalized_name]

    master_rows = _cached_product_masters()
    best_score = 0.0
    best_category = 'Uncategorized'
    for normalized_master, _, master_category in master_rows:
        if not normalized_master:
            continue
        if normalized_name == normalized_master:
            cache[normalized_name] = master_category
            return master_category
        similarity = SequenceMatcher(None, normalized_name, normalized_master).ratio()
        if similarity > best_score:
            best_score = similarity
            best_category = master_category

    resolved_category = best_category if best_score >= similarity_threshold else 'Uncategorized'
    cache[normalized_name] = resolved_category
    return resolved_category



# ================================
# Store Manager Section
# ================================

#Striped Down Dashboard data
@api_handles.route('/general_dashboard_data', methods=['POST', 'GET'])
@login_required
def api_general_dashboard_data():
    if current_user.role != 'Store Manager':
        return jsonify({'error': 'Access denied'}), 403

    store = Store.query.filter_by(manager_id=current_user.id).first()
    if not store:
        return jsonify({'error': 'No store assigned to this account'}), 404

    from .views import (
        _aggregate_targets_by_day,
        _build_cluster_manager_summary,
        _build_discount_performance,
        _build_wastage_performance,
        _build_ytd_overview,
        _classify_store_status,
        _format_header_date,
        _get_store_scope_from_request,
        _parse_iso_date,
        _apply_taf_wastage_amounts,
        _build_top_products_from_reports,
        _get_dashboard_effective_today,
    )
    from sqlalchemy import func

    store_id = int(store.id)
    parsed_start_date = _parse_iso_date(request.args.get('start_date'))
    parsed_end_date = _parse_iso_date(request.args.get('end_date'))
    today = _get_dashboard_effective_today()

    if parsed_start_date or parsed_end_date:
        start_date = parsed_start_date or parsed_end_date
        end_date = parsed_end_date or parsed_start_date
        if start_date > end_date:
            start_date, end_date = end_date, start_date
    else:
        start_date = today.replace(day=1)
        end_date = today

    current_month = f'{start_date.month:02d}'
    current_year = str(start_date.year)
    store_scope = _get_store_scope_from_request(request)

    reports = DailyReport.query.filter(
        DailyReport.store_id == store_id,
        DailyReport.report_date >= start_date,
        DailyReport.report_date <= end_date,
        DailyReport.status == 'Approved',
    ).all()
    _apply_pos_qty_from_pos_categories(reports)
    _apply_taf_wastage_amounts(reports)

    def _format_tracker_date_range(range_start, range_end):
        if range_start == range_end:
            return f"{range_start.strftime('%b')} {range_start.day}, {range_start.year}"
        if range_start.year == range_end.year and range_start.month == range_end.month:
            return f"{range_start.strftime('%b')} {range_start.day}-{range_end.day}, {range_start.year}"
        if range_start.year == range_end.year:
            return f"{range_start.strftime('%b')} {range_start.day} - {range_end.strftime('%b')} {range_end.day}, {range_start.year}"
        return f"{range_start.strftime('%b')} {range_start.day}, {range_start.year} - {range_end.strftime('%b')} {range_end.day}, {range_end.year}"

    def _summarize_missing_dates(missing_dates):
        if not missing_dates:
            return []
        ranges = []
        range_start = missing_dates[0]
        previous = missing_dates[0]
        for missing_date in missing_dates[1:]:
            if missing_date == previous + timedelta(days=1):
                previous = missing_date
                continue
            ranges.append(_format_tracker_date_range(range_start, previous))
            range_start = missing_date
            previous = missing_date
        ranges.append(_format_tracker_date_range(range_start, previous))
        return ranges

    expected_dates = []
    tracker_end_date = min(end_date, today - timedelta(days=1))
    tracker_cursor = start_date
    while tracker_cursor <= tracker_end_date:
        expected_dates.append(tracker_cursor)
        tracker_cursor += timedelta(days=1)

    daily_report_dates = {
        row[0]
        for row in db.session.query(DailyReport.report_date)
        .filter(
            DailyReport.store_id == store_id,
            DailyReport.report_date >= start_date,
            DailyReport.report_date <= end_date,
        )
        .distinct()
        .all()
        if row[0]
    }
    invensync_dates = {
        row[0]
        for row in db.session.query(DailyEndingInventory.inventory_date)
        .filter(
            DailyEndingInventory.store_id == store_id,
            DailyEndingInventory.inventory_date >= start_date,
            DailyEndingInventory.inventory_date <= end_date,
            DailyEndingInventory.is_finalized.is_(True),
        )
        .distinct()
        .all()
        if row[0]
    }
    oracle_store_count = (
        db.session.query(func.count(func.distinct(StoreProductBuffer.store_id)))
        .filter(StoreProductBuffer.store_id == store_id)
        .scalar()
    ) or 0

    def _build_missing_tool_rows(available_dates):
        missing_dates = [d for d in expected_dates if d not in available_dates]
        if not missing_dates:
            return []
        return [{
            'store_name': store.name,
            'missing_count': len(missing_dates),
            'date_ranges': _summarize_missing_dates(missing_dates),
        }]

    daily_report_missing_rows = _build_missing_tool_rows(daily_report_dates)
    invensync_missing_rows = _build_missing_tool_rows(invensync_dates)
    from .views import _build_icount_tool_tracker
    icount_tool_tracker = _build_icount_tool_tracker([store], start_date, end_date, today=today)

    targets = StoreTarget.query.filter(
        StoreTarget.store_id == store_id,
        StoreTarget.target_date >= start_date,
        StoreTarget.target_date <= end_date
    ).all()

    is_sbase_store = bool(getattr(store, 'is_one_year_already', False))
    daily_sales_map = {}
    daily_sbase_sales_map = {}
    total_sales = 0.0
    for report in reports:
        report_net_sales = float(report.pos_net_sales or 0) + float(report.ci_regular_net_sales or 0)
        date_key = report.report_date.isoformat()
        total_sales += report_net_sales
        daily_sales_map[date_key] = daily_sales_map.get(date_key, 0.0) + report_net_sales
        if is_sbase_store:
            daily_sbase_sales_map[date_key] = daily_sbase_sales_map.get(date_key, 0.0) + report_net_sales

    total_target = sum(float(target.target_net or 0) for target in targets)
    total_ly = sum(float(target.last_year_net or 0) for target in targets)

    daily_targets = _aggregate_targets_by_day(targets)

    sales_data = []
    sbase_sales_data = []
    target_data = []
    last_year_data = []
    labels = []
    mtd_metrics_by_day = {}
    running_sales = 0.0
    running_target = 0.0
    running_ly = 0.0
    cursor = start_date
    while cursor <= end_date:
        date_key = cursor.isoformat()
        day_targets = daily_targets.get(date_key, {})
        day_sales = float(daily_sales_map.get(date_key, 0.0) or 0.0)
        day_sbase_sales = float(daily_sbase_sales_map.get(date_key, 0.0) or 0.0)
        day_target = float(day_targets.get('target_net', 0.0) or 0.0)
        day_ly = float(day_targets.get('last_year_net', 0.0) or 0.0)

        running_sales += day_sales
        running_target += day_target
        running_ly += day_ly

        sales_data.append(day_sales)
        sbase_sales_data.append(day_sbase_sales)
        target_data.append(day_target)
        last_year_data.append(day_ly)
        labels.append(cursor.strftime('%b %d'))

        mtd_metrics_by_day[date_key] = {
            'mtd_vs_tgt': (((running_sales / running_target) - 1.0) * 100) if running_target > 0 else None,
            'mtd_vs_ly': (((running_sales / running_ly) - 1.0) * 100) if running_ly > 0 else None,
        }
        cursor += timedelta(days=1)

    summary = _build_cluster_manager_summary(reports, targets)
    day_reports = [r for r in reports if r.report_date == end_date]
    day_targets = [t for t in targets if t.target_date == end_date]
    day_summary = _build_cluster_manager_summary(day_reports, day_targets)
    wastage_performance = _build_wastage_performance(
        reports, start_date, end_date,
        store_lookup={store_id: store.name},
    )
    discount_performance = _build_discount_performance(reports, start_date, end_date)
    ytd_overview = _build_ytd_overview(end_date, store_ids=[store_id])
    summary.setdefault('overview', {}).update(ytd_overview)
    top_products = _build_top_products_from_reports(reports)
    top_products_total_units = sum(item['units'] for item in top_products)

    store_products = {}
    category_totals = {}
    category_cache = {}
    alias_lookup = _get_product_alias_lookup()
    resolved_names = {}

    if reports:
        pos_rows = (
            db.session.query(
                PosSold.product_name,
                func.sum(PosSold.quantity),
                func.sum(PosSold.net_sales),
            )
            .select_from(PosSold)
            .join(DailyReport, DailyReport.id == PosSold.daily_report_id)
            .filter(
                DailyReport.store_id == store_id,
                DailyReport.report_date >= start_date,
                DailyReport.report_date <= end_date,
                DailyReport.status == 'Approved',
            )
            .group_by(PosSold.product_name)
            .all()
        )

        for product_name, total_qty, total_net_sales in pos_rows:
            qty = int(total_qty or 0)
            if qty <= 0:
                continue
            clean_name = (product_name or '').strip() or 'Unnamed Product'

            resolved = resolved_names.get(clean_name, False)
            if resolved is False:
                if _is_grand_total_product_name(clean_name):
                    resolved = None
                else:
                    canonical_name = alias_lookup.get(_normalize_product_text(clean_name), clean_name)
                    resolved_category = _resolve_category_fast(canonical_name, category_cache)
                    product_key = f"{_normalize_product_text(canonical_name)}|{_normalize_product_text(resolved_category)}"
                    resolved = (canonical_name, resolved_category, product_key)
                resolved_names[clean_name] = resolved
            if resolved is None:
                continue
            canonical_name, resolved_category, product_key = resolved

            category_totals[resolved_category] = int(category_totals.get(resolved_category, 0) or 0) + qty

            entry = store_products.get(product_key)
            if entry is None:
                entry = {'name': canonical_name, 'qty': 0, 'net_sales': 0.0, 'category': resolved_category}
                store_products[product_key] = entry
            entry['qty'] += qty
            entry['net_sales'] += float(total_net_sales or 0.0)

    product_rows = sorted(
        [
            {
                'name': p.get('name') or 'Unnamed Product',
                'qty': int(p.get('qty', 0) or 0),
                'net_sales': float(p.get('net_sales', 0.0) or 0.0),
                'category': p.get('category') or 'Uncategorized',
            }
            for p in store_products.values()
            if int(p.get('qty', 0) or 0) > 0
        ],
        key=lambda product: (-product['qty'], product['name'].lower())
    )
    total_units = sum(p['qty'] for p in product_rows)
    sorted_categories = sorted(
        category_totals.items(),
        key=lambda row: (-int(row[1] or 0), (row[0] or '').lower())
    )
    store_product_mix = [{
        'store_id': store_id,
        'store_name': store.name,
        'segments': [
            {'label': cn, 'value': int(cv or 0), 'color': DASHBOARD_PALETTE[idx % len(DASHBOARD_PALETTE)]}
            for idx, (cn, cv) in enumerate(sorted_categories)
        ],
        'products': product_rows,
        'total_units': total_units,
    }]
    pos_sold_products_by_store = [{
        'store_id': store_id,
        'store_name': store.name,
        'products': product_rows,
        'total_units': total_units,
    }]

    range_days = max((end_date - start_date).days + 1, 1)
    ads = total_sales / range_days
    ar_tgt_percent = (((total_sales / total_target) - 1.0) * 100) if total_target > 0 else 0.0
    growth_percent = ((total_sales / total_ly) - 1.0) if total_ly > 0 else None
    status = _classify_store_status(ar_tgt_percent, growth_percent)

    store_performance_data = [{
        'store_name': store.name,
        'act': total_sales,
        'target_mtd': total_target,
        'ads': ads,
        'ly': total_ly,
        'ar_tgt_percent': ar_tgt_percent,
        'growth_percent': growth_percent,
        'status': status
    }]

    top_stores_ads = [{
        'rank': 1,
        'store_name': store.name,
        'ads': ads,
        'ads_percent': 100.0 if ads > 0 else 0.0,
    }]

    top_attainment_ar = [{
        'rank': 1,
        'store_name': store.name,
        'ar_tgt_percent': ar_tgt_percent,
        'target_mtd': total_target,
        'act': total_sales,
        'delta_percent': ar_tgt_percent,
        'progress_percent': min(max(ar_tgt_percent + 100.0, 0.0), 100.0),
    }]

    icu_stores = []
    if status == 'ICU Critical':
        meta = DASHBOARD_STATUS_META.get(status, DASHBOARD_STATUS_META['Recovery'])
        attainment_percent = max(0.0, ar_tgt_percent + 100.0)
        icu_stores.append({
            'store_name': store.name,
            'status': status,
            'note': meta['note'],
            'act': total_sales,
            'target_mtd': total_target,
            'attainment_percent': attainment_percent,
            'progress_percent': min(max(attainment_percent, 0.0), 100.0),
            'tone_card': meta['tone_card'],
            'tone_badge': meta['tone_badge'],
            'tone_value': meta['tone_value'],
            'tone_bar_bg': meta['tone_bar_bg'],
            'tone_bar_fill': meta['tone_bar_fill'],
        })

    return jsonify({
        'summary': summary,
        'day_summary': day_summary,
        'sales_data': sales_data,
        'sbase_sales_data': sbase_sales_data,
        'target_data': target_data,
        'last_year_data': last_year_data,
        'labels': labels,
        'current_month': current_month,
        'current_year': current_year,
        'current_date': today.isoformat(),
        'selected_start_date': start_date.strftime('%Y-%m-%d'),
        'selected_end_date': end_date.strftime('%Y-%m-%d'),
        'selected_start_date_display': _format_header_date(start_date),
        'selected_end_date_display': _format_header_date(end_date),
        'store_performance_data': store_performance_data,
        'top_stores_ads': top_stores_ads,
        'top_attainment_ar': top_attainment_ar,
        'mtd_metrics_by_day': mtd_metrics_by_day,
        'top_products': top_products,
        'top_products_total_units': top_products_total_units,
        'store_product_mix': store_product_mix,
        'pos_sold_products_by_store': pos_sold_products_by_store,
        'icu_stores': icu_stores,
        'wastage_performance': wastage_performance,
        'discount_performance': discount_performance,
        'icount_tool_tracker': icount_tool_tracker,
        'entity_label': 'Store',
        'entity_label_plural': 'Stores',
        'cluster_name': store.name,
        'team_name': f'{store.name} Dashboard',
        'store_scope': store_scope,
    })




# Daily Report ===================
DAILY_REPORT_FORM_FIELDS = [
    'pos_gross_sales', 'pos_net_sales', 'pos_tc',
    'ci_regular_gross_sales', 'ci_regular_net_sales', 'ci_tc',
    'ci_number', 'ci_sales_discount',
    'boothselling_sales', 'boothselling_tc',
    'bulk_order_sales', 'bulk_order_tc',
    'reseller_sales', 'reseller_tc',
    'tieup_sales', 'tieup_tc',
    'gow_sales', 'gow_tc',
    'ambulant_sales', 'ambulant_tc',
    'extended_hours_sales', 'extended_hours_tc',
    'gds_sales', 'gds_tc',
    'grab_sales', 'grab_tc',
    'foodpanda_sales', 'foodpanda_tc',
    'paymaya_sales', 'paymaya_tc',
    'gcash_sales', 'gcash_tc',
    'ldts_gc', 'ldts_rolls', 'ldts_premium',
    'ending_inv_gc', 'ending_inv_rolls', 'ending_inv_premium',
    'spoilage_gc', 'spoilage_rolls', 'spoilage_premium', 'spoilage_others',
    'senior_pwd_discount', 'promo_ldts_discount', 'bulk_orders_discount',
    'total_net_spoilage', 'spoilage_percentage', 'mtd_percentage',
]


def _daily_report_param(name):
    value = str(request.form.get(name) or request.args.get(name) or '').strip()
    if value.lower() in ('undefined', 'null', 'none'):
        return ''
    return value


def _daily_report_json_value(value):
    if value is None:
        return ''
    if isinstance(value, (int, float, str)):
        return value
    try:
        return float(value)
    except (ValueError, TypeError):
        return str(value)



def _parse_iso_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return None
        



def _build_missing_report_dates(store_id, month_start, cutoff_date):
    if not store_id or not month_start or not cutoff_date or cutoff_date < month_start:
        return []

    first_report_date = (
        DailyReport.query
        .filter(DailyReport.store_id == store_id)
        .with_entities(func.min(DailyReport.report_date))
        .scalar()
    )
    if not first_report_date or first_report_date > cutoff_date:
        return []

    start_date = max(month_start, first_report_date)
    existing_dates = {
        row.report_date for row in DailyReport.query.filter(
            DailyReport.store_id == store_id,
            DailyReport.report_date >= start_date,
            DailyReport.report_date <= cutoff_date,
        ).all()
        if row.report_date
    }

    missing_dates = []
    cursor = start_date
    while cursor <= cutoff_date:
        if cursor not in existing_dates:
            missing_dates.append({
                'iso': cursor.strftime('%Y-%m-%d'),
                'label': cursor.strftime('%b %d, %Y'),
            })
        cursor += timedelta(days=1)
    return missing_dates
       

@api_handles.route('/daily_report', methods=['GET', 'POST'])
@login_required
def daily_report_data():
    if current_user.role != 'Store Manager':
        return {'type': 'error', 'message': 'Access denied. Only Store Managers can access this page.'}

    store = Store.query.filter_by(manager_id=current_user.id).first()
    if not store:
        return {'type': 'error', 'message': 'You are not assigned to any store yet.'}

    recent_reports = (
        DailyReport.query.filter_by(store_id=store.id)
        .order_by(DailyReport.report_date.desc())
        .limit(10)
        .all()
    )

    date_param = _daily_report_param('date')
    explicit_date_in_query = bool(date_param)
    lock_report_date = _daily_report_param('lock_date') == '1'

    today_date = date.today()
    selected_date = (
        _parse_iso_date(date_param)
        or _parse_iso_date(session.get('login_selected_date'))
        or today_date
    )
    if selected_date > today_date:
        selected_date = today_date

    if explicit_date_in_query:
        session['login_selected_date'] = selected_date.strftime('%Y-%m-%d')

    missing_dates = []
    if not explicit_date_in_query:
        month_start = selected_date.replace(day=1)
        cutoff_date = min(selected_date, today_date - timedelta(days=1))
        missing_dates = _build_missing_report_dates(store.id, month_start, cutoff_date)

    selected_report = DailyReport.query.filter_by(store_id=store.id, report_date=selected_date).first()

    initial_form_values = {}
    if selected_report:
        for field_name in DAILY_REPORT_FORM_FIELDS:
            initial_form_values[field_name] = _daily_report_json_value(getattr(selected_report, field_name, ''))

    pos_sales_autofill = {
        'source': '',
        'label': '',
        'rows_count': 0,
        'pos_gross_sales': 0.0,
        'pos_net_sales': 0.0,
    }
    pos_staging = _get_pos_sold_staging(store.id, selected_date)
    pos_sold_items_for_autofill = _get_staged_pos_sold_items(pos_staging)
    if pos_sold_items_for_autofill:
        from .views import _build_pos_sales_autofill_totals
        pos_sales_autofill.update(_build_pos_sales_autofill_totals(pos_sold_items_for_autofill))
        pos_sales_autofill['source'] = 'staged'
        pos_sales_autofill['label'] = 'Saved POS Sold data'
    elif selected_report:
        saved_pos_items = (
            PosSold.query.filter_by(daily_report_id=selected_report.id)
            .order_by(PosSold.id.asc())
            .all()
        )
        if saved_pos_items:
            from .views import _build_pos_sales_autofill_totals
            pos_sales_autofill.update(_build_pos_sales_autofill_totals(saved_pos_items))
            pos_sales_autofill['source'] = 'saved'
            pos_sales_autofill['label'] = 'Submitted POS sold data'

    pos_fields_blank = (
        not selected_report
        or (
            not float(getattr(selected_report, 'pos_gross_sales', 0) or 0)
            and not float(getattr(selected_report, 'pos_net_sales', 0) or 0)
        )
    )
    if pos_sales_autofill['source'] and pos_fields_blank:
        initial_form_values['pos_gross_sales'] = pos_sales_autofill['pos_gross_sales']
        initial_form_values['pos_net_sales'] = pos_sales_autofill['pos_net_sales']

    recent_data = [
        {
            'report_date': report.report_date.strftime('%Y-%m-%d') if report.report_date else '',
            'date_label': report.report_date.strftime('%b %d, %Y') if report.report_date else '-',
            'status': report.status or '',
            'total_net_sales': float((report.pos_net_sales or 0) + (report.ci_regular_net_sales or 0)),
            'total_tc': int((report.pos_tc or 0) + (report.ci_tc or 0)),
            'submitted_at_label': report.submitted_at.strftime('%b %d, %Y %I:%M %p') if report.submitted_at else '-',
        }
        for report in recent_reports
    ]

    return {
        'type': 'success',
        'store': {'id': store.id, 'name': store.name},
        'selected_report_date': selected_date.strftime('%Y-%m-%d'),
        'today': today_date.strftime('%Y-%m-%d'),
        'lock_report_date': lock_report_date,
        'missing_dates': missing_dates,
        'next_missing_date': missing_dates[0]['iso'] if missing_dates else None,
        'initial_form_values': initial_form_values,
        'pos_sales_autofill': pos_sales_autofill,
        'recent_reports': recent_data,
    }


# Store - Manager POS SOLD
def _pos_sold_number(value):
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        return 0
    return int(number) if number.is_integer() else number


def _pos_sold_item_dict(item):
    if isinstance(item, dict):
        getter = item.get
    else:
        def getter(key, default=None):
            return getattr(item, key, default)
    return {
        'product_name': str(getter('product_name') or ''),
        'quantity': _pos_sold_number(getter('quantity')),
        'gross_sales': float(getter('gross_sales') or 0),
        'discount': float(getter('discount') or 0),
        'net_sales': float(getter('net_sales') or 0),
    }


@api_handles.route('/store_manager_pos_sold', methods=['GET', 'POST'])
@login_required
def store_manager_pos_sold_data():
    role = (current_user.role or '').strip()
    if role not in ('Store Manager', 'Inventory Staff'):
        return {'type': 'error', 'message': 'Access denied. Only Store Manager or Inventory Staff can access this page.'}

    store = _resolve_store_for_store_scope_user()
    if not store:
        return {'type': 'error', 'message': 'You are not assigned to any store yet.'}

    today_date = date.today()
    date_param = _daily_report_param('date')
    explicit_date_in_query = bool(date_param)
    selected_date = _parse_iso_date(date_param) or today_date
    if selected_date > today_date:
        selected_date = today_date
    selected_report_date = selected_date.strftime('%Y-%m-%d')

    missing_dates = []
    if not explicit_date_in_query:
        month_start = selected_date.replace(day=1)
        cutoff_date = min(selected_date, today_date - timedelta(days=1))
        missing_dates = _build_missing_report_dates(store.id, month_start, cutoff_date)

    pos_scan_success = _daily_report_param('pos_scan_success') == '1'
    try:
        pos_scan_rows = int(_daily_report_param('pos_scan_rows') or 0)
    except (TypeError, ValueError):
        pos_scan_rows = 0
    guide_mode = _daily_report_param('guide') == '1'
    show_pos_flow_guide = role == 'Store Manager' and guide_mode

    selected_report = DailyReport.query.filter_by(store_id=store.id, report_date=selected_date).first()
    draft_pos_sold_items = _get_pos_sold_draft(store.id, selected_date)
    pos_staging = _get_pos_sold_staging(store.id, selected_date)
    staged_pos_sold_items = _get_staged_pos_sold_items(pos_staging)

    pos_sold_items = draft_pos_sold_items if draft_pos_sold_items else []
    pos_sold_source = 'draft' if draft_pos_sold_items else 'none'
    pos_sold_locked = bool(pos_staging)
    current_z_reading_image_link = ''
    current_z_reading_image_preview_url = ''
    saved_pos_sold_items = []

    if pos_staging:
        pos_sold_items = staged_pos_sold_items
        pos_sold_source = 'staged'
        current_z_reading_image_link = str(pos_staging.z_reading_image_path or '').strip()
        current_z_reading_image_preview_url = _build_drive_image_preview_url(current_z_reading_image_link)

    if selected_report:
        saved_pos_sold_items = (
            PosSold.query.filter_by(daily_report_id=selected_report.id)
            .order_by(PosSold.id.asc())
            .all()
        )
        pos_sold_locked = bool(pos_sold_locked or saved_pos_sold_items)
        for saved_item in saved_pos_sold_items:
            candidate_link = str(getattr(saved_item, 'z_reading_image_path', '') or '').strip()
            if candidate_link:
                current_z_reading_image_link = candidate_link
                current_z_reading_image_preview_url = _build_drive_image_preview_url(candidate_link)
                break
        if saved_pos_sold_items:
            pos_sold_items = saved_pos_sold_items
            pos_sold_source = 'saved'

    if selected_report and not saved_pos_sold_items and not pos_staging and not draft_pos_sold_items:
        selected_report = None
    if selected_report and pos_sold_source == 'draft' and not pos_staging:
        selected_report = None

    item_rows = [_pos_sold_item_dict(item) for item in (pos_sold_items or [])]
    motif_charge_payload = _build_motif_charge_payload_from_pos_items(item_rows)

    motif_product_options = []
    if role == 'Store Manager' and motif_charge_payload:
        motif_product_options = [
            {
                'id': int(product.id),
                'code': str(product.code or ''),
                'description': product.description,
                'price': float(product.sp_p or product.sp_np or 0.0),
            }
            for product in ProductMaster.query.order_by(ProductMaster.description.asc()).all()
            if (
                (product.description or '').strip()
                and not (
                    'additional charge' in (product.description or '').strip().lower()
                    and 'motif' in (product.description or '').strip().lower()
                )
            )
        ]

    export_url = ''
    if role == 'Inventory Staff':
        export_url = url_for(
            'views.store_manager_data_export',
            type='pos-sold',
            store_id=store.id,
            date=selected_report_date,
        )

    return {
        'type': 'success',
        'role': role,
        'store': {'id': store.id, 'name': store.name},
        'today': today_date.strftime('%Y-%m-%d'),
        'selected_report_date': selected_report_date,
        'report_status': (selected_report.status or '') if selected_report else '',
        'pos_sold_items': item_rows,
        'pos_sold_source': pos_sold_source,
        'pos_sold_locked': pos_sold_locked,
        'pos_sold_day_finalized': bool(_is_operational_day_finalized(store.id, selected_date)),
        'missing_dates': missing_dates,
        'next_missing_date': missing_dates[0]['iso'] if missing_dates else None,
        'guide_mode': guide_mode,
        'show_pos_flow_guide': show_pos_flow_guide,
        'pos_scan_success': pos_scan_success,
        'pos_scan_rows': pos_scan_rows,
        'z_reading': {
            'link': current_z_reading_image_link,
            'preview_url': current_z_reading_image_preview_url,
        },
        'motif_charge_payload': motif_charge_payload,
        'motif_product_options': motif_product_options,
        'export_url': export_url,
    }




@api_handles.route('/store_manager_pos_sold_scan', methods=['POST'])
@login_required
def store_manager_pos_sold_scan():
    if current_user.role != 'Store Manager':
        return {'type': 'error', 'message': 'Access denied.'}

    try:
        store = Store.query.filter_by(manager_id=current_user.id).first()
        if not store:
            return {'type': 'error', 'message': 'You are not assigned to any store.'}

        report_date_str = (request.form.get('report_date') or '').strip()
        report_date = datetime.strptime(report_date_str, '%Y-%m-%d').date() if report_date_str else date.today()
        if report_date > date.today():
            return {'type': 'error', 'message': 'Report date cannot be in the future.'}

        upload_file = request.files.get('pos_file')
        if not upload_file or upload_file.filename == '':
            return {'type': 'error', 'message': 'Please select a POS Excel file to upload.'}

        filename = (upload_file.filename or '').lower()
        if not filename.endswith(('.xls', '.xlsx')):
            return {'type': 'error', 'message': 'Please upload an Excel file (.xls or .xlsx).'}

        parsed_items = _extract_pos_sold_items_from_excel(upload_file, store=store, expected_report_date=report_date)

        report = DailyReport.query.filter_by(store_id=store.id, report_date=report_date).first()
        if report and PosSold.query.filter_by(daily_report_id=report.id).first():
            return {'type': 'error', 'message': 'POS sold for this report date has already been uploaded. Upload is allowed once only.'}
        if _get_pos_sold_staging(store.id, report_date):
            return {'type': 'error', 'message': 'POS Sold is already saved for this date.'}

        _set_pos_sold_draft(store.id, report_date, parsed_items)

        try:
            log_audit_event(
                action='report.pos_sold.review',
                entity_type='Store',
                entity_id=store.id,
                reason='Store manager extracted POS sold items from Excel for review.',
                details={
                    'store_id': store.id,
                    'report_date': report_date.strftime('%Y-%m-%d'),
                    'filename': upload_file.filename,
                    'rows_extracted': len(parsed_items),
                },
            )
        except Exception:
            pass
        db.session.commit()

        return {
            'type': 'success',
            'report_date': report_date.strftime('%Y-%m-%d'),
            'rows_extracted': len(parsed_items),
        }

    except ValueError as exc:
        db.session.rollback()
        return {'type': 'error', 'message': str(exc)}
    except Exception as exc:
        db.session.rollback()
        return {'type': 'error', 'message': f'Error uploading POS sold file: {str(exc)}'}



@api_handles.route('/store_manager_pos_sold_clear', methods=['POST'])
@login_required
def store_manager_pos_sold_clear():
    if current_user.role != 'Store Manager':
        return {'type': 'error', 'message': 'Access denied.'}

    try:
        store = Store.query.filter_by(manager_id=current_user.id).first()
        if not store:
            return {'type': 'error', 'message': 'You are not assigned to any store.'}

        report_date_str = (request.form.get('report_date') or '').strip()
        report_date = datetime.strptime(report_date_str, '%Y-%m-%d').date() if report_date_str else date.today()

        cleared_items = _pop_pos_sold_draft(store.id, report_date)
        db.session.commit()

        return {
            'type': 'success',
            'cleared': bool(cleared_items),
            'report_date': report_date.strftime('%Y-%m-%d'),
            'message': 'Extracted POS sold review data cleared.' if cleared_items else 'No extracted POS sold review data found to clear.',
        }

    except Exception as exc:
        db.session.rollback()
        return {'type': 'error', 'message': f'Error clearing extracted data: {str(exc)}'}




@api_handles.route('/store_manager_pos_sold_delete_all', methods=['POST'])
@login_required
def store_manager_pos_sold_delete_all():
    """Delete all saved POS Sold data and clear reflected inventory sold data"""
    if current_user.role != 'Store Manager':
        return {'type': 'error', 'message': 'Access denied.'}

    try:
        store = Store.query.filter_by(manager_id=current_user.id).first()
        if not store:
            return {'type': 'error', 'message': 'You are not assigned to any store.'}

        report_date_str = (request.form.get('report_date') or '').strip()
        report_date = datetime.strptime(report_date_str, '%Y-%m-%d').date() if report_date_str else date.today()

        if _is_operational_day_finalized(store.id, report_date):
            return {
                'type': 'error',
                'message': (
                    f'End of Day is already done for {report_date.strftime("%B %d, %Y")}. '
                    'POS Sold can no longer be deleted. Contact an Admin to unfinalize the day.'
                ),
            }

        report = DailyReport.query.filter_by(
            store_id=store.id,
            report_date=report_date
        ).first()
        pos_items = (
            PosSold.query.filter_by(daily_report_id=report.id).all()
            if report else []
        )
        staging = _get_pos_sold_staging(store.id, report_date)
        draft_items = _get_pos_sold_draft(store.id, report_date)

        if not pos_items and not staging and not draft_items:
            return {
                'type': 'success',
                'deleted': False,
                'report_date': report_date.strftime('%Y-%m-%d'),
                'message': 'No POS Sold data found to delete for this date.',
            }

        deleted_count = len(pos_items)
        total_quantity = sum(int(item.quantity or 0) for item in pos_items)

        for item in pos_items:
            db.session.delete(item)

        if report:
            report.pos_gross_sales = 0.0
            report.pos_net_sales = 0.0
            report.pos_tc = 0
            report.pos_motif_breakdown_json = '[]'

        if staging:
            db.session.delete(staging)
        if draft_items:
            _pop_pos_sold_draft(store.id, report_date)

        _reconcile_pos_sold_quantities_to_inventory(store.id, report_date, {})

        if report:
            from .admin import _delete_empty_pending_report
            _delete_empty_pending_report(report)

        try:
            log_audit_event(
                action='report.pos_sold.delete_all',
                entity_type='Store',
                entity_id=store.id,
                reason='Store manager deleted all POS Sold records and cleared reflected inventory data.',
                details={
                    'store_id': store.id,
                    'report_date': report_date.strftime('%Y-%m-%d'),
                    'pos_records_deleted': deleted_count,
                    'total_quantity': total_quantity,
                },
            )
        except Exception:
            pass

        db.session.commit()
        return {
            'type': 'success',
            'deleted': True,
            'report_date': report_date.strftime('%Y-%m-%d'),
            'message': f'✓ Deleted {deleted_count} POS Sold record(s). Cleared Sold data from InvenSync.',
        }
    except Exception as exc:
        db.session.rollback()
        return {'type': 'error', 'message': f'Error deleting POS Sold data: {str(exc)}'}


@api_handles.route('/store_manager_pos_sold_save', methods=['POST'])
@login_required
def store_manager_pos_sold_save():
    if current_user.role != 'Store Manager':
        return {'type': 'error', 'message': 'Access denied.'}

    try:
        store = Store.query.filter_by(manager_id=current_user.id).first()
        if not store:
            return {'type': 'error', 'message': 'You are not assigned to any store.'}

        report_date_str = (request.form.get('report_date') or '').strip()
        report_date = datetime.strptime(report_date_str, '%Y-%m-%d').date() if report_date_str else date.today()
        redirect_to = (request.form.get('redirect_to') or '').strip().lower()
        if report_date > date.today():
            return {'type': 'error', 'message': 'Report date cannot be in the future.'}

        existing_report = DailyReport.query.filter_by(store_id=store.id, report_date=report_date).first()
        if existing_report and PosSold.query.filter_by(daily_report_id=existing_report.id).first():
            return {'type': 'error', 'message': 'POS sold for this report date has already been uploaded. Submission is allowed once only.'}
        if _get_pos_sold_staging(store.id, report_date):
            return {'type': 'error', 'message': 'POS Sold is already saved for this date.'}

        draft_pos_sold_items = _get_pos_sold_draft(store.id, report_date)
        if not draft_pos_sold_items:
            return {
                'type': 'error',
                'message': (
                    f'POS Sold is not yet scanned for {report_date.strftime("%B %d, %Y")}. '
                    f'Please attach the POS Sold file and click Scan Data before saving.'
                ),
            }

        motif_breakdown_raw = (request.form.get('motif_breakdown_json') or '').strip()
        try:
            motif_breakdown = json.loads(motif_breakdown_raw) if motif_breakdown_raw else {}
        except (TypeError, ValueError):
            motif_breakdown = {}
        motif_rows = _validate_saved_motif_rows(draft_pos_sold_items, motif_breakdown)

        z_reading_image_file = request.files.get('z_reading_image')
        z_reading_base64 = (request.form.get('z_reading_image_base64') or '').strip()
        z_reading_name = (request.form.get('z_reading_image_name') or '').strip()
        z_reading_mime = (request.form.get('z_reading_image_mime') or '').strip()

        has_uploaded_file = bool(z_reading_image_file and (z_reading_image_file.filename or '').strip())
        has_base64_image = bool(z_reading_base64)

        drive_file = None
        if has_uploaded_file:
            if not _is_allowed_image_filename(z_reading_image_file.filename):
                return {'type': 'error', 'message': 'Please upload an image file (.png, .jpg, .jpeg, .webp).'}
            drive_file = _upload_z_reading_to_google_drive(z_reading_image_file, store, report_date)
        elif has_base64_image:
            if ',' in z_reading_base64 and z_reading_base64.lower().startswith('data:'):
                z_reading_base64 = z_reading_base64.split(',', 1)[1].strip()

            fallback_name = z_reading_name or 'z_reading_image.jpg'
            if not _is_allowed_image_filename(fallback_name):
                return {'type': 'error', 'message': 'Stored image is invalid. Please attach a valid image again.'}

            try:
                decoded_bytes = base64.b64decode(z_reading_base64, validate=True)
            except (ValueError, binascii.Error):
                return {'type': 'error', 'message': 'Stored image is invalid or corrupted. Please attach the image again.'}

            drive_file = _upload_z_reading_bytes_to_google_drive(
                file_bytes=decoded_bytes,
                original_name=fallback_name,
                mime_type=(z_reading_mime or 'application/octet-stream'),
                store=store,
                report_date=report_date,
            )

        drive_link = (drive_file.get('web_view_link') or drive_file.get('web_content_link') or '').strip() if drive_file else ''

        staging = PosSoldStaging(
            store_id=store.id,
            report_date=report_date,
            items_json=json.dumps(draft_pos_sold_items),
            motif_breakdown_json=json.dumps(motif_rows),
            z_reading_image_path=drive_link or None,
            saved_by=current_user.id,
        )
        db.session.add(staging)
        saved_quantities = _build_complete_pos_quantities(draft_pos_sold_items, motif_rows)
        _ensure_invensync_inventory_for_pos_save(store, report_date, current_user.id)
        reflected_in_inventory = _reconcile_pos_sold_quantities_to_inventory(
            store.id,
            report_date,
            saved_quantities,
        )
        if not reflected_in_inventory:
            raise RuntimeError('InvenSync could not be initialized for this report date.')
        _pop_pos_sold_draft(store.id, report_date)
        report = _ensure_daily_report_exists(store.id, report_date, current_user.id)
        has_existing_pos = PosSold.query.filter_by(daily_report_id=report.id).first() is not None
        if not has_existing_pos:
            _commit_pos_sold_from_staging_items(
                report,
                draft_pos_sold_items,
                z_reading_path=drive_link or None,
                motif_json=json.dumps(motif_rows),
            )

        try:
            log_audit_event(
                action='report.pos_sold.save',
                entity_type='PosSoldStaging',
                entity_id=staging.id,
                reason='Store manager saved reviewed POS sold rows.',
                details={
                    'store_id': store.id,
                    'report_date': report_date.strftime('%Y-%m-%d'),
                    'rows_saved': len(draft_pos_sold_items),
                    'z_reading_drive_file_id': drive_file.get('file_id', '') if drive_file else '',
                    'z_reading_drive_link': drive_link,
                },
            )
        except Exception:
            pass
        db.session.delete(staging)
        db.session.flush()
        db.session.commit()

        session['login_selected_date'] = report_date.strftime('%Y-%m-%d')
        if motif_rows:
            level = 'success'
            message = f'POS Sold for {report_date.strftime("%B %d, %Y")} saved and reflected in InvenSync.'
        else:
            level = 'info'
            message = (
                f'POS Sold for {report_date.strftime("%B %d, %Y")} saved and reflected in InvenSync. '
                'If Additional Charge for Motif was detected, you can complete the breakdown later from InvenSync.'
            )
        return {
            'type': 'success',
            'level': level,
            'message': message,
            'report_date': report_date.strftime('%Y-%m-%d'),
            'redirect_to': redirect_to,
        }

    except Exception as exc:
        db.session.rollback()
        return {'type': 'error', 'message': f'Error saving POS Sold: {str(exc)}'}


@api_handles.route('/store_manager_pos_sold_upload_z_reading', methods=['POST'])
@login_required
def store_manager_pos_sold_upload_z_reading():
    if current_user.role != 'Store Manager':
        return {'type': 'error', 'message': 'Access denied.'}

    try:
        store = Store.query.filter_by(manager_id=current_user.id).first()
        if not store:
            return {'type': 'error', 'message': 'You are not assigned to any store.'}

        report_date_str = (request.form.get('report_date') or '').strip()
        report_date = datetime.strptime(report_date_str, '%Y-%m-%d').date() if report_date_str else date.today()

        staging = _get_pos_sold_staging(store.id, report_date)
        report = DailyReport.query.filter_by(store_id=store.id, report_date=report_date).first()
        pos_items = (
            PosSold.query
            .filter_by(daily_report_id=report.id)
            .order_by(PosSold.id.asc())
            .all()
        ) if report else []
        if not staging and not pos_items:
            return {'type': 'error', 'message': 'No saved POS Sold data was found for this date.'}

        z_reading_image_file = request.files.get('z_reading_image')
        if not z_reading_image_file or not (z_reading_image_file.filename or '').strip():
            return {'type': 'error', 'message': 'Please choose an image file to upload.'}
        if not _is_allowed_image_filename(z_reading_image_file.filename):
            return {'type': 'error', 'message': 'Please upload an image file (.png, .jpg, .jpeg, .webp).'}

        drive_file = _upload_z_reading_to_google_drive(z_reading_image_file, store, report_date)
        drive_link = (drive_file.get('web_view_link') or drive_file.get('web_content_link') or '').strip()
        if not drive_link:
            return {'type': 'error', 'message': 'Uploaded image link is missing. Please try again.'}

        if staging:
            staging.z_reading_image_path = drive_link
        else:
            for item in pos_items:
                item.z_reading_image_path = drive_link

        try:
            log_audit_event(
                action='report.pos_sold.upload_z_reading',
                entity_type='PosSoldStaging' if staging else 'DailyReport',
                entity_id=staging.id if staging else report.id,
                reason='Store manager uploaded Z reading image for saved POS Sold data.',
                details={
                    'store_id': store.id,
                    'report_date': report_date.strftime('%Y-%m-%d'),
                    'rows_updated': len(_get_staged_pos_sold_items(staging)) if staging else len(pos_items),
                    'z_reading_drive_file_id': drive_file.get('file_id', ''),
                    'z_reading_drive_link': drive_link,
                },
            )
        except Exception:
            pass
        db.session.commit()
        return {
            'type': 'success',
            'report_date': report_date.strftime('%Y-%m-%d'),
            'message': 'Z Reading image uploaded successfully.',
        }
    except Exception as exc:
        db.session.rollback()
        return {'type': 'error', 'message': f'Error uploading Z Reading image: {str(exc)}'}




# Store Data v2 ==================

SD_REPORT_FIELDS = (
    'pos_gross_sales', 'ci_regular_gross_sales',
    'gds_sales', 'gds_tc', 'grab_sales', 'grab_tc', 'foodpanda_sales', 'foodpanda_tc',
    'boothselling_sales', 'boothselling_tc', 'bulk_order_sales', 'bulk_order_tc',
    'reseller_sales', 'reseller_tc', 'tieup_sales', 'tieup_tc',
    'ambulant_sales', 'ambulant_tc',
    'senior_pwd_discount', 'promo_ldts_discount', 'bulk_orders_discount',
    'pos_qty_gc', 'pos_qty_rolls', 'pos_qty_premium',
    'pos_qty_cheesy_ensay', 'pos_qty_slices', 'pos_qty_mamon',
    'ending_inv_gc', 'ending_inv_rolls', 'ending_inv_premium',
)


def _sd_clean(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def _sd_serialize_report(report):
    calc = getattr(report, 'calc', None) or {}
    if not isinstance(calc, dict):
        calc = dict(vars(calc))
    row = {
        'id': int(report.id),
        'status': report.status or '',
        'report_date': report.report_date.strftime('%Y-%m-%d') if report.report_date else '',
        'calc': {key: _sd_clean(value) for key, value in calc.items()},
    }
    for field in SD_REPORT_FIELDS:
        row[field] = _sd_clean(getattr(report, field, None)) or 0
    return row


@api_handles.route('/store_manager_store_data', methods=['GET', 'POST'])
@login_required
def store_manager_store_data_v2():
    if current_user.role != 'Store Manager':
        return {'type': 'error', 'message': 'Access denied. Only Store Managers can access this page.'}

    store = Store.query.filter_by(manager_id=current_user.id).first()
    if not store:
        return {'type': 'error', 'message': 'You are not assigned to any store yet.'}

    today = date.today()
    try:
        month_int = int(request.form.get('month') or request.args.get('month') or today.month)
        year_int = int(request.form.get('year') or request.args.get('year') or today.year)
        _, num_days = monthrange(year_int, month_int)
        start_date = date(year_int, month_int, 1)
        end_date = date(year_int, month_int, num_days)
    except (ValueError, TypeError):
        return {'type': 'error', 'message': 'Invalid month or year.'}

    reports = DailyReport.query.filter(
        DailyReport.store_id == store.id,
        DailyReport.report_date >= start_date,
        DailyReport.report_date <= end_date
    ).all()
    _coalesce_numeric_fields_for_reports(reports)
    _apply_pos_qty_from_pos_categories(reports)
    _apply_ending_inventory_from_invensync(reports)
    approved_reports = [report for report in reports if (report.status or '') == 'Approved']

    targets = StoreTarget.query.filter(
        StoreTarget.store_id == store.id,
        StoreTarget.target_date >= start_date,
        StoreTarget.target_date <= end_date
    ).all()

    targets_by_date = {}
    for target in targets:
        targets_by_date[target.target_date.strftime('%Y-%m-%d')] = {
            'target_net': target.target_net,
            'last_year_net': target.last_year_net,
            'gbi_target': target.gbi_target
        }

    daily_targets = _aggregate_targets_by_day(targets)
    acc_daily_targets = _build_acc_targets_by_day(year_int, month_int, daily_targets)
    acc_daily_sales = _build_acc_sales_by_day(year_int, month_int, approved_reports)
    mtd_metrics_by_day = _build_mtd_metrics_by_day(year_int, month_int, acc_daily_sales, acc_daily_targets)
    _attach_report_calc_fields(
        reports,
        daily_targets,
        acc_targets_by_day=acc_daily_targets,
        acc_sales_by_day=acc_daily_sales
    )
    summary = _build_cluster_manager_summary(approved_reports, targets)

    reports_by_date = {
        date_key: [_sd_serialize_report(report) for report in day_reports]
        for date_key, day_reports in _group_reports_by_date(reports).items()
    }

    cutoff_date = end_date
    if year_int == today.year and month_int == today.month:
        cutoff_date = today - timedelta(days=1)

    missing_dates = _build_missing_report_dates(store.id, start_date, cutoff_date)
    next_missing_date = missing_dates[0]['iso'] if missing_dates else None

    pos_reports = (
        DailyReport.query
        .join(PosSold, PosSold.daily_report_id == DailyReport.id)
        .filter(DailyReport.store_id == store.id)
        .group_by(DailyReport.id)
        .order_by(DailyReport.report_date.desc(), DailyReport.id.desc())
        .all()
    )
    pos_report_ids = [report.id for report in pos_reports]
    pos_items_by_report = {}
    if pos_report_ids:
        pos_items = (
            PosSold.query
            .filter(PosSold.daily_report_id.in_(pos_report_ids))
            .order_by(PosSold.daily_report_id.asc(), PosSold.id.asc())
            .all()
        )
        for item in pos_items:
            if _is_grand_total_product_name(item.product_name):
                continue
            pos_items_by_report.setdefault(int(item.daily_report_id), []).append({
                'product_name': item.product_name,
                'quantity': int(item.quantity or 0),
                'net_sales': float(item.net_sales or 0.0),
            })

    pos_modal_payload = [
        {
            'report_id': int(report.id),
            'date': report.report_date.strftime('%Y-%m-%d') if report.report_date else '',
            'label': report.report_date.strftime('%B %d, %Y') if report.report_date else '',
            'items': pos_items_by_report.get(int(report.id), []),
        }
        for report in pos_reports
    ]

    return {
        'type': 'success',
        'store': {'id': int(store.id), 'name': store.name},
        'filters': {'month': month_int, 'year': year_int},
        'days_in_month': num_days,
        'today': {'year': today.year, 'month': today.month, 'day': today.day},
        'summary': summary,
        'reports_by_date': reports_by_date,
        'targets_by_date': targets_by_date,
        'daily_targets': daily_targets,
        'acc_daily_targets': acc_daily_targets,
        'acc_daily_sales': acc_daily_sales,
        'mtd_metrics_by_day': mtd_metrics_by_day,
        'total_reports': len(reports),
        'approved_reports_count': len(approved_reports),
        'missing_dates': missing_dates,
        'next_missing_date': next_missing_date,
        'pos_modal_payload': pos_modal_payload,
    }



# ==============================================================
# Store Manager - Delivery =====================================
# ==============================================================


def _rso_number(value):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if number.is_integer() else number


def _rso_item_dict(item):
    if isinstance(item, dict):
        getter = item.get
    else:
        def getter(key, default=None):
            return getattr(item, key, default)
    return {
        'product_code': str(getter('product_code') or ''),
        'product_name': str(getter('product_name') or ''),
        'is_manual': bool(getter('is_manual')),
        'manual_note': str(getter('manual_note') or ''),
        'rso_no': str(getter('rso_no') or ''),
        'quantity': _rso_number(getter('quantity')),
        'received_quantity': _rso_number(getter('received_quantity')),
    }


@api_handles.route('/store_manager_delivery', methods=['GET', 'POST'])
@login_required
def store_manager_delivery_data():
    role = (current_user.role or '').strip()
    if role not in ('Store Manager', 'Inventory Staff'):
        return {'type': 'error', 'message': 'Access denied. Only Store Manager or Inventory Staff can access this page.'}

    store = _resolve_store_for_store_scope_user()
    if not store:
        return {'type': 'error', 'message': 'You are not assigned to any store yet.'}

    today_date = date.today()
    selected_date = _parse_iso_date(_daily_report_param('date')) or today_date
    if selected_date > today_date:
        selected_date = today_date

    selected_report_date = selected_date.strftime('%Y-%m-%d')
    source_data = {}
    for upload_source in ('delivery', 'bulk'):
        draft_items = _get_rso_draft(store.id, selected_date, upload_source)
        draft_meta = _get_rso_draft_meta(store.id, selected_date, upload_source) if draft_items else {}
        items = draft_items
        status = 'draft' if draft_items else 'none'
        if not items:
            query = RsoDelivery.query.filter_by(
                store_id=store.id,
                report_date=selected_date,
            )
            query = query.filter(_rso_source_filter(upload_source))
            items = query.order_by(RsoDelivery.id.asc()).all()
            status = 'saved' if items else 'none'
        item_rso_no, clean_items = _split_rso_meta_and_items(items)
        source_data[upload_source] = {
            'items': [_rso_item_dict(item) for item in _enrich_rso_items_with_product_code(clean_items)],
            'status': status,
            'rso_no': item_rso_no or '',
            'filename': draft_meta.get('filename', ''),
        }

    guide_mode = _daily_report_param('guide') == '1'
    with db.session.no_autoflush:
        has_delivery = RsoDelivery.query.filter_by(store_id=store.id).first()
        has_draft = RsoDeliveryDraft.query.filter_by(store_id=store.id).first()
    show_delivery_guide = role == 'Store Manager' and (
        guide_mode
        or not (has_delivery or has_draft)
    )

    export_url = ''
    if role == 'Inventory Staff':
        export_url = url_for(
            'views.store_manager_data_export',
            type='delivery',
            store_id=store.id,
            date=selected_report_date,
        )

    manual_products = [
        {
            'id': int(product.id),
            'code': str(product.code or ''),
            'description': product.description or '',
        }
        for product in ProductMaster.query.order_by(ProductMaster.description.asc()).all()
    ]

    return {
        'type': 'success',
        'role': role,
        'store': {'id': store.id, 'name': store.name},
        'today': today_date.strftime('%Y-%m-%d'),
        'selected_report_date': selected_report_date,
        'delivery_data': source_data['delivery'],
        'bulk_data': source_data['bulk'],
        'delivery_day_finalized': bool(_is_operational_day_finalized(store.id, selected_date)),
        'show_delivery_guide': show_delivery_guide,
        'guide_mode': guide_mode,
        'manual_products': manual_products,
        'export_url': export_url,
    }



# Store Manager - TAF Charge SL ===========================


def _taf_form_guard():
    if current_user.role != 'Store Manager':
        return None, {'type': 'error', 'message': 'Access denied. Only Store Managers can access this page.'}
    store = Store.query.filter_by(manager_id=current_user.id).first()
    if not store:
        return None, {'type': 'error', 'message': 'You are not assigned to any store yet.'}
    return store, None


@api_handles.route('/store_manager_taf_form', methods=['GET', 'POST'])
@login_required
def store_manager_taf_form_data():
    store, error = _taf_form_guard()
    if error:
        return error

    today_date = date.today()
    selected_date = _parse_iso_date(request.form.get('date') or request.args.get('date')) or today_date
    if selected_date > today_date:
        selected_date = today_date

    product_rows = (
        ProductMaster.query
        .with_entities(ProductMaster.description, ProductMaster.tp)
        .order_by(ProductMaster.description.asc())
        .all()
    )
    product_names = []
    product_price_map = {}
    for row in product_rows:
        product_name = str(getattr(row, 'description', '') or '').strip()
        if not product_name:
            continue
        product_names.append(product_name)
        tp_value = getattr(row, 'tp', None)
        if tp_value is not None:
            product_price_map[product_name] = float(tp_value)

    all_stores = Store.query.order_by(Store.name.asc()).all()
    force_taf_guide = str(request.form.get('guide') or request.args.get('guide') or '').strip() == '1'
    show_taf_guide = force_taf_guide or TafTransfer.query.filter_by(store_id=store.id).first() is None

    supply_categories = (
        db.session.query(SupplyItem.category)
        .filter(SupplyItem.category.isnot(None), SupplyItem.category != '')
        .distinct()
        .order_by(SupplyItem.category.asc())
        .all()
    )
    supply_items = SupplyItem.query.order_by(SupplyItem.category.asc(), SupplyItem.item_name.asc()).all()
    supply_requests = (
        SupplyRequest.query
        .options(db.selectinload(SupplyRequest.items))
        .filter(SupplyRequest.store_id == store.id)
        .order_by(SupplyRequest.created_at.desc(), SupplyRequest.id.desc())
        .all()
    )

    supply_requests_payload = []
    for supply_request in supply_requests:
        requester = getattr(supply_request, 'requester', None)
        approver = getattr(supply_request, 'approver', None)
        rejecter = getattr(supply_request, 'rejecter', None)
        supply_requests_payload.append({
            'id': int(supply_request.id),
            'request_no': supply_request.request_no,
            'created_at_label': supply_request.created_at.strftime('%b %d, %Y %I:%M %p') if supply_request.created_at else '',
            'status': supply_request.status or '',
            'requester_name': requester.username if requester else '-',
            'remarks': supply_request.remarks or '',
            'approver_name': approver.username if approver else '',
            'rejecter_name': rejecter.username if rejecter else '',
            'items': [
                {
                    'item_name': line.item_name,
                    'category': line.category or '-',
                    'quantity': int(line.quantity or 0),
                }
                for line in supply_request.items
            ],
        })

    return {
        'type': 'success',
        'store': {'id': int(store.id), 'name': store.name},
        'today': today_date.strftime('%Y-%m-%d'),
        'selected_date': selected_date.strftime('%Y-%m-%d'),
        'taf_date_finalized': bool(_is_operational_day_finalized(store.id, selected_date)),
        'product_names': product_names,
        'product_price_map': product_price_map,
        'stores': [store_option.name for store_option in all_stores],
        'show_taf_guide': show_taf_guide,
        'supply_categories': [row[0] for row in supply_categories],
        'supply_items': [
            {
                'id': int(item.id),
                'item_name': item.item_name,
                'category': item.category or '',
                'available_stock': int(item.available_stock or 0),
            }
            for item in supply_items
        ],
        'supply_requests': supply_requests_payload,
    }


@api_handles.route('/store_manager_taf_submit', methods=['POST'])
@login_required
def store_manager_taf_submit():
    store, error = _taf_form_guard()
    if error:
        return error

    today_date = date.today()
    transaction_type = str(request.form.get('transaction_type', '') or '').strip()
    allowed_transaction_types = {'Product Transfer', 'Wastage Transfer', 'EGI Plant Transfer', 'Supplies Transfer'}
    if transaction_type not in allowed_transaction_types:
        return {'type': 'error', 'message': 'Only Product Transfer, Wastage Transfer, EGI Plant Transfer, and Supplies Transfer submission are enabled for now.'}
    is_egi_plant_transfer = transaction_type == 'EGI Plant Transfer'

    taf_date = _parse_iso_date(request.form.get('taf_date')) or today_date
    if taf_date > today_date:
        return {'type': 'error', 'message': 'Transaction date cannot be in the future.'}

    if transaction_type == 'Wastage Transfer' and _is_operational_day_finalized(store.id, taf_date):
        return {
            'type': 'error',
            'message': (
                f'End of Day is already done for {taf_date.strftime("%B %d, %Y")}. '
                'Wastage can no longer be entered or edited for this date. Contact an Admin to unfinalize the day.'
            ),
        }

    transfer_from = str(request.form.get('transfer_from', '') or '').strip() or str(store.name or '').strip()
    transfer_to = str(request.form.get('transfer_to', '') or '').strip()
    prepared_by_name = str(request.form.get('prepared_by_name', '') or '').strip()
    received_by_name = str(request.form.get('received_by_name', '') or '').strip()

    if not transfer_to:
        return {'type': 'error', 'message': f'Transfer To is required for {transaction_type}.'}
    if not prepared_by_name:
        return {'type': 'error', 'message': 'Prepared By (Name) is required.'}

    item_names = request.form.getlist('item_name[]')
    unit_costs = request.form.getlist('unit_cost[]')
    quantities = request.form.getlist('qty[]')
    remarks_list = request.form.getlist('remarks[]')
    row_count = max(len(item_names), len(unit_costs), len(quantities), len(remarks_list))

    product_master_name_map = {
        _normalize_product_name(description): str(description or '').strip()
        for (description,) in (
            db.session.query(ProductMaster.description)
            .filter(ProductMaster.description.isnot(None))
            .all()
        )
        if _normalize_product_name(description)
    }

    parsed_items = []
    for idx in range(row_count):
        raw_item_name = item_names[idx] if idx < len(item_names) else ''
        raw_unit_cost = unit_costs[idx] if idx < len(unit_costs) else ''
        raw_quantity = quantities[idx] if idx < len(quantities) else ''
        raw_remarks = remarks_list[idx] if idx < len(remarks_list) else ''

        item_name = str(raw_item_name or '').strip()
        remarks = str(raw_remarks or '').strip()
        unit_cost = _parse_float(raw_unit_cost, default=0.0)
        quantity = _parse_int(raw_quantity, default=0)

        row_is_empty = (
            not item_name
            and not str(raw_unit_cost or '').strip()
            and not str(raw_quantity or '').strip()
            and not remarks
        )
        if row_is_empty:
            continue
        if not item_name:
            return {'type': 'error', 'message': f'Item Name is required on row {idx + 1}.'}
        canonical_item_name = product_master_name_map.get(_normalize_product_name(item_name))
        if not canonical_item_name:
            return {'type': 'error', 'message': f'Please select a valid Product Master item on row {idx + 1}.'}
        item_name = canonical_item_name
        if quantity <= 0:
            return {'type': 'error', 'message': f'Qty must be greater than 0 on row {idx + 1}.'}
        if unit_cost < 0:
            return {'type': 'error', 'message': f'Unit Cost cannot be negative on row {idx + 1}.'}

        line_total = float(unit_cost * quantity)
        parsed_items.append({
            'item_name': item_name,
            'unit_cost': float(unit_cost),
            'quantity': int(quantity),
            'line_total': line_total,
            'remarks': remarks or None,
        })

    if not parsed_items:
        return {'type': 'error', 'message': f'Please add at least one {transaction_type} item before submitting.'}

    control_no = str(request.form.get('control_no', '') or '').strip()
    if not control_no:
        return {'type': 'error', 'message': 'Control Number is required.'}

    existing_transfer = TafTransfer.query.filter_by(control_no=control_no).first()
    if existing_transfer:
        return {'type': 'error', 'message': f'Control Number "{control_no}" already exists. Please use a unique control number.'}

    grand_total = float(sum(item['line_total'] for item in parsed_items))

    try:
        transfer_record = TafTransfer(
            store_id=store.id,
            transaction_date=taf_date,
            control_no=control_no,
            transaction_type=transaction_type,
            transfer_from=transfer_from,
            transfer_to=transfer_to,
            prepared_by_name=prepared_by_name,
            received_by_name=(received_by_name or 'EGI Plant') if is_egi_plant_transfer else (received_by_name or None),
            status='Received' if is_egi_plant_transfer else 'Pending',
            grand_total=grand_total,
            submitted_by=current_user.id,
        )
        db.session.add(transfer_record)
        db.session.flush()

        for item in parsed_items:
            db.session.add(
                TafTransferItem(
                    transfer_id=transfer_record.id,
                    item_name=item['item_name'],
                    unit_cost=item['unit_cost'],
                    quantity=item['quantity'],
                    received_quantity=item['quantity'] if is_egi_plant_transfer else None,
                    short_over_qty=0,
                    line_total=item['line_total'],
                    remarks=item['remarks'],
                )
            )

        if transaction_type == 'Wastage Transfer':
            db.session.flush()
            _update_inventory_wastage_on_receive(transfer_record, [])
        elif is_egi_plant_transfer:
            db.session.flush()
            _update_inventory_trans_quantities(transfer_record, parsed_items)

        try:
            log_audit_event(
                action={
                    'Product Transfer': 'taf.product_transfer.submit',
                    'Wastage Transfer': 'taf.wastage_transfer.submit',
                    'EGI Plant Transfer': 'taf.egi_plant_transfer.submit',
                }.get(transaction_type, 'taf.transfer.submit'),
                entity_type='TafTransfer',
                entity_id=transfer_record.id,
                reason=f'Store manager submitted {transaction_type} TAF.',
                details={
                    'store_id': store.id,
                    'transaction_date': taf_date.strftime('%Y-%m-%d'),
                    'control_no': control_no,
                    'transaction_type': transaction_type,
                    'status': transfer_record.status,
                    'item_count': len(parsed_items),
                    'grand_total': round(grand_total, 2),
                },
            )
        except Exception:
            current_app.logger.exception('TAF audit log failed for %s %s', transaction_type, control_no)

        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return {'type': 'error', 'message': f'Control Number "{control_no}" was already submitted. Please refresh the form and try again with the next control number.'}
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception('TAF submit database error for %s %s', transaction_type, control_no)
        return {'type': 'error', 'message': 'Unable to submit this TAF due to a database issue. Please refresh the form and try again.'}
    except Exception:
        db.session.rollback()
        current_app.logger.exception('TAF submit unexpected error for %s %s', transaction_type, control_no)
        return {'type': 'error', 'message': 'Unable to submit this TAF due to an unexpected error. Please refresh the form and try again.'}

    return {
        'type': 'success',
        'message': f'{transaction_type} submitted successfully. Control No: {control_no}',
        'taf_date': taf_date.strftime('%Y-%m-%d'),
        'control_no': control_no,
    }



# Store Manager - Charge Slip =-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=


CS_ROLES = ('Store Manager', 'Inventory Staff')
CS_OVERRIDE_ROLES = ('Inventory Staff', 'Admin', 'Superadmin')

def _charge_slip_scope():
    role = str(getattr(current_user, 'role', '') or '').strip()
    if role not in CS_ROLES:
        return role, None, 'Access denied. Only Store Managers or Inventory Staff can access Charge Slip.'
    store = _resolve_store_for_store_scope_user()
    if not store:
        return role, None, 'You are not assigned to any store yet.'
    return role, store, None


def _charge_slip_error(message):
    return {'type': 'error', 'message': message}


@api_handles.route('/store_manager_charge_slip_form', methods=['GET'])
@login_required
def store_manager_charge_slip_form():
    role, store, error = _charge_slip_scope()
    if error:
        return _charge_slip_error(error)

    today_date = date.today()
    selected_date = min(_parse_iso_date(request.args.get('date')) or today_date, today_date + timedelta(days=1))

    product_rows = (
        ProductMaster.query
        .with_entities(ProductMaster.description, ProductMaster.sp_p, ProductMaster.sp_np, ProductMaster.tp)
        .order_by(ProductMaster.description.asc())
        .all()
    )
    product_names = []
    product_prices = {}
    for row in product_rows:
        name = str(getattr(row, 'description', '') or '').strip()
        if not name:
            continue
        price = Store.price_for_product(row, store.store_group) or getattr(row, 'tp', 0.0)
        product_names.append(name)
        product_prices[name] = float(price or 0.0)

    edit_id = _parse_int(request.args.get('edit_id'), default=0)
    view_id = _parse_int(request.args.get('view_id'), default=0)
    slip = None
    mode = 'new'
    warning = None

    if edit_id or view_id:
        slip = TafTransfer.query.filter_by(
            id=edit_id or view_id, store_id=store.id, transaction_type='Charge Slip'
        ).first()
        if not slip:
            warning = 'Charge Slip record not found.'
        elif not edit_id:
            mode = 'view'
        elif role not in CS_OVERRIDE_ROLES and _is_operational_day_finalized(store.id, slip.transaction_date):
            mode = 'view'
            warning = 'This Charge Slip is locked for Store Managers because End of Day has been finalized.'
        elif role not in CS_OVERRIDE_ROLES and (slip.status or '').strip() != 'Pending':
            mode = 'view'
            warning = 'This Charge Slip is no longer pending and cannot be edited by Store Managers.'
        else:
            mode = 'edit'

    slip_data = None
    if slip:
        items = TafTransferItem.query.filter_by(transfer_id=slip.id).order_by(TafTransferItem.id.asc()).all()
        slip_data = {
            'id': slip.id,
            'date': slip.transaction_date.strftime('%Y-%m-%d') if slip.transaction_date else '',
            'control_no': slip.control_no or '',
            'customer_name': slip.customer_name or '',
            'charge_type': slip.charge_type or 'Charge',
            'discount_percent': float(slip.discount_percent or 0),
            'prepared_by_name': slip.prepared_by_name or '',
            'approved_by_name': slip.approved_by_name or '',
            'received_by_name': slip.received_by_name or '',
            'remarks': next((item.remarks for item in items if item.remarks), ''),
            'items': [{
                'item_name': item.item_name,
                'quantity': item.quantity,
                'unit_cost': float(item.unit_cost or 0),
            } for item in items],
        }

    return {
        'type': 'success',
        'store_name': store.name,
        'selected_date': selected_date.strftime('%Y-%m-%d'),
        'prepared_by_default': current_user.full_name or current_user.username or '',
        'product_names': product_names,
        'product_prices': product_prices,
        'mode': mode,
        'warning': warning,
        'slip': slip_data,
    }


@api_handles.route('/store_manager_charge_slip_submit', methods=['POST'])
@login_required
def store_manager_charge_slip_submit():
    role, store, error = _charge_slip_scope()
    if error:
        return _charge_slip_error(error)

    can_override = role in CS_OVERRIDE_ROLES
    today_date = date.today()
    taf_date = _parse_iso_date(request.form.get('taf_date')) or today_date
    if taf_date > today_date:
        return _charge_slip_error('Transaction date cannot be in the future.')

    edit_id = _parse_int(request.form.get('edit_id'), default=0)
    existing = None
    if edit_id:
        existing = TafTransfer.query.filter_by(id=edit_id, store_id=store.id, transaction_type='Charge Slip').first()
        if not existing:
            return _charge_slip_error('Charge Slip record not found for editing.')
        if not can_override and _is_operational_day_finalized(store.id, existing.transaction_date):
            return _charge_slip_error(
                f'End of Day for {existing.transaction_date.strftime("%b %d, %Y")} has been finalized. '
                f'Charge Slips on this date are locked for Store Managers. Contact Inventory Staff or Admin to edit.'
            )
        if not can_override and (existing.status or '').strip() != 'Pending':
            return _charge_slip_error('Only Pending Charge Slips can be edited.')

    if not can_override and _is_operational_day_finalized(store.id, taf_date):
        return _charge_slip_error(f'End of Day for {taf_date.strftime("%b %d, %Y")} has been finalized.')

    customer_name = str(request.form.get('customer_name', '') or '').strip()
    charge_type = str(request.form.get('charge_type', 'Charge') or '').strip()
    prepared_by_name = (str(request.form.get('prepared_by_name', '') or '').strip()
                        or str(current_user.full_name or current_user.username or '').strip())
    approved_by_name = str(request.form.get('approved_by_name', '') or '').strip()
    received_by_name = str(request.form.get('received_by_name', '') or '').strip()
    control_no = str(request.form.get('control_no', '') or '').strip()
    discount_percent = _parse_float(request.form.get('discount_percent', 0.0), default=0.0)

    if not customer_name:
        return _charge_slip_error('Name is required for Charge Slip.')
    if charge_type not in ('Charge', 'Spoilage'):
        return _charge_slip_error('Invalid Charge Slip type.')
    if not 0 <= discount_percent <= 100:
        return _charge_slip_error('Discount must be between 0 and 100.')
    if not approved_by_name:
        return _charge_slip_error('Approved By is required.')
    if not received_by_name:
        return _charge_slip_error('Received By is required.')

    item_names = request.form.getlist('item_name[]')
    unit_costs = request.form.getlist('unit_cost[]')
    quantities = request.form.getlist('qty[]')
    remarks_list = request.form.getlist('remarks[]')
    row_count = max(len(item_names), len(unit_costs), len(quantities), len(remarks_list))

    parsed_items = []
    for idx in range(row_count):
        raw_unit_cost = unit_costs[idx] if idx < len(unit_costs) else ''
        raw_quantity = quantities[idx] if idx < len(quantities) else ''
        item_name = str(item_names[idx] if idx < len(item_names) else '').strip()
        remarks = str(remarks_list[idx] if idx < len(remarks_list) else '').strip()
        unit_cost = _parse_float(raw_unit_cost, default=0.0)
        quantity = _parse_int(raw_quantity, default=0)

        if not item_name and not str(raw_unit_cost).strip() and not str(raw_quantity).strip():
            continue
        if not item_name:
            return _charge_slip_error(f'Particular / Item Name is required on row {idx + 1}.')
        if quantity <= 0:
            return _charge_slip_error(f'Unit / Qty must be greater than 0 on row {idx + 1}.')
        if unit_cost < 0:
            return _charge_slip_error(f'Price cannot be negative on row {idx + 1}.')

        parsed_items.append({
            'item_name': item_name,
            'unit_cost': float(unit_cost),
            'quantity': int(quantity),
            'line_total': float(unit_cost * quantity),
            'remarks': remarks or None,
        })

    if not parsed_items:
        return _charge_slip_error('Please add at least one item before submitting the Charge Slip.')
    if not control_no:
        return _charge_slip_error('Control Number is required.')

    conflict_query = TafTransfer.query.filter(TafTransfer.control_no == control_no)
    if existing:
        conflict_query = conflict_query.filter(TafTransfer.id != existing.id)
    if conflict_query.first():
        return _charge_slip_error(f'Control Number "{control_no}" already exists. Please enter a unique control number.')

    grand_total = float(sum(item['line_total'] for item in parsed_items))
    net_total = grand_total - grand_total * (discount_percent / 100.0)

    try:
        sync_targets = set()
        if existing:
            sync_targets.add((existing.transaction_date, existing.charge_type == 'Spoilage'))
            TafTransferItem.query.filter_by(transfer_id=existing.id).delete()
            record = existing
        else:
            record = TafTransfer(
                store_id=store.id,
                transaction_type='Charge Slip',
                transfer_from=store.name,
                transfer_to='Charge Slip',
                status='Pending',
                submitted_by=current_user.id,
            )

        record.transaction_date = taf_date
        record.control_no = control_no
        record.customer_name = customer_name
        record.charge_type = charge_type
        record.prepared_by_name = prepared_by_name
        record.approved_by_name = approved_by_name
        record.received_by_name = received_by_name
        record.discount_percent = discount_percent
        record.grand_total = grand_total
        record.net_total = net_total
        db.session.add(record)
        db.session.flush()

        for item in parsed_items:
            db.session.add(TafTransferItem(transfer_id=record.id, **item))
        db.session.flush()

        sync_targets.add((taf_date, charge_type == 'Spoilage'))
        for sync_date, is_spoilage in sync_targets:
            if is_spoilage:
                _sync_taf_wastage_inventory_for_store_date(store, sync_date)
            else:
                _sync_taf_csi_inventory_for_store_date(store, sync_date)

        try:
            log_audit_event(
                action='taf.charge_slip.update' if existing else 'taf.charge_slip.submit',
                entity_type='TafTransfer',
                entity_id=record.id,
                reason='Store manager saved Charge Slip.',
                details={
                    'store_id': store.id,
                    'transaction_date': taf_date.strftime('%Y-%m-%d'),
                    'control_no': control_no,
                    'customer_name': customer_name,
                    'charge_type': charge_type,
                    'grand_total': round(grand_total, 2),
                    'discount_percent': discount_percent,
                    'net_total': round(net_total, 2),
                },
            )
        except Exception:
            current_app.logger.exception('Audit log failed for Charge Slip')

        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        current_app.logger.exception('Error saving Charge Slip: %s', str(exc))
        return _charge_slip_error('Error saving Charge Slip. Please try again.')

    action_word = 'updated' if existing else 'submitted'
    return {'type': 'success', 'message': f'Charge Slip {action_word} successfully! Control No: {control_no}'}



# CS History =-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-

CS_PER_PAGE = 50

@api_handles.route('/store_manager_charge_slip_history_data', methods=['POST'])
@login_required
def store_manager_charge_slip_history_data():
    role, store, error = _charge_slip_scope()
    if error:
        return _charge_slip_error(error)

    can_manage = role in CS_OVERRIDE_ROLES
    show_all = can_manage and request.form.get('all_stores') == '1'
    export = can_manage and request.form.get('export') == '1'
    search = str(request.form.get('search', '') or '').strip()
    try:
        page = max(int(request.form.get('page') or request.args.get('page') or 1), 1)
    except (ValueError, TypeError):
        page = 1

    query = TafTransfer.query.filter(TafTransfer.transaction_type == 'Charge Slip')
    if not show_all:
        query = query.filter(TafTransfer.store_id == store.id)
    if search:
        like = f'%{search}%'
        query = query.filter(or_(
            TafTransfer.control_no.ilike(like),
            TafTransfer.customer_name.ilike(like),
            func.coalesce(TafTransfer.charge_type, 'Charge').ilike(like),
            func.coalesce(TafTransfer.status, 'Pending').ilike(like),
            cast(TafTransfer.transaction_date, String).like(like),
            TafTransfer.store.has(Store.name.ilike(like)),
            TafTransfer.validator.has(or_(User.full_name.ilike(like), User.username.ilike(like))),
            TafTransfer.items.any(or_(TafTransferItem.item_name.ilike(like), TafTransferItem.remarks.ilike(like))),
        ))

    item_count = (
        select(func.count(TafTransferItem.id))
        .where(TafTransferItem.transfer_id == TafTransfer.id)
        .correlate(TafTransfer)
        .scalar_subquery()
    )
    store_name = select(Store.name).where(Store.id == TafTransfer.store_id).correlate(TafTransfer).scalar_subquery()
    sort_columns = {
        'date': TafTransfer.transaction_date,
        'store': store_name,
        'control_no': TafTransfer.control_no,
        'name': TafTransfer.customer_name,
        'type': TafTransfer.charge_type,
        'items': item_count,
        'subtotal': TafTransfer.grand_total,
        'discount': TafTransfer.discount_percent,
        'net': TafTransfer.net_total,
        'status': TafTransfer.status,
    }
    order_by = request.form.get('order_by') if request.form.get('order_by') in sort_columns else 'date'
    ascending = request.form.get('sort') == 'asc'
    column = sort_columns[order_by]
    ordering = [column.asc() if ascending else column.desc()]
    if order_by == 'date':
        ordering.append(TafTransfer.created_at.asc() if ascending else TafTransfer.created_at.desc())
    else:
        ordering.append(TafTransfer.transaction_date.desc())
    ordering.append(TafTransfer.id.desc())

    total = query.count()
    total_pages = max(ceil(total / CS_PER_PAGE), 1)
    page = min(page, total_pages)
    query = query.options(
        selectinload(TafTransfer.items),
        selectinload(TafTransfer.store),
        selectinload(TafTransfer.validator),
    ).order_by(*ordering)
    if not export:
        query = query.offset((page - 1) * CS_PER_PAGE).limit(CS_PER_PAGE)

    finalized = {}
    records = []
    for slip in query.all():
        day = (slip.store_id, slip.transaction_date)
        if day not in finalized:
            finalized[day] = _is_operational_day_finalized(*day)

        validator = slip.validator
        if validator:
            validator_name = validator.full_name or validator.username or f'User #{slip.validated_by}'
        else:
            validator_name = f'User #{slip.validated_by}' if slip.validated_by else ''

        status = slip.status or 'Pending'
        slip_date = slip.transaction_date
        records.append({
            'id': slip.id,
            'store_id': slip.store_id,
            'store_name': slip.store.name if slip.store else store.name,
            'own_store': slip.store_id == store.id,
            'date': slip_date.strftime('%Y-%m-%d') if slip_date else '',
            'date_label': slip_date.strftime('%b %d, %Y') if slip_date else '',
            'month': slip_date.strftime('%B') if slip_date else '',
            'control_no': slip.control_no or '',
            'customer_name': slip.customer_name or '',
            'charge_type': slip.charge_type or 'Charge',
            'grand_total': float(slip.grand_total or 0),
            'discount_percent': float(slip.discount_percent or 0),
            'net_total': float(slip.net_total or 0),
            'status': status,
            'validated_by_name': validator_name,
            'validated_at_str': slip.validated_at.strftime('%b %d, %Y %I:%M %p') if slip.validated_at else '',
            'can_edit': can_manage or (status == 'Pending' and not finalized[day]),
            'items': [{
                'id': item.id,
                'item_name': item.item_name,
                'quantity': item.quantity or 0,
                'unit_cost': float(item.unit_cost or 0),
                'remarks': item.remarks or '',
            } for item in sorted(slip.items, key=lambda entry: entry.id)],
        })

    response = {
        'type': 'success',
        'search': search,
        'records': records,
        'current_page': page,
        'total_pages': total_pages,
        'total_results': total,
    }

    if request.form.get('with_lookups') == '1':
        response.update({
            'store_id': store.id,
            'store_name': store.name,
            'can_manage': can_manage,
            'product_names': [],
            'product_prices': {},
            'stores': [],
        })
        if can_manage:
            response['product_names'], response['product_prices'] = _charge_slip_products(store)
            response['stores'] = [{'id': row.id, 'name': row.name} for row in Store.query.order_by(Store.name.asc()).all()]

    return response


# Delivery v2 ====================
def _delivery_error(message):
    return {'type': 'error', 'message': message}


def _delivery_locked_message(report_date, action):
    return (
        f'End of Day is already done for {report_date.strftime("%B %d, %Y")}. '
        f'Delivery (RSO) can no longer be {action}. Contact an Admin to unfinalize the day.'
    )


def _delivery_log_audit(**kwargs):
    try:
        log_audit_event(**kwargs)
    except Exception:
        pass


def _delivery_parse_request():
    report_date_str = (request.form.get('report_date') or '').strip()
    report_date = datetime.strptime(report_date_str, '%Y-%m-%d').date() if report_date_str else date.today()
    upload_source = (request.form.get('upload_source') or 'delivery').strip().lower()
    if upload_source not in ('delivery', 'bulk'):
        upload_source = 'delivery'
    return report_date, upload_source


@api_handles.route('/store_manager_delivery/review', methods=['POST'])
@login_required
def store_manager_delivery_review():
    if current_user.role != 'Store Manager':
        return _delivery_error('Access denied.')

    try:
        store = Store.query.filter_by(manager_id=current_user.id).first()
        if not store:
            return _delivery_error('You are not assigned to any store.')

        report_date_str = (request.form.get('report_date') or '').strip()
        report_date = datetime.strptime(report_date_str, '%Y-%m-%d').date() if report_date_str else date.today()
        if report_date > date.today() + timedelta(days=1):
            return _delivery_error('Report date cannot be more than 1 day in the future.')

        if _is_operational_day_finalized(store.id, report_date):
            return _delivery_error(_delivery_locked_message(report_date, 'edited'))

        upload_files = [
            ('delivery', 'RSO', request.files.get('rso_file')),
            ('bulk', 'Bulk Order RSO', request.files.get('bulk_order_rso_file')),
        ]
        upload_files = [
            (source, label, upload_file)
            for source, label, upload_file in upload_files
            if upload_file and (upload_file.filename or '').strip()
        ]
        if not upload_files:
            return _delivery_error('Please select an RSO or Bulk Order RSO Excel file to upload.')

        active_source = upload_files[0][0]
        existing_draft_items = _sanitize_rso_items(_get_rso_draft(store.id, report_date, active_source))
        existing_rso_no, existing_product_items = _split_rso_meta_and_items(existing_draft_items)
        combined_items = []
        combined_product_items = list(existing_product_items)
        rso_numbers = [part.strip() for part in existing_rso_no.split('/') if part.strip()]
        uploaded_filenames = []
        for upload_source, upload_label, upload_file in upload_files:
            filename = (upload_file.filename or '').lower()
            if not filename.endswith(('.xls', '.xlsx')):
                return _delivery_error(f'Please upload an Excel file (.xls or .xlsx) for {upload_label}.')

            parsed_items = _extract_rso_items_from_excel(upload_file)
            parsed_rso_no, parsed_product_items = _split_rso_meta_and_items(parsed_items)
            for parsed_item in parsed_product_items:
                if isinstance(parsed_item, dict):
                    parsed_item['rso_no'] = parsed_rso_no or None
                    parsed_item['upload_source'] = upload_source
            if parsed_rso_no and parsed_rso_no not in rso_numbers:
                rso_numbers.append(parsed_rso_no)
            combined_product_items.extend(parsed_product_items)
            uploaded_filenames.append(upload_file.filename)

        if rso_numbers:
            combined_items.append({
                'product_name': f'RSO No: {" / ".join(rso_numbers)}',
                'quantity': 1,
            })
        combined_items.extend(combined_product_items)
        _set_rso_draft(store.id, report_date, combined_items, active_source)
        _set_rso_draft_meta(store.id, report_date, {
            'source': active_source,
            'filename': uploaded_filenames[-1] if uploaded_filenames else '',
        }, active_source)

        _delivery_log_audit(
            action='report.rso.review',
            entity_type='Store',
            entity_id=store.id,
            reason='Store manager extracted RSO delivery rows from Excel for review.',
            details={
                'store_id': store.id,
                'report_date': report_date.strftime('%Y-%m-%d'),
                'filenames': uploaded_filenames,
                'rows_extracted': len(combined_product_items),
                'rso_no': ' / '.join(rso_numbers),
            },
        )
        db.session.commit()

        return {
            'type': 'success',
            'message': f'Reviewed {len(combined_product_items)} RSO delivery item(s) for {report_date.strftime("%B %d, %Y")}.',
            'report_date': report_date.strftime('%Y-%m-%d'),
            'upload_source': active_source,
        }

    except ValueError as exc:
        db.session.rollback()
        return _delivery_error(str(exc))
    except Exception as exc:
        db.session.rollback()
        return _delivery_error(f'Error uploading RSO file: {str(exc)}')


@api_handles.route('/store_manager_delivery/clear', methods=['POST'])
@login_required
def store_manager_delivery_clear():
    if current_user.role != 'Store Manager':
        return _delivery_error('Access denied.')

    try:
        store = Store.query.filter_by(manager_id=current_user.id).first()
        if not store:
            return _delivery_error('You are not assigned to any store.')

        report_date, upload_source = _delivery_parse_request()

        if _is_operational_day_finalized(store.id, report_date):
            return _delivery_error(_delivery_locked_message(report_date, 'edited'))

        cleared_items = _pop_rso_draft(store.id, report_date, upload_source)
        _pop_rso_draft_meta(store.id, report_date, upload_source)
        db.session.commit()

        if cleared_items:
            return {
                'type': 'success',
                'message': 'Extracted RSO review data cleared.',
                'report_date': report_date.strftime('%Y-%m-%d'),
                'upload_source': upload_source,
            }
        return {
            'type': 'success',
            'message': 'No extracted RSO review data found to clear.',
            'report_date': report_date.strftime('%Y-%m-%d'),
            'upload_source': upload_source,
        }
    except Exception as exc:
        db.session.rollback()
        return _delivery_error(f'Error clearing extracted RSO data: {str(exc)}')


@api_handles.route('/store_manager_delivery/save', methods=['POST'])
@login_required
def store_manager_delivery_save():
    if current_user.role != 'Store Manager':
        return _delivery_error('Access denied.')

    try:
        store = Store.query.filter_by(manager_id=current_user.id).first()
        if not store:
            return _delivery_error('You are not assigned to any store.')

        report_date, upload_source = _delivery_parse_request()
        if report_date > date.today() + timedelta(days=1):
            return _delivery_error('Report date cannot be more than 1 day in the future.')

        if _is_operational_day_finalized(store.id, report_date):
            return _delivery_error(_delivery_locked_message(report_date, 'edited'))

        raw_draft_items = _sanitize_rso_items(_get_rso_draft(store.id, report_date, upload_source))
        rso_no, draft_items = _split_rso_meta_and_items(raw_draft_items)
        received_qty_values = request.form.getlist('received_qty[]')

        if not draft_items:
            saved_items = (
                RsoDelivery.query
                .filter_by(store_id=store.id, report_date=report_date)
                .filter(_rso_source_filter(upload_source))
                .order_by(RsoDelivery.id.asc())
                .all()
            )
            saved_rso_numbers = []
            for saved_item in saved_items:
                saved_rso_no = str(saved_item.rso_no or '').strip()
                if saved_rso_no and saved_rso_no not in saved_rso_numbers:
                    saved_rso_numbers.append(saved_rso_no)
                draft_items.append({
                    'product_name': saved_item.product_name,
                    'quantity': saved_item.quantity,
                    'received_quantity': saved_item.received_quantity,
                    'rso_no': saved_rso_no or None,
                    'upload_source': upload_source,
                    'is_manual': saved_rso_no.lower() == 'manual entry',
                    'manual_note': saved_item.manual_note,
                })
            if not rso_no and saved_rso_numbers:
                rso_no = ' / '.join(saved_rso_numbers)

        manual_product_ids = request.form.getlist('manual_product_id[]')
        manual_quantities = request.form.getlist('manual_quantity[]')
        manual_notes = request.form.getlist('manual_note[]')
        for index, raw_product_id in enumerate(manual_product_ids):
            raw_quantity = manual_quantities[index] if index < len(manual_quantities) else ''
            manual_note = str(manual_notes[index] if index < len(manual_notes) else '').strip()
            if not str(raw_product_id).strip() and not str(raw_quantity).strip():
                continue
            try:
                product_id = int(raw_product_id)
                quantity = int(raw_quantity)
            except (TypeError, ValueError):
                return _delivery_error('Each added product row requires a product and quantity.')
            product = ProductMaster.query.get(product_id)
            if not product or quantity <= 0:
                return _delivery_error('Each added product row requires a valid product and quantity greater than zero.')
            draft_items.append({
                'product_name': product.description,
                'quantity': quantity,
                'received_quantity': quantity,
                'rso_no': 'Manual Entry',
                'upload_source': upload_source,
                'is_manual': True,
                'manual_note': manual_note or None,
            })

        if not draft_items:
            if rso_no:
                _pop_rso_draft(store.id, report_date, upload_source)
                _pop_rso_draft_meta(store.id, report_date, upload_source)
                db.session.commit()
                return {
                    'type': 'success',
                    'message': f'RSO No {rso_no} reviewed and saved for {report_date.strftime("%B %d, %Y")} with no product rows.',
                    'report_date': report_date.strftime('%Y-%m-%d'),
                    'upload_source': upload_source,
                }
            return _delivery_error('No reviewed RSO data found to save. Please upload and review first.')

        (
            RsoDelivery.query
            .filter_by(store_id=store.id, report_date=report_date)
            .filter(_rso_source_filter(upload_source))
            .delete(synchronize_session=False)
        )

        for index, item in enumerate(draft_items):
            raw_received_qty = (
                received_qty_values[index]
                if index < len(received_qty_values)
                else item.get('received_quantity', '')
            )
            received_quantity = None
            if str(raw_received_qty).strip():
                try:
                    received_quantity = max(0, int(raw_received_qty))
                except (TypeError, ValueError):
                    received_quantity = None

            db.session.add(
                RsoDelivery(
                    store_id=store.id,
                    report_date=report_date,
                    rso_no=(
                        'Manual Entry'
                        if item.get('is_manual')
                        else (str(item.get('rso_no', '') or '').strip() or rso_no or None)
                    ),
                    product_name=str(item.get('product_name', '')).strip(),
                    quantity=int(item.get('quantity', 0) or 0),
                    received_quantity=received_quantity,
                    uploaded_by=current_user.id,
                    delivery_reviewed_date=(None if report_date > date.today() else date.today()),
                    upload_source=upload_source,
                    manual_note=str(item.get('manual_note') or '').strip() or None,
                )
            )

        _pop_rso_draft(store.id, report_date, upload_source)
        _pop_rso_draft_meta(store.id, report_date, upload_source)

        if report_date <= date.today():
            _sync_rso_delivery_to_inventory(store, report_date)

        _delivery_log_audit(
            action='report.rso.save',
            entity_type='Store',
            entity_id=store.id,
            reason='Store manager saved reviewed RSO delivery rows.',
            details={
                'store_id': store.id,
                'report_date': report_date.strftime('%Y-%m-%d'),
                'rows_saved': len(draft_items),
                'received_rows_saved': sum(1 for value in received_qty_values if str(value).strip()),
                'rso_no': rso_no,
            },
        )
        db.session.commit()

        return {
            'type': 'success',
            'message': f'Saved {len(draft_items)} RSO delivery item(s) to database for {report_date.strftime("%B %d, %Y")}.',
            'report_date': report_date.strftime('%Y-%m-%d'),
            'upload_source': upload_source,
        }
    except Exception as exc:
        db.session.rollback()
        return _delivery_error(f'Error saving RSO data: {str(exc)}')


@api_handles.route('/store_manager_delivery/delete_all', methods=['POST'])
@login_required
def store_manager_delivery_delete_all():
    if current_user.role != 'Store Manager':
        return _delivery_error('Access denied.')

    try:
        store = Store.query.filter_by(manager_id=current_user.id).first()
        if not store:
            return _delivery_error('You are not assigned to any store.')

        report_date_str = (request.form.get('report_date') or '').strip()
        report_date = datetime.strptime(report_date_str, '%Y-%m-%d').date() if report_date_str else date.today()

        if _is_operational_day_finalized(store.id, report_date):
            return _delivery_error(_delivery_locked_message(report_date, 'deleted'))

        rso_records = RsoDelivery.query.filter_by(
            store_id=store.id,
            report_date=report_date
        ).all()

        if not rso_records:
            return {
                'type': 'success',
                'message': 'No RSO data found to delete for this date.',
                'report_date': report_date.strftime('%Y-%m-%d'),
            }

        deleted_count = len(rso_records)

        inventory = DailyEndingInventory.query.filter_by(
            store_id=store.id,
            inventory_date=report_date
        ).first()

        inventory_cleared_count = 0
        if inventory:
            items = DailyEndingInventoryItem.query.filter_by(inventory_id=inventory.id).all()
            for item in items:
                if item.product_master_id:
                    product = ProductMaster.query.get(item.product_master_id)
                    if product:
                        for rso_record in rso_records:
                            if _match_rso_to_inventory(rso_record, product):
                                item.delivery_qty = 0
                                item.delivery_reviewed_date = None
                                _recalculate_inventory_item(item)
                                inventory_cleared_count += 1
                                break

        forecast_cleared_count = 0

        RsoDelivery.query.filter_by(
            store_id=store.id,
            report_date=report_date
        ).delete(synchronize_session=False)

        _sync_rso_delivery_to_inventory(store, report_date)

        _delivery_log_audit(
            action='report.rso.delete',
            entity_type='Store',
            entity_id=store.id,
            reason='Store manager deleted all RSO delivery records and cleared reflected inventory data.',
            details={
                'store_id': store.id,
                'report_date': report_date.strftime('%Y-%m-%d'),
                'rso_records_deleted': deleted_count,
                'inventory_items_cleared': inventory_cleared_count,
                'forecast_items_cleared': forecast_cleared_count,
            },
        )

        db.session.commit()
        return {
            'type': 'success',
            'message': f'Deleted {deleted_count} RSO record(s). Cleared delivery data from inventory ({inventory_cleared_count} items).',
            'report_date': report_date.strftime('%Y-%m-%d'),
        }
    except Exception as exc:
        db.session.rollback()
        return _delivery_error(f'Error deleting RSO data: {str(exc)}')


# ================================
# Store Manager Section End
# ================================


# ================================
# Cluster Manager Section Start
# ================================
@api_handles.route('/cluster_dashboard_v2', methods=['GET', 'POST'])
@login_required
def cluster_dashboard_v2():
    from datetime import timedelta
    from . import db
    from .models import Cluster, Store, DailyReport, StoreTarget, DailyEndingInventory, StoreProductBuffer
    from .views import (
        _get_dashboard_effective_today, _apply_store_scope_filter, _parse_iso_date,
        _coalesce_numeric_fields_for_reports, _apply_pos_qty_from_pos_categories,
        _apply_taf_wastage_amounts, _aggregate_targets_by_day, _build_cluster_manager_summary,
        _build_ytd_overview, _build_top_products_from_reports,
        _build_store_product_mix_from_reports, _build_pos_sold_products_by_store,
        _build_wastage_performance, _build_discount_performance, _classify_store_status,
        _get_team_name, _format_header_date,
    )

    def _param(name):
        return request.form.get(name) or request.args.get(name)

    role = (current_user.role or '').strip()
    if role not in ('Cluster Manager', 'Admin', 'Superadmin', 'General Manager'):
        return {'type': 'error', 'message': 'Access denied. Only Cluster Managers and Admins can access this page.'}

    if role == 'Cluster Manager':
        cluster = Cluster.query.filter_by(manager_id=current_user.id).first()
        if not cluster:
            return {'type': 'error', 'message': 'You are not assigned to any cluster yet.'}
    else:
        try:
            cluster_id = int(_param('cluster_id') or 0)
        except (ValueError, TypeError):
            cluster_id = 0
        if not cluster_id:
            return {'type': 'error', 'message': 'Please choose a cluster to view dashboard.'}
        cluster = Cluster.query.get(cluster_id)
        if not cluster:
            return {'type': 'error', 'message': 'Cluster not found.'}

    today = _get_dashboard_effective_today()

    stores = Store.query.filter_by(cluster_id=cluster.id).all()
    if not stores:
        stores = Store.query.all()
    stores = _apply_store_scope_filter(stores, request)
    store_ids = [s.id for s in stores]

    parsed_start = _parse_iso_date(_param('start_date'))
    parsed_end = _parse_iso_date(_param('end_date'))
    if parsed_start or parsed_end:
        start_date = parsed_start or parsed_end
        end_date = parsed_end or parsed_start
        if start_date > end_date:
            start_date, end_date = end_date, start_date
    else:
        start_date = today.replace(day=1)
        end_date = today

    reports = DailyReport.query.filter(
        DailyReport.store_id.in_(store_ids),
        DailyReport.report_date >= start_date,
        DailyReport.report_date <= end_date,
        DailyReport.status == 'Approved'
    ).all()
    _coalesce_numeric_fields_for_reports(reports)
    _apply_pos_qty_from_pos_categories(reports)
    _apply_taf_wastage_amounts(reports)

    targets = StoreTarget.query.filter(
        StoreTarget.store_id.in_(store_ids),
        StoreTarget.target_date >= start_date,
        StoreTarget.target_date <= end_date
    ).all()

    daily_targets = _aggregate_targets_by_day(targets)
    sbase_store_ids = {int(s.id) for s in stores if bool(getattr(s, 'is_one_year_already', False))}
    daily_sales_map = {}
    daily_sbase_sales_map = {}
    reports_by_store = {}
    targets_by_store = {}

    for report in reports:
        date_key = report.report_date.strftime('%Y-%m-%d')
        net_sales = float(report.pos_net_sales or 0) + float(report.ci_regular_net_sales or 0)
        daily_sales_map[date_key] = daily_sales_map.get(date_key, 0.0) + net_sales
        if int(report.store_id) in sbase_store_ids:
            daily_sbase_sales_map[date_key] = daily_sbase_sales_map.get(date_key, 0.0) + net_sales
        reports_by_store.setdefault(report.store_id, []).append(report)

    for target in targets:
        targets_by_store.setdefault(target.store_id, []).append(target)

    labels, sales_data, sbase_sales_data, target_data, last_year_data = [], [], [], [], []
    acc_daily_sales, acc_daily_targets, mtd_metrics_by_day = {}, {}, {}
    running_sales = running_target = running_ly = running_gbi = 0.0
    expected_dates = []
    tracker_end_date = min(end_date, today - timedelta(days=1))

    cursor = start_date
    while cursor <= end_date:
        date_key = cursor.strftime('%Y-%m-%d')
        day_target_row = daily_targets.get(date_key, {})
        day_sales = float(daily_sales_map.get(date_key, 0.0))
        day_target = float(day_target_row.get('target_net', 0.0) or 0.0)
        day_ly = float(day_target_row.get('last_year_net', 0.0) or 0.0)
        day_gbi = float(day_target_row.get('gbi_target', 0.0) or 0.0)

        running_sales += day_sales
        running_target += day_target
        running_ly += day_ly
        running_gbi += day_gbi

        labels.append(cursor.strftime('%b %d'))
        sales_data.append(day_sales)
        sbase_sales_data.append(float(daily_sbase_sales_map.get(date_key, 0.0)))
        target_data.append(day_target)
        last_year_data.append(day_ly)

        acc_daily_sales[date_key] = {'net_sales': running_sales}
        acc_daily_targets[date_key] = {
            'target_net': running_target,
            'last_year_net': running_ly,
            'gbi_target': running_gbi,
        }
        mtd_metrics_by_day[date_key] = {
            'mtd_vs_tgt': ((running_sales / running_target) - 1.0) * 100 if running_target > 0 else None,
            'mtd_vs_ly': ((running_sales / running_ly) - 1.0) * 100 if running_ly > 0 else None,
        }

        if cursor <= tracker_end_date:
            expected_dates.append(cursor)
        cursor += timedelta(days=1)

    summary = _build_cluster_manager_summary(reports, targets)
    summary.setdefault('overview', {}).update(_build_ytd_overview(end_date, store_ids=store_ids))
    day_reports = [r for r in reports if r.report_date == end_date]
    day_targets = [t for t in targets if t.target_date == end_date]
    day_summary = _build_cluster_manager_summary(day_reports, day_targets)
    top_products = _build_top_products_from_reports(reports)

    store_performance_data = []
    range_days = max((end_date - start_date).days + 1, 1)
    for store in stores:
        store_reports = reports_by_store.get(store.id, [])
        store_targets = targets_by_store.get(store.id, [])

        act = sum(float(r.pos_net_sales or 0) + float(r.ci_regular_net_sales or 0) for r in store_reports)
        ly = sum(float(t.last_year_net or 0) for t in store_targets)
        target_mtd = sum(float(t.target_net or 0) for t in store_targets)
        ar_tgt_percent = ((act / target_mtd) - 1.0) * 100 if target_mtd > 0 else 0.0
        growth_percent = (act / ly) - 1.0 if ly > 0 else None

        store_performance_data.append({
            'store_name': store.name,
            'act': act,
            'target_mtd': target_mtd,
            'ads': act / range_days,
            'ly': ly,
            'ar_tgt_percent': ar_tgt_percent,
            'growth_percent': growth_percent,
            'status': _classify_store_status(ar_tgt_percent, growth_percent),
        })

    sorted_by_ads = sorted(store_performance_data, key=lambda i: i['ads'], reverse=True)[:3]
    max_ads = sorted_by_ads[0]['ads'] if sorted_by_ads else 0.0
    top_stores_ads = [{
        'rank': rank,
        'store_name': item['store_name'],
        'ads': item['ads'],
        'ads_percent': (item['ads'] / max_ads) * 100 if max_ads > 0 else 0.0,
    } for rank, item in enumerate(sorted_by_ads, start=1)]

    sorted_by_ar = sorted(store_performance_data, key=lambda i: i['ar_tgt_percent'], reverse=True)[:3]
    top_attainment_ar = [{
        'rank': rank,
        'store_name': item['store_name'],
        'ar_tgt_percent': item['ar_tgt_percent'],
        'target_mtd': item['target_mtd'],
        'act': item['act'],
        'delta_percent': item['ar_tgt_percent'],
        'progress_percent': min(max(item['ar_tgt_percent'] + 100.0, 0.0), 100.0),
    } for rank, item in enumerate(sorted_by_ar, start=1)]

    icu_candidates = sorted(
        [i for i in store_performance_data if i['status'] == 'ICU Critical'],
        key=lambda i: i['ar_tgt_percent']
    )[:3]
    icu_stores = []
    for item in icu_candidates:
        attainment = max(0.0, item['ar_tgt_percent'] + 100.0)
        icu_stores.append({
            'store_name': item['store_name'],
            'status': item['status'],
            'note': 'Significantly below target',
            'act': item['act'],
            'target_mtd': item['target_mtd'],
            'attainment_percent': attainment,
            'progress_percent': min(attainment, 100.0),
            'tone_card': 'bg-red-50 border-l-4 border-red-500',
            'tone_badge': 'text-red-700 bg-red-100',
            'tone_value': 'text-red-600',
            'tone_bar_bg': 'bg-red-200',
            'tone_bar_fill': 'bg-red-500',
        })

    def _format_range(range_start, range_end):
        first = f"{range_start.strftime('%b')} {range_start.day}"
        last = f"{range_end.strftime('%b')} {range_end.day}"
        if range_start == range_end:
            return f"{first}, {range_start.year}"
        if range_start.year == range_end.year and range_start.month == range_end.month:
            return f"{first}-{range_end.day}, {range_start.year}"
        if range_start.year == range_end.year:
            return f"{first} - {last}, {range_start.year}"
        return f"{first}, {range_start.year} - {last}, {range_end.year}"

    def _summarize_dates(dates):
        ranges = []
        range_start = previous = dates[0]
        for current in dates[1:]:
            if current != previous + timedelta(days=1):
                ranges.append(_format_range(range_start, previous))
                range_start = current
            previous = current
        ranges.append(_format_range(range_start, previous))
        return ranges

    def _dates_by_store(model, date_column, *extra_filters):
        result = {}
        if not store_ids:
            return result
        rows = db.session.query(model.store_id, date_column).filter(
            model.store_id.in_(store_ids),
            date_column >= start_date,
            date_column <= end_date,
            *extra_filters
        ).distinct().all()
        for store_id, row_date in rows:
            if store_id and row_date:
                result.setdefault(int(store_id), set()).add(row_date)
        return result

    def _missing_rows(date_map):
        rows = []
        for store in sorted(stores, key=lambda s: (s.name or '').lower()):
            available = date_map.get(int(store.id), set())
            missing = [d for d in expected_dates if d not in available]
            if missing:
                rows.append({
                    'store_name': store.name,
                    'missing_count': len(missing),
                    'date_ranges': _summarize_dates(missing),
                })
        return rows

    report_missing = _missing_rows(_dates_by_store(DailyReport, DailyReport.report_date))
    invensync_missing = _missing_rows(_dates_by_store(
        DailyEndingInventory, DailyEndingInventory.inventory_date,
        DailyEndingInventory.is_finalized.is_(True)
    ))
    oracle_count = (
        db.session.query(StoreProductBuffer.store_id)
        .filter(StoreProductBuffer.store_id.in_(store_ids))
        .distinct()
        .count()
        if store_ids else 0
    )

    from .views import _build_icount_tool_tracker
    icount_tool_tracker = _build_icount_tool_tracker(stores, start_date, end_date, today=today)

    return {
        'type': 'success',
        'cluster': {'id': cluster.id, 'name': cluster.name},
        'team_name': _get_team_name(cluster),
        'summary': summary,
        'day_summary': day_summary,
        'labels': labels,
        'sales_data': sales_data,
        'sbase_sales_data': sbase_sales_data,
        'target_data': target_data,
        'last_year_data': last_year_data,
        'acc_daily_sales': acc_daily_sales,
        'acc_daily_targets': acc_daily_targets,
        'mtd_metrics_by_day': mtd_metrics_by_day,
        'current_month': f'{start_date.month:02d}',
        'current_year': str(start_date.year),
        'current_date': today.isoformat(),
        'selected_start_date': start_date.strftime('%Y-%m-%d'),
        'selected_end_date': end_date.strftime('%Y-%m-%d'),
        'selected_start_date_display': _format_header_date(start_date),
        'selected_end_date_display': _format_header_date(end_date),
        'store_performance_data': store_performance_data,
        'top_stores_ads': top_stores_ads,
        'top_attainment_ar': top_attainment_ar,
        'top_products': top_products,
        'top_products_total_units': sum(i['units'] for i in top_products),
        'store_product_mix': _build_store_product_mix_from_reports(reports, stores),
        'pos_sold_products_by_store': _build_pos_sold_products_by_store(reports, stores),
        'icu_stores': icu_stores,
        'wastage_performance': _build_wastage_performance(
            reports, start_date, end_date,
            store_lookup={int(s.id): s.name for s in stores},
        ),
        'discount_performance': _build_discount_performance(reports, start_date, end_date),
        'icount_tool_tracker': icount_tool_tracker,
        'entity_label': 'Store',
        'entity_label_plural': 'Stores',
    }

@api_handles.route('/get_cluster_invensync_data', methods=['GET', 'POST'])
@login_required
def get_cluster_invensync_data():
    from datetime import date as _date
    from .models import Store
    from .views import (
        _resolve_cluster_for_invensync,
        _serialize_cluster_invensync_status,
        _status_value,
        _apply_store_scope_filter,
        _get_latest_meaningful_invensync_by_store,
        _get_invensync_data_state,
        _build_cluster_invensync_update_status,
        _get_user_presence_states,
    )

    try:
        cluster_id = request.args.get('cluster_id', type=int) or request.form.get('cluster_id', type=int)
        cluster, error = _resolve_cluster_for_invensync(current_user, cluster_id)
        if error:
            return {'type': 'error', 'message': error['message']}

        selected_date = _date.today()
        month_start = selected_date.replace(day=1)

        stores = Store.query.filter_by(cluster_id=cluster.id).order_by(Store.name.asc()).all()
        stores = _apply_store_scope_filter(stores, request)
        store_ids = [s.id for s in stores]
        inventory_by_store = _get_latest_meaningful_invensync_by_store(store_ids)
        manager_presence = _get_user_presence_states(store.manager_id for store in stores)

        store_summaries = []
        for store in stores:
            inventory = inventory_by_store.get(store.id)
            data_state = _get_invensync_data_state(inventory)
            update_status = _build_cluster_invensync_update_status(store.id, month_start, selected_date)

            inventory_payload = None
            if inventory:
                inventory_date = inventory.inventory_date
                inventory_payload = {
                    'inventory_date': inventory_date.strftime('%b %d, %Y') if inventory_date else None,
                    'inventory_date_iso': inventory_date.strftime('%Y-%m-%d') if inventory_date else None,
                }

            store_summaries.append({
                'store': {'id': store.id, 'name': store.name},
                'inventory': inventory_payload,
                'has_data': data_state != 'empty',
                'data_state': data_state,
                'presence_state': manager_presence.get(store.manager_id, 'offline'),
                'update_status': {
                    'inventory': _serialize_cluster_invensync_status(_status_value(update_status, 'inventory')),
                    'pos_sold': _serialize_cluster_invensync_status(_status_value(update_status, 'pos_sold')),
                    'delivery': _serialize_cluster_invensync_status(_status_value(update_status, 'delivery')),
                },
            })

        return {
            'type': 'success',
            'cluster': {'id': cluster.id, 'name': cluster.name},
            'store_summaries': store_summaries,
        }
    except Exception as e:
        return {'type': 'error', 'message': str(e)}




CD_ALLOWED_ROLES = ('Cluster Manager', 'Admin', 'Superadmin', 'General Manager', 'Area Manager', 'Operations Manager')
CD_SIDEBAR_ROLES = ('Admin', 'Superadmin', 'General Manager', 'Area Manager', 'Operations Manager')
CD_BACK_BUTTON_ROLES = ('Superadmin', 'General Manager', 'Area Manager', 'Operations Manager')

CD_REPORT_FIELDS = (
    'pos_gross_sales', 'ci_regular_gross_sales', 'pos_net_sales', 'ci_regular_net_sales', 'pos_tc', 'ci_tc',
    'gds_sales', 'gds_tc', 'grab_sales', 'grab_tc', 'foodpanda_sales', 'foodpanda_tc',
    'boothselling_sales', 'boothselling_tc', 'bulk_order_sales', 'bulk_order_tc',
    'reseller_sales', 'reseller_tc', 'tieup_sales', 'tieup_tc',
    'gow_sales', 'gow_tc', 'ambulant_sales', 'ambulant_tc',
    'spoilage_gc', 'spoilage_rolls', 'spoilage_premium', 'spoilage_others',
    'senior_pwd_discount', 'promo_ldts_discount', 'bulk_orders_discount',
    'pos_qty_gc', 'pos_qty_rolls', 'pos_qty_premium', 'pos_qty_cheesy_ensay', 'pos_qty_slices', 'pos_qty_mamon',
    'ending_inv_gc', 'ending_inv_rolls', 'ending_inv_premium',
)

CD_CALC_FIELDS = (
    'total_gross_sales', 'vs_tgt', 'net_sales', 'ar', 'vs_ly', 'tc_total', 'ac',
    'wastage_amount', 'wastage_percent', 'total_discount', 'discount_percent',
)


def _cd_number(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _cd_calc_value(calc, key):
    if calc is None:
        return 0.0
    if isinstance(calc, dict):
        return _cd_number(calc.get(key))
    return _cd_number(getattr(calc, key, 0))


def _cd_serialize_report(report):
    report_date = getattr(report, 'report_date', None)
    payload = {
        'id': int(report.id),
        'status': report.status or '',
        'report_date': report_date.strftime('%Y-%m-%d') if report_date else '',
    }
    for name in CD_REPORT_FIELDS:
        payload[name] = _cd_number(getattr(report, name, 0))
    calc = getattr(report, 'calc', None)
    payload['calc'] = {key: _cd_calc_value(calc, key) for key in CD_CALC_FIELDS}
    return payload


@api_handles.route('/cluster_manager_cluster_data', methods=['GET', 'POST'])
@login_required
def cluster_manager_cluster_data_v2():
    from flask import url_for
    from .models import Cluster
    from .views import (
        _get_area_manager_cluster_ids,
        _apply_store_scope_filter,
        _coalesce_numeric_fields_for_reports,
        _apply_pos_qty_from_pos_categories,
        _apply_ending_inventory_from_invensync,
        _apply_taf_wastage_amounts,
        _consolidate_cluster_reports_by_date,
        _aggregate_targets_by_day,
        _build_acc_targets_by_day,
        _build_acc_sales_by_day,
        _build_mtd_metrics_by_day,
        _attach_report_calc_fields,
        _build_cluster_manager_summary,
        _group_reports_by_date,
        _get_team_name,
        _is_grand_total_product_name,
    )

    role = (current_user.role or '').strip()
    if role not in CD_ALLOWED_ROLES:
        return {
            'type': 'error',
            'message': 'Access denied. Only Cluster Managers, Area Managers, Admins, and General Managers can access this page.',
            'redirect': url_for('views.home')
        }

    cluster_id = request.args.get('cluster_id', type=int) or request.form.get('cluster_id', type=int)
    if role == 'Cluster Manager':
        cluster = Cluster.query.filter_by(manager_id=current_user.id).first()
        if not cluster:
            return {'type': 'error', 'message': 'You are not assigned to any cluster yet.', 'redirect': url_for('views.home')}
    else:
        if not cluster_id:
            return {'type': 'error', 'message': 'Please choose a cluster to view data.', 'redirect': url_for('admin.clusters')}
        if role == 'Area Manager' and cluster_id not in _get_area_manager_cluster_ids(current_user):
            return {'type': 'error', 'message': 'Access denied. You are not assigned to this cluster.', 'redirect': url_for('views.home')}
        cluster = Cluster.query.get(cluster_id)
        if not cluster:
            return {'type': 'error', 'message': 'Cluster not found.', 'redirect': url_for('admin.clusters')}

    stores = Store.query.filter_by(cluster_id=cluster.id).all()
    stores = _apply_store_scope_filter(stores, request)
    cluster_store_ids = [int(s.id) for s in stores]
    store_ids = list(cluster_store_ids)

    today = date.today()
    try:
        month_int = int(request.form.get('month') or request.args.get('month') or today.month)
        year_int = int(request.form.get('year') or request.args.get('year') or today.year)
        _, num_days = monthrange(year_int, month_int)
        start_date = date(year_int, month_int, 1)
        end_date = date(year_int, month_int, num_days)
    except (ValueError, TypeError):
        return {'type': 'error', 'message': 'Invalid month or year.'}

    store_filter = (request.form.get('store_id') or request.args.get('store_id') or '').strip()
    selected_store_id = None
    if store_filter:
        try:
            selected_store_id = int(store_filter)
        except (TypeError, ValueError):
            return {'type': 'error', 'message': 'Invalid store selection.'}
        if selected_store_id not in cluster_store_ids:
            return {'type': 'error', 'message': 'Selected store does not belong to this cluster.'}
        store_ids = [selected_store_id]

    reports = DailyReport.query.filter(
        DailyReport.store_id.in_(store_ids),
        DailyReport.report_date >= start_date,
        DailyReport.report_date <= end_date
    ).all()
    _coalesce_numeric_fields_for_reports(reports)
    _apply_pos_qty_from_pos_categories(reports)
    _apply_ending_inventory_from_invensync(reports)
    _apply_taf_wastage_amounts(reports)
    consolidated_reports = reports if selected_store_id else _consolidate_cluster_reports_by_date(reports)

    targets = StoreTarget.query.filter(
        StoreTarget.store_id.in_(store_ids),
        StoreTarget.target_date >= start_date,
        StoreTarget.target_date <= end_date
    ).all()

    daily_targets = _aggregate_targets_by_day(targets)
    acc_daily_targets = _build_acc_targets_by_day(year_int, month_int, daily_targets)
    acc_daily_sales = _build_acc_sales_by_day(year_int, month_int, consolidated_reports)
    mtd_metrics_by_day = _build_mtd_metrics_by_day(year_int, month_int, acc_daily_sales, acc_daily_targets)
    _attach_report_calc_fields(
        consolidated_reports,
        daily_targets,
        prioritize_pending=True,
        acc_targets_by_day=acc_daily_targets,
        acc_sales_by_day=acc_daily_sales
    )
    summary = _build_cluster_manager_summary(consolidated_reports, targets)

    reports_by_date = {
        date_key: [_cd_serialize_report(report) for report in day_reports]
        for date_key, day_reports in _group_reports_by_date(consolidated_reports).items()
    }

    store_name_by_id = {int(store.id): (store.name or '') for store in stores}
    pos_scope_reports = (
        DailyReport.query
        .join(PosSold, PosSold.daily_report_id == DailyReport.id)
        .filter(DailyReport.store_id.in_(store_ids))
        .group_by(DailyReport.id)
        .order_by(DailyReport.report_date.desc(), DailyReport.id.desc())
        .all()
    )
    pos_scope_report_ids = [int(report.id) for report in pos_scope_reports]
    pos_items_by_report = {}
    if pos_scope_report_ids:
        pos_items = (
            PosSold.query
            .filter(PosSold.daily_report_id.in_(pos_scope_report_ids))
            .order_by(PosSold.daily_report_id.asc(), PosSold.id.asc())
            .all()
        )
        for item in pos_items:
            if _is_grand_total_product_name(item.product_name):
                continue
            pos_items_by_report.setdefault(int(item.daily_report_id), []).append({
                'product_name': item.product_name,
                'quantity': int(item.quantity or 0),
                'net_sales': float(item.net_sales or 0.0),
            })

    pos_modal_payload = [
        {
            'report_id': int(report.id),
            'store_id': int(report.store_id),
            'store_name': store_name_by_id.get(int(report.store_id), 'Store ' + str(report.store_id)),
            'date': report.report_date.strftime('%Y-%m-%d') if report.report_date else '',
            'label': report.report_date.strftime('%B %d, %Y') if report.report_date else '',
            'items': pos_items_by_report.get(int(report.id), []),
        }
        for report in pos_scope_reports
    ]

    scope_name = store_name_by_id.get(selected_store_id, '') if selected_store_id else _get_team_name(cluster)

    return {
        'type': 'success',
        'cluster': {'id': int(cluster.id), 'name': cluster.name},
        'team_name': _get_team_name(cluster),
        'scope_name': scope_name,
        'stores': [{'id': int(store.id), 'name': store.name} for store in stores],
        'filters': {'month': month_int, 'year': year_int, 'store_id': selected_store_id or ''},
        'days_in_month': num_days,
        'today': {'year': today.year, 'month': today.month, 'day': today.day},
        'show_back_to_clusters': role in CD_BACK_BUTTON_ROLES,
        'summary': summary,
        'reports_by_date': reports_by_date,
        'daily_targets': daily_targets,
        'acc_daily_targets': acc_daily_targets,
        'acc_daily_sales': acc_daily_sales,
        'mtd_metrics_by_day': mtd_metrics_by_day,
        'pos_modal_payload': pos_modal_payload,
    }



_RD_MONTH_ABBR = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

_RD_MONEY_FIELDS = [
    'pos_gross_sales', 'ci_regular_gross_sales',
    'gds_sales', 'grab_sales', 'foodpanda_sales', 'maxim_sales',
    'boothselling_sales', 'bulk_order_sales', 'reseller_sales', 'tieup_sales',
    'gow_sales', 'ambulant_sales', 'other_sbi_sales',
    'senior_pwd_discount', 'promo_ldts_discount', 'bulk_orders_discount',
]

_RD_INT_FIELDS = [
    'gds_tc', 'grab_tc', 'foodpanda_tc', 'maxim_tc',
    'boothselling_tc', 'bulk_order_tc', 'reseller_tc', 'tieup_tc',
    'gow_tc', 'ambulant_tc', 'other_sbi_tc',
    'pos_qty_gc', 'pos_qty_rolls', 'pos_qty_premium',
    'pos_qty_cheesy_ensay', 'pos_qty_slices', 'pos_qty_mamon',
    'ending_inv_gc', 'ending_inv_rolls', 'ending_inv_premium',
]

_RD_CALC_FIELDS = [
    'total_gross_sales', 'vs_tgt', 'net_sales', 'ar', 'vs_ly', 'tc_total', 'ac',
    'wastage_amount', 'wastage_percent', 'total_discount', 'discount_percent',
]

_RD_NUMERIC_UPDATE_FIELDS = [
    'pos_gross_sales', 'pos_net_sales', 'ci_regular_gross_sales', 'ci_regular_net_sales',
    'boothselling_sales', 'bulk_order_sales', 'reseller_sales',
    'tieup_sales', 'gow_sales', 'ambulant_sales', 'extended_hours_sales',
    'gds_sales', 'grab_sales', 'foodpanda_sales', 'paymaya_sales',
    'gcash_sales', 'ci_sales_discount', 'total_net_spoilage',
    'spoilage_percentage', 'mtd_percentage', 'spoilage_gc',
    'spoilage_rolls', 'spoilage_premium', 'spoilage_others',
    'senior_pwd_discount', 'promo_ldts_discount', 'bulk_orders_discount',
    'total_discount', 'discount_percentage',
]

_RD_INT_UPDATE_FIELDS = [
    'pos_tc', 'ci_tc', 'boothselling_tc', 'bulk_order_tc',
    'reseller_tc', 'tieup_tc', 'gow_tc', 'ambulant_tc', 'extended_hours_tc',
    'gds_tc', 'grab_tc', 'foodpanda_tc', 'paymaya_tc', 'gcash_tc',
    'ldts_gc', 'ldts_rolls', 'ldts_premium',
]

_RD_COMPUTED_UPDATE_FIELDS = ['ending_inv_gc', 'ending_inv_rolls', 'ending_inv_premium']



def _rd_error(message):
    return {'type': 'error', 'message': message}


def _rd_read(source, key):
    if source is None:
        return 0
    if isinstance(source, dict):
        value = source.get(key, 0)
    else:
        value = getattr(source, key, 0)
    return 0 if value is None else value


def _rd_num(source, key):
    try:
        return float(_rd_read(source, key) or 0)
    except (TypeError, ValueError):
        return 0.0


def _rd_int(source, key):
    try:
        return int(float(_rd_read(source, key) or 0))
    except (TypeError, ValueError):
        return 0


def _rd_serialize_report(report):
    row = {
        'id': int(report.id),
        'store_id': int(report.store_id),
        'status': report.status,
    }
    for field in _RD_MONEY_FIELDS:
        row[field] = _rd_num(report, field)
    for field in _RD_INT_FIELDS:
        row[field] = _rd_int(report, field)
    calc = getattr(report, 'calc', None)
    row['calc'] = {field: _rd_num(calc, field) for field in _RD_CALC_FIELDS}
    row['calc']['tc_total'] = _rd_int(calc, 'tc_total')
    return row


def _rd_nullable_percent(value):
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _rd_day_metrics(date_str, daily_targets, acc_daily_targets, acc_daily_sales, mtd_metrics_by_day):
    target = daily_targets.get(date_str, {}) or {}
    acc_target = acc_daily_targets.get(date_str, {}) or {}
    acc_sales = acc_daily_sales.get(date_str, {}) or {}
    mtd = mtd_metrics_by_day.get(date_str, {}) or {}
    return {
        'target_net': float(target.get('target_net', 0.0) or 0.0),
        'last_year_net': float(target.get('last_year_net', 0.0) or 0.0),
        'gbi_target': float(target.get('gbi_target', 0.0) or 0.0),
        'acc_net_sales': float(acc_sales.get('net_sales', 0.0) or 0.0),
        'acc_target_net': float(acc_target.get('target_net', 0.0) or 0.0),
        'acc_ly_net': float(acc_target.get('last_year_net', 0.0) or 0.0),
        'acc_gbi': float(acc_target.get('gbi_target', 0.0) or 0.0),
        'mtd_vs_tgt': _rd_nullable_percent(mtd.get('mtd_vs_tgt')),
        'mtd_vs_ly': _rd_nullable_percent(mtd.get('mtd_vs_ly')),
    }


def _rd_build_pos_payload(store_ids, store_name_by_id):
    pos_scope_reports = (
        DailyReport.query
        .join(PosSold, PosSold.daily_report_id == DailyReport.id)
        .filter(DailyReport.store_id.in_(store_ids))
        .group_by(DailyReport.id)
        .order_by(DailyReport.report_date.desc(), DailyReport.id.desc())
        .all()
    )
    report_ids = [int(report.id) for report in pos_scope_reports]
    items_by_report = {}
    if report_ids:
        pos_items = (
            PosSold.query
            .filter(PosSold.daily_report_id.in_(report_ids))
            .order_by(PosSold.daily_report_id.asc(), PosSold.id.asc())
            .all()
        )
        for item in pos_items:
            if _is_grand_total_product_name(item.product_name):
                continue
            items_by_report.setdefault(int(item.daily_report_id), []).append({
                'product_name': item.product_name,
                'quantity': int(item.quantity or 0),
                'net_sales': float(item.net_sales or 0.0),
            })

    payload = []
    for report in pos_scope_reports:
        payload.append({
            'report_id': int(report.id),
            'store_id': int(report.store_id),
            'store_name': store_name_by_id.get(int(report.store_id), f'Store {report.store_id}'),
            'date': report.report_date.strftime('%Y-%m-%d') if report.report_date else '',
            'label': report.report_date.strftime('%B %d, %Y') if report.report_date else '',
            'items': items_by_report.get(int(report.id), []),
        })
    return payload





@api_handles.route('/cluster_manager_raw_data', methods=['GET', 'POST'])
@login_required
def cluster_manager_raw_data_api():
    if current_user.role != 'Cluster Manager':
        return _rd_error('Access denied. Only Cluster Managers can access this page.')

    cluster = Cluster.query.filter_by(manager_id=current_user.id).first()
    if not cluster:
        return _rd_error('You are not assigned to any cluster yet.')

    today = date.today()
    try:
        month_int = int(request.values.get('month') or today.month)
        year_int = int(request.values.get('year') or today.year)
        if month_int < 1 or month_int > 12:
            raise ValueError('month')
        num_days = monthrange(year_int, month_int)[1]
    except (ValueError, TypeError):
        return _rd_error('Invalid month or year')

    stores = Store.query.filter_by(cluster_id=cluster.id).all()
    stores = _apply_store_scope_filter(stores, request)
    store_ids = [store.id for store in stores]

    store_filter = (request.values.get('store_id') or '').strip()
    selected_store_name = ''
    if store_filter:
        try:
            requested_id = int(store_filter)
        except (ValueError, TypeError):
            requested_id = None
        if requested_id in store_ids:
            store_ids = [requested_id]
            selected_store_name = next((store.name or '' for store in stores if store.id == requested_id), '')
        else:
            store_filter = ''

    start_date = date(year_int, month_int, 1)
    end_date = date(year_int, month_int, num_days)

    reports = DailyReport.query.filter(
        DailyReport.store_id.in_(store_ids),
        DailyReport.report_date >= start_date,
        DailyReport.report_date <= end_date,
    ).all()
    _coalesce_numeric_fields_for_reports(reports)
    _apply_pos_qty_from_pos_categories(reports)
    _apply_ending_inventory_from_invensync(reports)
    _apply_taf_wastage_amounts(reports)

    targets = StoreTarget.query.filter(
        StoreTarget.store_id.in_(store_ids),
        StoreTarget.target_date >= start_date,
        StoreTarget.target_date <= end_date,
    ).all()

    daily_targets = _aggregate_targets_by_day(targets)
    acc_daily_targets = _build_acc_targets_by_day(year_int, month_int, daily_targets)
    acc_daily_sales = _build_acc_sales_by_day(year_int, month_int, reports)
    mtd_metrics_by_day = _build_mtd_metrics_by_day(year_int, month_int, acc_daily_sales, acc_daily_targets)
    _attach_report_calc_fields(
        reports,
        daily_targets,
        acc_targets_by_day=acc_daily_targets,
        acc_sales_by_day=acc_daily_sales,
    )
    summary = _build_cluster_manager_summary(reports, targets)
    reports_by_date = _group_reports_by_date(reports)

    cutoff_day = today.day if (year_int == today.year and month_int == today.month) else 0

    days = []
    for day in range(1, num_days + 1):
        date_str = f'{year_int}-{month_int:02d}-{day:02d}'
        day_reports = reports_by_date.get(date_str, [])
        has_settled = any(report.status in ('Approved', 'Rejected') for report in day_reports)
        all_pending = all(report.status == 'Pending' for report in day_reports)
        days.append({
            'date': date_str,
            'day': day,
            'label': f'{_RD_MONTH_ABBR[month_int]} {day:02d}, {year_int}',
            'is_missing': day <= cutoff_day,
            'show_empty_row': (not has_settled) and (not day_reports or all_pending),
            'metrics': _rd_day_metrics(date_str, daily_targets, acc_daily_targets, acc_daily_sales, mtd_metrics_by_day),
            'reports': [_rd_serialize_report(report) for report in day_reports],
        })

    store_name_by_id = {int(store.id): (store.name or '') for store in stores}

    return {
        'type': 'success',
        'cluster_id': int(cluster.id),
        'team_name': _get_team_name(cluster),
        'stores': [{'id': int(store.id), 'name': store.name or ''} for store in stores],
        'filters': {
            'month': f'{month_int:02d}',
            'year': str(year_int),
            'store_id': store_filter,
        },
        'selected_store_name': selected_store_name,
        'cutoff_day': cutoff_day,
        'today': {'year': today.year, 'month': today.month, 'day': today.day},
        'summary': summary,
        'days': days,
        'pos_modal': _rd_build_pos_payload(store_ids, store_name_by_id),
    }


def _rd_resolve_cluster_id(raw_cluster_id, allowed_cluster_ids):
    if raw_cluster_id not in (None, ''):
        try:
            cluster_id = int(raw_cluster_id)
        except (TypeError, ValueError):
            return None, 'Invalid cluster'
        if cluster_id not in allowed_cluster_ids:
            return None, 'Report is outside your assigned cluster'
        return cluster_id, None
    if len(allowed_cluster_ids) == 1:
        return next(iter(allowed_cluster_ids)), None
    return None, 'Cluster ID is required'


def _rd_get_or_create_report(target_date, raw_store_id, raw_cluster_id, allowed_cluster_ids):
    if raw_store_id not in (None, '', 0, '0'):
        try:
            store_id = int(raw_store_id)
        except (TypeError, ValueError):
            return None, 'Invalid store'
        target_store = Store.query.get(store_id)
        if not target_store or target_store.cluster_id not in allowed_cluster_ids:
            return None, 'Store is outside your assigned cluster'
    else:
        cluster_id, error = _rd_resolve_cluster_id(raw_cluster_id, allowed_cluster_ids)
        if error:
            return None, error
        target_store = Store.query.filter_by(cluster_id=cluster_id).order_by(Store.id.asc()).first()

    if not target_store:
        return None, 'Store not found'

    existing = (
        DailyReport.query
        .filter_by(store_id=target_store.id, report_date=target_date)
        .order_by(DailyReport.id.asc())
        .first()
    )
    if existing:
        return existing, None

    new_report = DailyReport(
        store_id=target_store.id,
        report_date=target_date,
        status='Pending',
        submitted_by=current_user.id,
    )
    db.session.add(new_report)
    db.session.flush()
    return new_report, None


def _rd_audit(**kwargs):
    try:
        log_audit_event(**kwargs)
    except Exception:
        pass


@api_handles.route('/cluster_manager_report_update', methods=['POST'])
@login_required
def cluster_manager_report_update_api():
    role = (current_user.role or '').strip()
    if role not in ('Cluster Manager', 'Area Manager'):
        return _rd_error('Access denied')

    if role == 'Cluster Manager':
        managed_cluster = Cluster.query.filter_by(manager_id=current_user.id).first()
        allowed_cluster_ids = {managed_cluster.id} if managed_cluster else set()
    else:
        allowed_cluster_ids = _get_area_manager_cluster_ids(current_user) or set()

    try:
        data = request.get_json(silent=True) or request.form.to_dict()
        report_id = data.get('report_id')
        field_name = data.get('field_name')
        new_value = data.get('value')
        raw_cluster_id = data.get('cluster_id')
        raw_report_date = (data.get('report_date') or '').strip()
        raw_store_id = data.get('store_id')
        raw_store_scope = (data.get('store_scope') or request.cookies.get('store_scope') or request.args.get('store_scope') or 'official').strip().lower()
        if raw_store_scope not in ('starlink', 'official'):
            raw_store_scope = 'official'

        def _filter_stores_by_scope(stores_list):
            if not stores_list:
                return stores_list
            if raw_store_scope == 'starlink':
                scoped = [s for s in stores_list if 'starlink' in (s.name or '').lower()]
            else:
                scoped = [s for s in stores_list if 'starlink' not in (s.name or '').lower()]
            return scoped or stores_list

        if not field_name or new_value is None or (not report_id and not raw_report_date):
            return _rd_error('Missing required fields')

        source_reports = []
        report = None

        if not report_id or str(report_id).strip() in ('', '0'):
            try:
                parsed_date = datetime.strptime(raw_report_date, '%Y-%m-%d').date()
            except ValueError:
                return _rd_error('Invalid report date')
            report, error = _rd_get_or_create_report(parsed_date, raw_store_id, raw_cluster_id, allowed_cluster_ids)
            if error:
                return _rd_error(error)
            source_reports = [report]
        else:
            try:
                report_id = int(report_id)
            except (TypeError, ValueError):
                return _rd_error('Report not found')

            if report_id < 0:
                report_date = date.fromordinal(-report_id)
                if not allowed_cluster_ids:
                    return _rd_error('Cluster not found')
                target_cluster_id, error = _rd_resolve_cluster_id(raw_cluster_id, allowed_cluster_ids)
                if error:
                    return _rd_error(error)

                cluster_stores = Store.query.filter_by(cluster_id=target_cluster_id).order_by(Store.id.asc()).all()
                scoped_store_ids = [s.id for s in _filter_stores_by_scope(cluster_stores)]
                source_reports = (
                    DailyReport.query
                    .filter(
                        DailyReport.store_id.in_(scoped_store_ids) if scoped_store_ids else False,
                        DailyReport.report_date == report_date,
                        DailyReport.status.in_(('Pending', 'Approved', 'Rejected')),
                    )
                    .order_by(DailyReport.id.asc())
                    .all()
                )
                if source_reports:
                    report = source_reports[0]
                else:
                    report, error = _rd_get_or_create_report(report_date, raw_store_id, raw_cluster_id, allowed_cluster_ids)
                    if error:
                        return _rd_error(error)
                    source_reports = [report]
            else:
                report = DailyReport.query.get(report_id)

        if not report:
            return _rd_error('Report not found')

        if not source_reports:
            if not report.store or report.store.cluster_id not in allowed_cluster_ids:
                return _rd_error('Report is outside your assigned cluster')
            source_reports = [report]

        if report.status not in ('Pending', 'Approved', 'Rejected'):
            return _rd_error('Only pending, approved, or rejected reports can be edited')

        if field_name in _RD_COMPUTED_UPDATE_FIELDS:
            return _rd_error('Ending inventory is automated from InvenSync')

        if field_name in _RD_NUMERIC_UPDATE_FIELDS:
            try:
                new_value = float(new_value) if new_value else 0.0
            except ValueError:
                return _rd_error(f'{field_name} must be a number')
        elif field_name in _RD_INT_UPDATE_FIELDS:
            try:
                new_value = int(new_value) if new_value else 0
            except ValueError:
                return _rd_error(f'{field_name} must be an integer')

        if not hasattr(report, field_name):
            return _rd_error(f'Field {field_name} not found')

        previous_value = getattr(report, field_name)
        if field_name == 'pos_net_sales':
            aggregate_value = sum(
                float(getattr(item, 'pos_net_sales', 0) or 0) + float(getattr(item, 'ci_regular_net_sales', 0) or 0)
                for item in source_reports
            )
            updated_value = float(previous_value or 0) + (float(new_value) - aggregate_value)
            setattr(report, field_name, updated_value)
        elif field_name == 'pos_tc':
            aggregate_value = sum(
                int(getattr(item, 'pos_tc', 0) or 0) + int(getattr(item, 'ci_tc', 0) or 0)
                for item in source_reports
            )
            updated_value = int(round(int(previous_value or 0) + (int(new_value) - aggregate_value)))
            setattr(report, field_name, updated_value)
        elif field_name == 'spoilage_gc':
            aggregate_value = sum(
                float(getattr(item, 'spoilage_gc', 0) or 0)
                + float(getattr(item, 'spoilage_rolls', 0) or 0)
                + float(getattr(item, 'spoilage_premium', 0) or 0)
                + float(getattr(item, 'spoilage_others', 0) or 0)
                for item in source_reports
            )
            updated_value = float(previous_value or 0) + (float(new_value) - aggregate_value)
            setattr(report, field_name, updated_value)
        elif len(source_reports) > 1:
            aggregate_value = sum(float(getattr(item, field_name, 0) or 0) for item in source_reports)
            updated_value = float(previous_value or 0) + (float(new_value) - aggregate_value)
            if field_name in _RD_INT_UPDATE_FIELDS:
                updated_value = int(round(updated_value))
            setattr(report, field_name, updated_value)
        else:
            setattr(report, field_name, new_value)

        _rd_audit(
            action='report.update_field',
            entity_type='DailyReport',
            entity_id=report.id,
            reason='Cluster manager updated a report field.',
            details={
                'field_name': field_name,
                'previous_value': previous_value,
                'new_value': new_value,
                'report_status': report.status,
            },
        )

        db.session.commit()
        return {'type': 'success', 'message': 'Value updated successfully'}

    except Exception as error:
        db.session.rollback()
        return _rd_error(str(error))


@api_handles.route('/cluster_manager_report_approve', methods=['POST'])
@login_required
def cluster_manager_report_approve_api():
    if current_user.role != 'Cluster Manager':
        return _rd_error('Access denied')

    try:
        data = request.get_json(silent=True) or request.form.to_dict()
        report_id = data.get('report_id')
        if not report_id:
            return _rd_error('Missing report_id')

        report = DailyReport.query.get(report_id)
        if not report:
            return _rd_error('Report not found')

        managed_cluster = Cluster.query.filter_by(manager_id=current_user.id).first()
        if not managed_cluster or not report.store or report.store.cluster_id != managed_cluster.id:
            return _rd_error('Report is outside your assigned cluster')
        if report.status != 'Pending':
            return _rd_error('Only pending reports can be approved')

        previous_status = report.status
        report.status = 'Approved'
        _rd_audit(
            action='report.approve',
            entity_type='DailyReport',
            entity_id=report.id,
            reason='Cluster manager approved report.',
            details={
                'previous_status': previous_status,
                'new_status': report.status,
            },
        )
        db.session.commit()
        return {'type': 'success', 'message': 'Report approved successfully'}

    except Exception as error:
        db.session.rollback()
        return _rd_error(str(error))


@api_handles.route('/cluster_manager_report_unapprove', methods=['POST'])
@login_required
def cluster_manager_report_unapprove_api():
    role = (current_user.role or '').strip()
    if role not in ('Cluster Manager', 'Admin', 'Superadmin', 'General Manager', 'Area Manager', 'Operations Manager'):
        return _rd_error('Access denied')

    try:
        data = request.get_json(silent=True) or request.form.to_dict()
        report_id = data.get('report_id')
        if not report_id:
            return _rd_error('Missing report_id')

        try:
            report_id = int(report_id)
        except (TypeError, ValueError):
            return _rd_error('Invalid report_id')

        if report_id <= 0:
            return _rd_error('Select a specific store to revert a report to pending')

        report = DailyReport.query.get(report_id)
        if not report:
            return _rd_error('Report not found')

        if role == 'Cluster Manager':
            managed_cluster = Cluster.query.filter_by(manager_id=current_user.id).first()
            if not managed_cluster or not report.store or report.store.cluster_id != managed_cluster.id:
                return _rd_error('Report is outside your assigned cluster')
        elif role == 'Area Manager':
            allowed_cluster_ids = _get_area_manager_cluster_ids(current_user) or set()
            if not report.store or report.store.cluster_id not in allowed_cluster_ids:
                return _rd_error('Report is outside your assigned area')

        if report.status != 'Approved':
            return _rd_error('Only approved reports can be reverted to pending')

        previous_status = report.status
        report.status = 'Pending'
        _rd_audit(
            action='report.unapprove',
            entity_type='DailyReport',
            entity_id=report.id,
            reason=f'{role} reverted approved report to pending.',
            details={
                'previous_status': previous_status,
                'new_status': report.status,
            },
        )
        db.session.commit()
        return {'type': 'success', 'message': 'Report reverted to pending successfully'}

    except Exception as error:
        db.session.rollback()
        return _rd_error(str(error))


#Cluster Manager CL Base =======
@api_handles.route('/cluster_manager_cluster_sbase', methods=['GET'])
@login_required
def cluster_manager_cluster_sbase_data():
    from calendar import monthrange
    from datetime import date
    from .models import Cluster, Store, DailyReport, StoreTarget
    from .views import (
        _get_area_manager_cluster_ids, _apply_store_scope_filter, _get_team_name,
        _coalesce_numeric_fields_for_reports, _apply_pos_qty_from_pos_categories,
        _aggregate_targets_by_day, _build_acc_targets_by_day, _build_acc_sales_by_day,
        _build_mtd_metrics_by_day, _attach_report_calc_fields,
        _build_cluster_manager_summary, _group_reports_by_date
    )

    role = (current_user.role or '').strip()
    if role not in ('Cluster Manager', 'Admin', 'Superadmin', 'General Manager', 'Area Manager'):
        return {'type': 'error', 'message': 'Access denied.'}

    cluster_id = request.args.get('cluster_id', type=int)
    if role == 'Cluster Manager':
        cluster = Cluster.query.filter_by(manager_id=current_user.id).first()
        if not cluster:
            return {'type': 'error', 'message': 'You are not assigned to any cluster yet.'}
    else:
        if not cluster_id:
            return {'type': 'error', 'message': 'Please choose a cluster to view data.'}
        if role == 'Area Manager' and cluster_id not in _get_area_manager_cluster_ids(current_user):
            return {'type': 'error', 'message': 'Access denied. You are not assigned to this cluster.'}
        cluster = Cluster.query.get(cluster_id)
        if not cluster:
            return {'type': 'error', 'message': 'Cluster not found.'}

    today = date.today()
    try:
        month_int = int(request.args.get('month') or today.month)
        year_int = int(request.args.get('year') or today.year)
        start_date = date(year_int, month_int, 1)
    except (ValueError, TypeError):
        month_int, year_int = today.month, today.year
        start_date = date(year_int, month_int, 1)
    end_date = date(year_int, month_int, monthrange(year_int, month_int)[1])

    stores = Store.query.filter_by(cluster_id=cluster.id, is_one_year_already=True).all()
    stores = _apply_store_scope_filter(stores, request)
    store_ids = [s.id for s in stores]

    store_filter = request.args.get('store_id', '')
    if store_filter:
        try:
            selected_store_id = int(store_filter)
        except (ValueError, TypeError):
            return {'type': 'error', 'message': 'Invalid store selection.'}
        if selected_store_id not in store_ids:
            return {'type': 'error', 'message': 'Selected store does not belong to CL Sbase scope.'}
        store_ids = [selected_store_id]

    base_filters = (
        DailyReport.store_id.in_(store_ids),
        DailyReport.report_date >= start_date,
        DailyReport.report_date <= end_date
    )
    reports = DailyReport.query.filter(*base_filters, DailyReport.status == 'Approved').all()
    _coalesce_numeric_fields_for_reports(reports)
    _apply_pos_qty_from_pos_categories(reports)

    targets = StoreTarget.query.filter(
        StoreTarget.store_id.in_(store_ids),
        StoreTarget.target_date >= start_date,
        StoreTarget.target_date <= end_date
    ).all()

    daily_targets = _aggregate_targets_by_day(targets)
    acc_daily_targets = _build_acc_targets_by_day(year_int, month_int, daily_targets)
    acc_daily_sales = _build_acc_sales_by_day(year_int, month_int, reports)
    mtd_metrics_by_day = _build_mtd_metrics_by_day(year_int, month_int, acc_daily_sales, acc_daily_targets)
    _attach_report_calc_fields(
        reports, daily_targets,
        acc_targets_by_day=acc_daily_targets,
        acc_sales_by_day=acc_daily_sales
    )
    summary = _build_cluster_manager_summary(reports, targets)

    fields = [
        'id', 'status',
        'pos_gross_sales', 'ci_regular_gross_sales', 'pos_net_sales', 'ci_regular_net_sales', 'pos_tc', 'ci_tc',
        'gds_sales', 'gds_tc', 'grab_sales', 'grab_tc', 'foodpanda_sales', 'foodpanda_tc',
        'boothselling_sales', 'boothselling_tc', 'bulk_order_sales', 'bulk_order_tc',
        'reseller_sales', 'reseller_tc', 'tieup_sales', 'tieup_tc', 'ambulant_sales', 'ambulant_tc',
        'spoilage_gc', 'spoilage_rolls', 'spoilage_premium', 'spoilage_others',
        'senior_pwd_discount', 'promo_ldts_discount', 'bulk_orders_discount',
        'pos_qty_gc', 'pos_qty_rolls', 'pos_qty_premium', 'pos_qty_cheesy_ensay', 'pos_qty_slices', 'pos_qty_mamon',
        'ending_inv_gc', 'ending_inv_rolls', 'ending_inv_premium'
    ]

    reports_by_date = {}
    for date_key, day_reports in _group_reports_by_date(reports).items():
        rows = []
        for report in day_reports:
            row = {f: getattr(report, f, None) for f in fields}
            row['calc'] = report.calc if isinstance(report.calc, dict) else vars(report.calc)
            rows.append(row)
        reports_by_date[date_key] = rows

    return {
        'type': 'success',
        'cluster': {'id': cluster.id, 'name': cluster.name},
        'team_name': _get_team_name(cluster),
        'stores': [{'id': s.id, 'name': s.name} for s in stores],
        'store_filter': store_filter,
        'current_month': f'{month_int:02d}',
        'current_year': str(year_int),
        'today': {'day': today.day, 'month': today.month, 'year': today.year},
        'force_cluster_sidebar': role in ('Admin', 'Superadmin', 'General Manager'),
        'reports_by_date': reports_by_date,
        'daily_targets': daily_targets,
        'acc_daily_targets': acc_daily_targets,
        'acc_daily_sales': acc_daily_sales,
        'mtd_metrics_by_day': mtd_metrics_by_day,
        'total_reports': DailyReport.query.filter(*base_filters).count(),
        'approved_reports_count': len(reports),
        'summary': summary
    }


# Oracale v2 =-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=
ORACLE_VIEW_ROLES = ('Cluster Manager', 'Admin', 'Superadmin', 'General Manager', 'Auditor', 'Area Manager')
ORACLE_ADMIN_SHELL_ROLES = ('Admin', 'Superadmin', 'General Manager', 'Auditor', 'Area Manager')
ORACLE_APPROVER_ROLES = ('Cluster Manager', 'Admin', 'Superadmin', 'General Manager', 'Area Manager')


def _oracle_user_names(orders):
    from .models import User

    ids = set()
    for order in orders:
        if order.reviewed_by:
            ids.add(order.reviewed_by)
        if order.approved_by:
            ids.add(order.approved_by)
    if not ids:
        return {}
    users = User.query.filter(User.id.in_(ids)).all()
    return {u.id: (u.full_name or u.username) for u in users}


def _oracle_serialize_order(order, user_names):
    creator = order.creator
    store = order.store
    product = order.product
    unit_cost = float(product.tp or 0) if product else 0
    return {
        'id': order.id,
        'orderDate': order.order_date.isoformat(),
        'deliveryDate': order.delivery_date.isoformat(),
        'storeId': order.store_id,
        'storeName': store.name if store else '',
        'productId': order.product_id,
        'productName': product.description if product else str(order.product_id),
        'suggested': order.suggested_qty,
        'minSug': order.min_suggested_qty,
        'maxSug': order.max_suggested_qty,
        'finalOrder': order.quantity,
        'totalCost': order.quantity * unit_cost,
        'unitCost': unit_cost,
        'manager': (creator.full_name or creator.username) if creator else '',
        'timestamp': order.created_at.isoformat() if order.created_at else '',
        'status': (order.status or 'pending').lower(),
        'reviewer': user_names.get(order.reviewed_by, '') if order.reviewed_by else '',
        'reviewedAt': order.reviewed_at.isoformat() if order.reviewed_at else '',
        'approvedBy': user_names.get(order.approved_by, '') if order.approved_by else '',
        'rejectionReason': order.rejection_reason or '',
        'approvalComment': order.approval_comment or '',
    }


@api_handles.route('/cluster_oracle_v2', methods=['GET', 'POST'])
@login_required
def cluster_oracle_v2():

    role = (current_user.role or '').strip()
    if role not in ORACLE_VIEW_ROLES:
        return {
            'type': 'error',
            'message': 'Access denied. Only Cluster Managers and Admins can access this page.',
            'redirect_url': url_for('views.home'),
        }

    cluster = None
    if role == 'Cluster Manager':
        cluster = Cluster.query.filter_by(manager_id=current_user.id).first()
        if not cluster:
            return {
                'type': 'error',
                'message': 'You are not assigned to any cluster yet.',
                'redirect_url': url_for('views.home'),
            }
    else:
        try:
            cluster_id = int(request.form.get('cluster_id') or request.args.get('cluster_id') or 0)
        except (ValueError, TypeError):
            cluster_id = 0
        if not cluster_id:
            return {
                'type': 'error',
                'message': 'Please choose a cluster to view Oracle.',
                'redirect_url': url_for('admin.clusters'),
            }
        cluster = Cluster.query.get(cluster_id)
        if not cluster:
            return {
                'type': 'error',
                'message': 'Cluster not found.',
                'redirect_url': url_for('admin.clusters'),
            }

    selected_date_str = request.form.get('date') or request.args.get('date') or ''
    try:
        selected_date = datetime.strptime(selected_date_str, '%Y-%m-%d').date() if selected_date_str else _date.today()
    except ValueError:
        selected_date = _date.today()

    stores = Store.query.filter_by(cluster_id=cluster.id).all()
    stores = _apply_store_scope_filter(stores, request)
    store_ids = [s.id for s in stores]

    products = ProductMaster.query.order_by(ProductMaster.category, ProductMaster.description).all()

    buffers_map = {}
    if store_ids:
        saved_buffers = StoreProductBuffer.query.filter(StoreProductBuffer.store_id.in_(store_ids)).all()
        for b in saved_buffers:
            buffers_map.setdefault(str(b.store_id), {})[str(b.product_id)] = b.buffer_pct

    orders = (
        OracleOrder.query
        .options(
            joinedload(OracleOrder.creator),
            joinedload(OracleOrder.product),
            joinedload(OracleOrder.store),
        )
        .filter(OracleOrder.store_id.in_(store_ids) if store_ids else db.false())
        .order_by(OracleOrder.created_at.desc())
        .all()
    )
    user_names = _oracle_user_names(orders)
    serialized_orders = [_oracle_serialize_order(order, user_names) for order in orders]

    admin_shell = role in ORACLE_ADMIN_SHELL_ROLES

    return {
        'type': 'success',
        'role': role,
        'admin_shell': admin_shell,
        'can_approve': role in ORACLE_APPROVER_ROLES,
        'cluster': {'id': cluster.id, 'name': cluster.name},
        'team_name': _get_team_name(cluster),
        'selected_date': selected_date.strftime('%Y-%m-%d'),
        'today': _date.today().strftime('%Y-%m-%d'),
        'stores': [{'id': s.id, 'name': s.name, 'address': s.address or ''} for s in stores],
        'products': [
            {
                'id': p.id,
                'code': p.code if p.code is not None else p.id,
                'name': p.description,
                'category': p.category,
                'plant_price': float(p.tp or 0),
                'selling_price': float(p.sp_np or p.sp_p or 0),
            }
            for p in products
        ],
        'buffers_map': buffers_map,
        'pending_approvals': [o for o in serialized_orders if o['status'] == 'pending'],
        'approval_history': [
            o for o in serialized_orders
            if o['status'] in ('approved', 'rejected') and o['reviewedAt']
        ],
        'cluster_sidebar_stores': _build_cluster_sidebar_stores(stores),
        'force_cluster_sidebar': admin_shell,
        'cluster_sidebar_cluster_id': cluster.id if admin_shell else '',
    }


# ================================
# Cluster Manager Section End
# ================================


# ================================
# nWoW API
# ================================

# sort_by: (store field, SKU field)
WOW_SORT_FIELDS = {
    'name': ('name', 'description'),
    'sales': ('actual', None),
    'sold': ('sold_qty', 'qty_sold'),
    'wastage': ('wastage_peso', 'wastage_amount'),
    'wastage_qty': (None, 'wastage_qty'),
    'wastage_pct': ('wastage_pct', None),
    'ei': ('ei_peso', 'total_peso_srp'),
    'delivery': ('delivery_tom', 'delivery_tom_peso'),
    'vs_tgt': ('vs_tgt_pct', None),
    'vs_ly': ('vs_ly_pct', None),
}


def _sort_rows(rows, sort_by, descending=False):
    rows = list(rows or [])
    if not sort_by:
        return rows

    def value_of(row):
        if isinstance(row, dict):
            return row.get(sort_by)
        return getattr(row, sort_by, None)

    def sort_key(row):
        value = value_of(row)
        if isinstance(value, str):
            return (1, value.casefold())
        return (0, value)

    filled = [r for r in rows if value_of(r) is not None]
    empty = [r for r in rows if value_of(r) is None]
    filled.sort(key=sort_key, reverse=descending)
    return filled + empty


@api_handles.route('/wow_v2', methods=['GET','POST'])
@login_required
def wow_v2_data():
    role = (current_user.role or '').strip()
    if role not in ('Cluster Manager', 'Admin', 'Superadmin', 'General Manager', 'Area Manager', 'Store Manager', 'Operations Manager', 'Auditor'):
        return jsonify({'type': 'error', 'message': 'Access denied.'}), 403

    area_id = request.args.get('area_id', type=int)
    raw_cluster_id = (request.args.get('cluster_id') or '').strip().lower()
    cluster_id = request.args.get('cluster_id', type=int)

    if role == 'Store Manager':
        sm_store = Store.query.filter_by(manager_id=current_user.id).first()
        if not sm_store:
            return jsonify({'type': 'error', 'message': 'You are not assigned to any store yet.'}), 404
        cluster = Cluster.query.get(sm_store.cluster_id) if sm_store.cluster_id else None
        if not cluster:
            cluster = SimpleNamespace(id=0, name=sm_store.name)
        stores = [sm_store]
    elif role == 'Cluster Manager':
        cluster = Cluster.query.filter_by(manager_id=current_user.id).first()
        if not cluster:
            return jsonify({'type': 'error', 'message': 'You are not assigned to any cluster yet.'}), 404
        stores = Store.query.filter_by(cluster_id=cluster.id).order_by(Store.name.asc()).all()
        stores = _apply_store_scope_filter(stores, request)
    else:
        allowed_ids = (_get_area_manager_cluster_ids(current_user) or set()) if role == 'Area Manager' else None
        area_cids = None
        area_name = None
        if area_id:
            am_user = User.query.filter_by(id=area_id, role='Area Manager').first()
            if am_user:
                area_cids = {int(c.id) for c in (am_user.assigned_clusters or []) if c.id is not None}
                area_name = ((am_user.full_name or '').strip() or am_user.username or f"Area {am_user.id}")

        effective_ids = allowed_ids
        if area_cids is not None:
            effective_ids = (effective_ids & area_cids) if effective_ids is not None else area_cids

        if raw_cluster_id == 'all' or (area_id and not cluster_id) or not cluster_id:
            q = Cluster.query
            if effective_ids is not None:
                if not effective_ids:
                    return jsonify({'type': 'error', 'message': 'No clusters found for the selected area.'}), 404
                q = q.filter(Cluster.id.in_(list(effective_ids)))
            clusters_list = q.order_by(Cluster.name.asc()).all()
            if not clusters_list:
                return jsonify({'type': 'error', 'message': 'No clusters found.'}), 404
            cids = [c.id for c in clusters_list]
            cluster = SimpleNamespace(id='all', name=(area_name or 'All Clusters'))
            stores = Store.query.filter(Store.cluster_id.in_(cids)).order_by(Store.name.asc()).all()
            stores = _apply_store_scope_filter(stores, request)
        else:
            if not cluster_id:
                q = Cluster.query
                if effective_ids is not None:
                    if not effective_ids:
                        return jsonify({'type': 'error', 'message': 'No clusters found.'}), 404
                    q = q.filter(Cluster.id.in_(list(effective_ids)))
                cluster = q.order_by(Cluster.name.asc()).first()
            elif effective_ids is not None and cluster_id not in effective_ids:
                return jsonify({'type': 'error', 'message': 'Access denied. You are not assigned to this cluster.'}), 403
            else:
                cluster = Cluster.query.get(cluster_id)
            if not cluster:
                return jsonify({'type': 'error', 'message': 'Cluster not found.'}), 404
            stores = Store.query.filter_by(cluster_id=cluster.id).order_by(Store.name.asc()).all()
            stores = _apply_store_scope_filter(stores, request)

    raw_date = (request.args.get('date') or '').strip()
    if raw_date:
        try:
            selected_date = _dt.strptime(raw_date, '%Y-%m-%d').date()
        except ValueError:
            selected_date = _date.today() - _timedelta(days=1)
    else:
        selected_date = _date.today() - _timedelta(days=1)

    store_filter = request.args.get('store_id', type=int)
    if role == 'Store Manager' and stores:
        store_filter = stores[0].id
    elif store_filter and store_filter not in {s.id for s in stores}:
        store_filter = None

    wow = _build_wow_data(cluster, stores, selected_date, store_filter_id=store_filter)
    d2_dt = selected_date + _timedelta(days=2)
    d5_dt = selected_date + _timedelta(days=5)
    d4_dt = selected_date + _timedelta(days=4)
    d3_dt = selected_date + _timedelta(days=3)

    from .views import _build_wow_area_comparison
    cluster_comp = _build_wow_cluster_comparison(selected_date)
    area_comp = _build_wow_area_comparison(cluster_comp)

    sort_by = (request.args.get('sort_by') or '').strip().lower()
    store_key, sku_key = WOW_SORT_FIELDS.get(sort_by, (None, None))
    default_dir = 'asc' if sort_by == 'name' else 'desc'
    descending = (request.args.get('sort_dir') or default_dir).strip().lower() == 'desc'

    return jsonify({
        'type': 'success',
        'cluster': {'id': cluster.id, 'name': cluster.name, 'team_name': _get_team_name(cluster)},
        'stores': [{'id': s.id, 'name': s.name} for s in stores],
        'filters': {
            'date': selected_date.strftime('%Y-%m-%d'),
            'date_display': selected_date.strftime('%b %d, %Y'),
            'next_date_display': wow['next_date'].strftime('%b %d, %Y'),
            'store_id': store_filter,
            'sort_by': sort_by if sort_by in WOW_SORT_FIELDS else '',
            'sort_dir': 'desc' if descending else 'asc',
        },
        'labels': {
            'd2': f"{d2_dt.month}/{d2_dt.day}/{d2_dt.year}",
            'd5': f"{d5_dt.month}/{d5_dt.day}/{d5_dt.year}",
            'd4': f"{d4_dt.month}/{d4_dt.day}/{d4_dt.year}",
            'd3': f"{d3_dt.month}/{d3_dt.day}/{d3_dt.year}",
        },
        'cluster_kpis': wow['cluster_kpis'],
        'cluster_conso': wow['cluster_conso'],
        'store_summaries': _sort_rows(wow['store_summaries'], store_key, descending),
        'grouped_sku_rows': [
            {'group': grp, 'items': _sort_rows(items, sku_key, descending)}
            for grp, items in wow['grouped_sku_rows']
        ],
        'alerts': wow['alerts'],
        'trend_7d': wow['trend_7d'],
        'cluster_comparison': cluster_comp,
        'area_comparison': area_comp,
    })


# ================================
# nWoW API end
# ================================


# ================================
# Other Section
# ================================
def is_admin(silent=False):
    if current_user.type == 1 or current_user.type == '1':
        return 1
    else:
        return 0

# ================================
# Other Section End
# ================================
