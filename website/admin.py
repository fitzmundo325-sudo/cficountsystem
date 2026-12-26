from flask import Blueprint, redirect, render_template, request, url_for, flash, jsonify, session, send_file, current_app
from .models import (
    User,
    Store,
    Cluster,
    DailyReport,
    StoreTarget,
    ProductMaster,
    ProductAlias,
    AuditLog,
    GlobalInvenSyncConfig,
    MaintenanceMode,
    PosSold,
    PosSoldStaging,
    PosSoldDraft,
    RsoDelivery,
    RsoDeliveryDraft,
    MenuInventoryItem,
    DailyEndingInventory,
    DailyEndingInventoryItem,
    TafTransfer,
    TafTransferItem,
    StoreProductBuffer,
    ProductPriceChangeLog,
    SupplyItem,
    SupplyRequest,
    SupplyRequestItem,
)
from . import db, cache
from .audit import log_audit_event, verify_audit_chain
from werkzeug.security import check_password_hash, generate_password_hash
from flask_login import login_required, current_user
from sqlalchemy import or_, cast, String, func, case
from sqlalchemy.orm import selectinload
from sqlalchemy import select, create_engine
import pandas as pd
from datetime import datetime, timedelta, date
from decimal import Decimal
from werkzeug.utils import secure_filename
import os
import re
import json
import math
import io
import tempfile
from difflib import SequenceMatcher
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter


admin = Blueprint('admin', __name__)

def _can_manage_users():
    return current_user.role in ('Superadmin', 'Admin', 'General Manager')


def _daily_report_has_meaningful_data(report):
    if not report:
        return False

    if (report.ci_number or '').strip():
        return True

    numeric_fields = [
        'pos_gross_sales', 'pos_net_sales', 'pos_tc',
        'ci_regular_gross_sales', 'ci_regular_net_sales', 'ci_tc',
        'ci_sales_discount',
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
        'ending_inv_slices', 'ending_inv_mamon',
        'spoilage_gc', 'spoilage_rolls', 'spoilage_premium', 'spoilage_others',
        'senior_pwd_discount', 'promo_ldts_discount', 'bulk_orders_discount',
        'total_net_spoilage', 'spoilage_percentage', 'mtd_percentage',
    ]

    for field_name in numeric_fields:
        value = getattr(report, field_name, None)
        if value is None:
            continue
        try:
            if float(value) != 0.0:
                return True
        except (TypeError, ValueError):
            continue

    return False


def _delete_empty_pending_report(report):
    if not report or report.status != 'Pending':
        return False

    if PosSold.query.filter_by(daily_report_id=report.id).first():
        return False

    if _daily_report_has_meaningful_data(report):
        return False

    db.session.delete(report)
    return True


_CLEAR_DATA_OPTIONS = {
    'rso': {
        'label': 'RSO delivery data',
        'confirmation': 'DELETE RSO',
    },
    'pos_sold': {
        'label': 'POS Sold data',
        'confirmation': 'DELETE POS SOLD',
    },
    'daily_sales': {
        'label': 'Daily Sales reports and POS Sold data',
        'confirmation': 'DELETE DAILY SALES',
    },
    'invensync': {
        'label': 'InvenSync inventory data',
        'confirmation': 'DELETE INVENSYNC',
    },
    'transfers': {
        'label': 'TransAct transfer data',
        'confirmation': 'DELETE TRANSFERS',
    },
    'targets': {
        'label': 'Store target data',
        'confirmation': 'DELETE TARGETS',
    },
    'all_operational': {
        'label': 'All operational data',
        'confirmation': 'DELETE ALL OPERATIONAL DATA',
    },
}


def _is_grand_total_product_name(product_name):
    normalized = re.sub(r'[^a-z0-9]+', '', str(product_name or '').strip().lower())
    return normalized.startswith('grandtotal')


def _normalize_product_text(value):
    return re.sub(r'[^a-z0-9]+', '', str(value or '').strip().lower())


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


def _build_top_products_from_reports(reports):
    product_map = [
        ('GC', 'pos_qty_gc', 'bg-indigo-500', 'bg-indigo-100 text-indigo-700'),
        ('Rolls', 'pos_qty_rolls', 'bg-slate-600', 'bg-slate-200 text-slate-700'),
        ('Premium', 'pos_qty_premium', 'bg-emerald-500', 'bg-emerald-100 text-emerald-700'),
        ('Cheesy Ensay', 'pos_qty_cheesy_ensay', 'bg-rose-500', 'bg-rose-100 text-rose-700'),
        ('Slices', 'pos_qty_slices', 'bg-slate-400', 'bg-slate-200 text-slate-700'),
        ('Mamon Sold', 'pos_qty_mamon', 'bg-amber-500', 'bg-amber-100 text-amber-700'),
    ]

    products = []
    for name, field, bar_class, badge_class in product_map:
        units = sum(int(getattr(report, field, 0) or 0) for report in reports)
        products.append({
            'name': name,
            'units': units,
            'bar_class': bar_class,
            'badge_class': badge_class,
        })

    products = sorted(products, key=lambda item: item['units'], reverse=True)
    max_units = max((item['units'] for item in products), default=0)
    total_units = sum(item['units'] for item in products)

    for rank, item in enumerate(products, start=1):
        item['rank'] = rank
        item['bar_percent'] = (float(item['units']) / float(max_units) * 100.0) if max_units > 0 else 0.0
        item['share_percent'] = (float(item['units']) / float(total_units) * 100.0) if total_units > 0 else 0.0

    return products


def _build_store_product_mix_from_reports(reports, stores):
    store_lookup = {store.id: store.name for store in stores}
    product_defs = [
        ('GC', 'pos_qty_gc', '#6366f1'),
        ('Rolls', 'pos_qty_rolls', '#475569'),
        ('Premium', 'pos_qty_premium', '#10b981'),
        ('Cheesy Ensay', 'pos_qty_cheesy_ensay', '#e11d48'),
        ('Slices', 'pos_qty_slices', '#94a3b8'),
        ('Mamon Sold', 'pos_qty_mamon', '#f59e0b'),
    ]

    per_store = {
        store.id: {
            'store_id': store.id,
            'store_name': store.name,
            'segments': [{'label': label, 'value': 0, 'color': color} for label, _, color in product_defs],
            'total_units': 0,
        }
        for store in stores
    }

    for report in reports:
        store_id = int(report.store_id)
        if store_id not in per_store:
            per_store[store_id] = {
                'store_id': store_id,
                'store_name': store_lookup.get(store_id, f'Store {store_id}'),
                'segments': [{'label': label, 'value': 0, 'color': color} for label, _, color in product_defs],
                'total_units': 0,
            }

        for index, (_, field_name, _) in enumerate(product_defs):
            per_store[store_id]['segments'][index]['value'] += int(getattr(report, field_name, 0) or 0)

    store_mix = sorted(per_store.values(), key=lambda item: (item['store_name'] or '').lower())
    for item in store_mix:
        item['total_units'] = sum(int(seg['value'] or 0) for seg in item['segments'])
    return store_mix


def _resolve_dashboard_month_year(month_arg, year_arg):
    if month_arg and year_arg:
        return int(year_arg), int(month_arg)

    latest_report = DailyReport.query.filter(
        DailyReport.status == 'Approved'
    ).order_by(DailyReport.report_date.desc()).first()

    base_date = latest_report.report_date if latest_report else datetime.today().date()
    return int(base_date.year), int(base_date.month)


@admin.route('/admin/pos-sold')
@login_required
def pos_sold():
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager', 'Auditor', 'Area Manager', 'Operations Manager'):
        flash('Access denied. Only Admins, Superadmins, General Managers, and Auditors can access this page.', category='error')
        return redirect(url_for('views.home'))

    from .views import _apply_store_scope_filter, _get_area_manager_cluster_ids

    active_tab = (request.args.get('tab') or 'consolidated').strip()
    if active_tab not in ('consolidated', 'review'):
        active_tab = 'consolidated'
    apply_filter = (request.args.get('apply') or '').strip() == '1'
    selected_cluster_id = request.args.get('cluster_id', type=int)
    selected_store_id = request.args.get('store_id', type=int)
    review_store_id = request.args.get('review_store_id', type=int)
    today = datetime.today().date()
    default_start_date_str = today.replace(day=1).strftime('%Y-%m-%d')
    start_date_raw = (request.args.get('start_date') or default_start_date_str).strip()
    end_date_raw = (request.args.get('end_date') or '').strip()
    review_date_raw = (request.args.get('review_date') or today.strftime('%Y-%m-%d')).strip()

    allowed_cluster_ids = _get_area_manager_cluster_ids(current_user)

    clusters = Cluster.query.order_by(Cluster.name.asc()).all()
    if allowed_cluster_ids is not None:
        clusters = [cluster for cluster in clusters if int(cluster.id) in allowed_cluster_ids]
    cluster_lookup = {int(cluster.id): cluster for cluster in clusters}

    stores = _apply_store_scope_filter(Store.query.order_by(Store.name.asc()).all(), request)
    if allowed_cluster_ids is not None:
        stores = [store for store in stores if int(store.cluster_id or 0) in allowed_cluster_ids]
        if not stores:
            flash(
                'No stores are assigned to your clusters yet. Please contact your administrator.',
                category='warning',
            )
    stores_for_selected_cluster = [
        store for store in stores if selected_cluster_id and int(store.cluster_id or 0) == int(selected_cluster_id)
    ] if selected_cluster_id else []

    table_rows = []
    total_qty = 0
    total_gross_sales = 0.0
    total_discount = 0.0
    total_net_sales = 0.0
    distinct_store_ids = set()
    review_rows = []
    review_report = None
    review_staging = None
    review_is_staged = False
    review_summary = {
        'rows_count': 0,
        'total_qty': 0,
        'total_gross_sales': 0.0,
        'total_discount': 0.0,
        'total_net_sales': 0.0,
    }

    page = request.args.get('page', 1, type=int)
    per_page = 50

    can_show_results = False
    start_date_value = start_date_raw
    end_date_value = end_date_raw

    def _parse_iso_date(value):
        if not value:
            return None
        try:
            return datetime.strptime(value, '%Y-%m-%d').date()
        except (TypeError, ValueError):
            return None

    review_date = _parse_iso_date(review_date_raw) or today
    review_date_value = review_date.strftime('%Y-%m-%d')
    if active_tab == 'review' and review_store_id:
        review_store = Store.query.get(review_store_id)
        if not review_store:
            flash('Selected review store does not exist.', category='error')
            review_store_id = None
        elif allowed_cluster_ids is not None and int(review_store.cluster_id or 0) not in allowed_cluster_ids:
            flash('Selected review store is not assigned to you.', category='error')
            review_store_id = None
        else:
            review_report = DailyReport.query.filter_by(
                store_id=review_store_id,
                report_date=review_date,
            ).first()
            if review_report:
                review_rows = (
                    PosSold.query
                    .filter_by(daily_report_id=review_report.id)
                    .order_by(PosSold.product_name.asc(), PosSold.id.asc())
                    .all()
                )
            if not review_rows:
                review_staging = PosSoldStaging.query.filter_by(
                    store_id=review_store_id,
                    report_date=review_date,
                ).first()
                if review_staging:
                    try:
                        staged_items = json.loads(review_staging.items_json or '[]')
                    except (TypeError, ValueError):
                        staged_items = []
                    if isinstance(staged_items, list):
                        review_rows = [
                            {
                                'staged_index': item_index,
                                'product_name': str(item.get('product_name') or '').strip(),
                                'quantity': int(item.get('quantity') or 0),
                                'gross_sales': float(item.get('gross_sales') or 0.0),
                                'discount': float(item.get('discount') or 0.0),
                                'net_sales': float(item.get('net_sales') or 0.0),
                            }
                            for item_index, item in enumerate(staged_items)
                            if isinstance(item, dict) and str(item.get('product_name') or '').strip()
                        ]
                        review_rows.sort(key=lambda row: row['product_name'].lower())
                        review_is_staged = True
            review_summary = {
                'rows_count': len(review_rows),
                'total_qty': sum(int(row.quantity or 0) if not isinstance(row, dict) else int(row.get('quantity') or 0) for row in review_rows),
                'total_gross_sales': sum(float(row.gross_sales or 0.0) if not isinstance(row, dict) else float(row.get('gross_sales') or 0.0) for row in review_rows),
                'total_discount': sum(float(row.discount or 0.0) if not isinstance(row, dict) else float(row.get('discount') or 0.0) for row in review_rows),
                'total_net_sales': sum(float(row.net_sales or 0.0) if not isinstance(row, dict) else float(row.get('net_sales') or 0.0) for row in review_rows),
            }

    if apply_filter:
        if not selected_cluster_id:
            flash('Please select a cluster first.', category='error')
        elif allowed_cluster_ids is not None and selected_cluster_id not in allowed_cluster_ids:
            flash('Selected cluster is not assigned to you.', category='error')
            selected_cluster_id = None
        elif selected_cluster_id not in cluster_lookup:
            flash('Selected cluster does not exist.', category='error')
            selected_cluster_id = None
        else:
            start_date = _parse_iso_date(start_date_raw)
            end_date = _parse_iso_date(end_date_raw)
            if not start_date or not end_date:
                flash('Please select valid start and end dates.', category='error')
            else:
                if start_date > end_date:
                    start_date, end_date = end_date, start_date
                start_date_value = start_date.strftime('%Y-%m-%d')
                end_date_value = end_date.strftime('%Y-%m-%d')

                allowed_store_ids = {int(store.id) for store in stores_for_selected_cluster}
                if selected_store_id and selected_store_id not in allowed_store_ids:
                    flash('Selected store does not belong to the chosen cluster.', category='error')
                    selected_store_id = None

                alias_lookup = _get_product_alias_lookup()
                master_rows = ProductMaster.query.with_entities(ProductMaster.description, ProductMaster.category).all()
                master_category_by_normalized_name = {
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
                        Store.cluster_id == selected_cluster_id,
                        DailyReport.report_date >= start_date,
                        DailyReport.report_date <= end_date,
                    )
                )

                if selected_store_id:
                    pos_query = pos_query.filter(Store.id == selected_store_id)

                pos_rows = (
                    pos_query
                    .group_by(Store.id, Store.name, Cluster.name, PosSold.product_name, DailyReport.report_date)
                    .order_by(Store.name.asc(), DailyReport.report_date.asc(), PosSold.product_name.asc())
                    .all()
                )
                consolidated_map = {}
                for row in pos_rows:
                    raw_product_name = (row.product_name or '').strip() or 'Unnamed Product'
                    canonical_name = alias_lookup.get(_normalize_product_text(raw_product_name), raw_product_name)
                    canonical_name = (canonical_name or '').strip() or 'Unnamed Product'
                    store_id = int(row.store_id)

                    bucket_key = (store_id, canonical_name.lower())
                    if bucket_key not in consolidated_map:
                        consolidated_map[bucket_key] = {
                            'cluster_name': row.cluster_name or 'Unassigned',
                            'store_id': store_id,
                            'store_name': row.store_name or f'Store {row.store_id}',
                            'product_name': canonical_name,
                            'days_set': set(),
                            'quantity': 0,
                            'gross_sales': 0.0,
                            'discount': 0.0,
                            'net_sales': 0.0,
                        }

                    consolidated_map[bucket_key]['days_set'].add(
                        row.report_date.strftime('%Y-%m-%d') if row.report_date else ''
                    )
                    consolidated_map[bucket_key]['quantity'] += int(row.daily_qty or 0)
                    consolidated_map[bucket_key]['gross_sales'] += float(row.daily_gross_sales or 0.0)
                    consolidated_map[bucket_key]['discount'] += float(row.daily_discount or 0.0)
                    consolidated_map[bucket_key]['net_sales'] += float(row.daily_net_sales or 0.0)

                table_rows = sorted(
                    [
                        {
                            'cluster_name': payload['cluster_name'],
                            'store_id': payload['store_id'],
                            'store_name': payload['store_name'],
                            'product_name': payload['product_name'],
                            'in_masterlist': _normalize_product_text(payload['product_name']) in master_category_by_normalized_name,
                            'category': master_category_by_normalized_name.get(
                                _normalize_product_text(payload['product_name']),
                                'Uncategorized'
                            ),
                            'days_count': len([day for day in payload['days_set'] if day]),
                            'quantity': int(payload['quantity'] or 0),
                            'gross_sales': float(payload['gross_sales'] or 0.0),
                            'discount': float(payload['discount'] or 0.0),
                            'net_sales': float(payload['net_sales'] or 0.0),
                        }
                        for payload in consolidated_map.values()
                    ],
                    key=lambda item: (
                        (item.get('store_name') or '').lower(),
                        -int(item.get('quantity') or 0),
                        (item.get('product_name') or '').lower(),
                    ),
                )

                for row in table_rows:
                    qty = int(row['quantity'] or 0)
                    gross_sales = float(row['gross_sales'] or 0.0)
                    discount = float(row['discount'] or 0.0)
                    net_sales = float(row['net_sales'] or 0.0)

                    distinct_store_ids.add(int(row['store_id']))
                    total_qty += qty
                    total_gross_sales += gross_sales
                    total_discount += discount
                    total_net_sales += net_sales

                category_totals = {}
                for row in table_rows:
                    category_name = ((row.get('category') or '').strip() or 'Uncategorized')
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
                    key=lambda item: (-int(item.get('quantity') or 0), (item.get('category') or '').lower())
                )

                can_show_results = True

    total_rows = len(table_rows)
    total_pages = math.ceil(total_rows / per_page) if total_rows > 0 else 1
    page = max(1, min(page, total_pages))
    paginated_rows = table_rows[(page - 1) * per_page : page * per_page]

    return render_template(
        'admin/pos_sold.html',
        user=current_user,
        active_tab=active_tab,
        clusters=clusters,
        stores=stores,
        stores_for_selected_cluster=stores_for_selected_cluster,
        apply_filter=apply_filter,
        can_show_results=can_show_results,
        selected_cluster_id=selected_cluster_id,
        selected_store_id=selected_store_id,
        review_store_id=review_store_id,
        review_date=review_date_value,
        review_report=review_report,
        review_staging=review_staging,
        review_is_staged=review_is_staged,
        review_rows=review_rows,
        review_summary=review_summary,
        start_date=start_date_value,
        end_date=end_date_value,
        rows=paginated_rows,
        pagination={'page': page, 'per_page': per_page, 'total_pages': total_pages, 'total_rows': total_rows},
        category_metrics=category_metrics if can_show_results else [],
        summary={
            'rows_count': len(table_rows),
            'stores_count': len(distinct_store_ids),
            'total_qty': total_qty,
            'total_gross_sales': total_gross_sales,
            'total_discount': total_discount,
            'total_net_sales': total_net_sales,
        },
    )


@admin.route('/admin/pos-sold/export-excel')
@login_required
def export_pos_sold_excel():
    """Export POS Sold consolidated data to Excel - supports date range or all dates"""
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager', 'Auditor', 'Area Manager', 'Operations Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    from .views import _apply_store_scope_filter, _get_area_manager_cluster_ids

    selected_cluster_id = request.args.get('cluster_id', type=int)
    selected_store_id = request.args.get('store_id', type=int)
    start_date_raw = (request.args.get('start_date') or '').strip()
    end_date_raw = (request.args.get('end_date') or '').strip()
    export_type = request.args.get('export_type', 'range')
    scope = (request.args.get('scope') or 'cluster').strip()

    if export_type not in ('range', 'all'):
        export_type = 'range'
    if scope not in ('cluster', 'all'):
        scope = 'cluster'

    allowed_cluster_ids = _get_area_manager_cluster_ids(current_user)

    clusters = Cluster.query.order_by(Cluster.name.asc()).all()
    if allowed_cluster_ids is not None:
        clusters = [cluster for cluster in clusters if int(cluster.id) in allowed_cluster_ids]
    cluster_lookup = {int(cluster.id): cluster for cluster in clusters}

    stores = _apply_store_scope_filter(Store.query.order_by(Store.name.asc()).all(), request)
    if allowed_cluster_ids is not None:
        stores = [store for store in stores if int(store.cluster_id or 0) in allowed_cluster_ids]

    def _parse_iso_date(value):
        if not value:
            return None
        try:
            return datetime.strptime(value, '%Y-%m-%d').date()
        except (TypeError, ValueError):
            return None

    if scope == 'all':
        if not clusters:
            flash('No clusters are available to export.', category='error')
            return redirect(url_for('admin.pos_sold'))
        source_cluster_ids = {int(cluster.id) for cluster in clusters}
    else:
        if not selected_cluster_id or (allowed_cluster_ids is not None and selected_cluster_id not in allowed_cluster_ids):
            flash('Please select a valid cluster.', category='error')
            return redirect(url_for('admin.pos_sold'))
        source_cluster_ids = {selected_cluster_id}

    start_date = _parse_iso_date(start_date_raw)
    end_date = _parse_iso_date(end_date_raw)

    if export_type == 'all':
        # Get earliest and latest dates for the selected clusters/store
        earliest_query = db.session.query(func.min(DailyReport.report_date)).join(Store).filter(
            Store.cluster_id.in_(source_cluster_ids)
        )
        latest_query = db.session.query(func.max(DailyReport.report_date)).join(Store).filter(
            Store.cluster_id.in_(source_cluster_ids)
        )
        if selected_store_id:
            earliest_query = earliest_query.filter(Store.id == selected_store_id)
            latest_query = latest_query.filter(Store.id == selected_store_id)
        
        earliest = earliest_query.scalar()
        latest = latest_query.scalar()
        
        if earliest and latest:
            start_date = earliest
            end_date = latest
        else:
            start_date = end_date = date.today()
    else:
        # Default to month-to-date if not provided
        if not start_date:
            start_date = date.today().replace(day=1)
        if not end_date:
            end_date = date.today()
        
        if start_date > end_date:
            start_date, end_date = end_date, start_date

    allowed_store_ids = {int(store.id) for store in stores if int(store.cluster_id or 0) in source_cluster_ids}
    if selected_store_id and selected_store_id not in allowed_store_ids:
        flash('Selected store does not belong to the chosen cluster(s).', category='error')
        return redirect(url_for('admin.pos_sold'))

    from .admin import _get_product_alias_lookup, _normalize_product_text
    alias_lookup = _get_product_alias_lookup()
    master_rows = ProductMaster.query.with_entities(ProductMaster.description, ProductMaster.category).all()
    master_category_by_normalized_name = {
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
            Store.cluster_id.in_(source_cluster_ids),
            DailyReport.report_date >= start_date,
            DailyReport.report_date <= end_date,
        )
    )

    if selected_store_id:
        pos_query = pos_query.filter(Store.id == selected_store_id)

    pos_rows = (
        pos_query
        .group_by(Store.id, Store.name, Cluster.name, PosSold.product_name, DailyReport.report_date)
        .order_by(Store.name.asc(), DailyReport.report_date.asc(), PosSold.product_name.asc())
        .all()
    )

    consolidated_map = {}
    for row in pos_rows:
        raw_product_name = (row.product_name or '').strip() or 'Unnamed Product'
        canonical_name = alias_lookup.get(_normalize_product_text(raw_product_name), raw_product_name)
        canonical_name = (canonical_name or '').strip() or 'Unnamed Product'
        store_id = int(row.store_id)

        bucket_key = (store_id, canonical_name.lower())
        if bucket_key not in consolidated_map:
            consolidated_map[bucket_key] = {
                'cluster_name': row.cluster_name or 'Unassigned',
                'store_id': store_id,
                'store_name': row.store_name or f'Store {row.store_id}',
                'product_name': canonical_name,
                'days_set': set(),
                'quantity': 0,
                'gross_sales': 0.0,
                'discount': 0.0,
                'net_sales': 0.0,
            }

        consolidated_map[bucket_key]['days_set'].add(
            row.report_date.strftime('%Y-%m-%d') if row.report_date else ''
        )
        consolidated_map[bucket_key]['quantity'] += int(row.daily_qty or 0)
        consolidated_map[bucket_key]['gross_sales'] += float(row.daily_gross_sales or 0.0)
        consolidated_map[bucket_key]['discount'] += float(row.daily_discount or 0.0)
        consolidated_map[bucket_key]['net_sales'] += float(row.daily_net_sales or 0.0)

    table_rows = sorted(
        [
            {
                'cluster_name': payload['cluster_name'],
                'store_id': payload['store_id'],
                'store_name': payload['store_name'],
                'product_name': payload['product_name'],
                'category': master_category_by_normalized_name.get(
                    _normalize_product_text(payload['product_name']),
                    'Uncategorized'
                ),
                'days_count': len([day for day in payload['days_set'] if day]),
                'quantity': int(payload['quantity'] or 0),
                'gross_sales': float(payload['gross_sales'] or 0.0),
                'discount': float(payload['discount'] or 0.0),
                'net_sales': float(payload['net_sales'] or 0.0),
            }
            for payload in consolidated_map.values()
        ],
        key=lambda item: (
            (item.get('store_name') or '').lower(),
            -int(item.get('quantity') or 0),
            (item.get('product_name') or '').lower(),
        ),
    )

    title_font = Font(name="Calibri", size=14, bold=True, color="1E293B")
    sub_font = Font(name="Calibri", size=10, italic=True, color="64748B")
    header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="4338CA", end_color="4338CA", fill_type="solid")
    data_font = Font(name="Calibri", size=10, color="0F172A")
    money_font = Font(name="Calibri", size=10, color="0F172A")
    headers = ['Store', 'Product', 'Category', 'Days with Sales', 'Qty', 'Gross Sales', 'Discount', 'Net Sales']

    # Meta info
    cluster_name = cluster_lookup.get(selected_cluster_id, Cluster(name='Unknown')).name
    store_name = ''
    if selected_store_id:
        store = Store.query.get(selected_store_id)
        store_name = f" | Store: {store.name}" if store else ''

    if scope == 'all':
        scope_label = 'All Clusters'
    else:
        scope_label = f'Cluster: {cluster_name}'

    if export_type == 'all':
        meta_text = f"{scope_label}{store_name} | All Available Dates"
    else:
        meta_text = f"{scope_label}{store_name} | Date Range: {start_date} to {end_date}"

    exported_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    def _to_sheet_title(name):
        # Excel sheet names: max 31 chars, no []:*?/\ characters
        safe = re.sub(r'[\[\]:*?/\\]', '', str(name or 'Store')).strip()
        safe = safe[:31].strip()
        return safe or 'Store'

    store_groups = {}
    for row in table_rows:
        sid = int(row['store_id'])
        group = store_groups.get(sid)
        if group is None:
            group = {'store_name': row['store_name'], 'rows': []}
            store_groups[sid] = group
        group['rows'].append(row)

    def _write_store_sheet(ws, sname):
        ws.append(["POS SOLD EXPORT"])
        ws.cell(row=1, column=1).font = title_font

        ws.append([f"Store: {sname} | {meta_text}"])
        ws.cell(row=2, column=1).font = sub_font
        ws.append([f"Exported on: {exported_at}"])
        ws.cell(row=3, column=1).font = sub_font
        ws.append([])

        ws.append(headers)
        for col in range(1, 9):
            c = ws.cell(row=5, column=col)
            c.font = header_font
            c.fill = header_fill

    def _append_data_rows(ws, rows):
        for row in rows:
            ws.append([
                row['store_name'],
                row['product_name'],
                row['category'],
                row['days_count'],
                row['quantity'],
                row['gross_sales'],
                row['discount'],
                row['net_sales'],
            ])
            cur_row = ws.max_row
            for col in range(1, 9):
                c = ws.cell(row=cur_row, column=col)
                c.font = data_font if col < 6 else money_font
                if col >= 6:
                    c.number_format = '#,##0.00'

    def _autofit_columns(ws):
        for col in ws.columns:
            max_length = 0
            column = col[0].column_letter
            for cell in col:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 40)
            ws.column_dimensions[column].width = adjusted_width

    # Create Excel workbook with one sheet per store
    wb = Workbook()
    wb.remove(wb.active)

    used_titles = set()
    for sid in sorted(store_groups.keys()):
        group = store_groups[sid]
        base_title = _to_sheet_title(group['store_name'])
        title = base_title
        counter = 2
        while title in used_titles:
            suffix = f' ({counter})'
            title = base_title[:31 - len(suffix)] + suffix
            counter += 1
        used_titles.add(title)

        ws = wb.create_sheet(title=title)
        _write_store_sheet(ws, group['store_name'])
        _append_data_rows(ws, group['rows'])
        _autofit_columns(ws)

    if not store_groups:
        ws = wb.create_sheet(title='No Data')
        ws.append(["POS SOLD EXPORT"])
        ws.cell(row=1, column=1).font = title_font
        ws.append([meta_text])
        ws.cell(row=2, column=1).font = sub_font
        ws.append([f"Exported on: {exported_at}"])
        ws.cell(row=3, column=1).font = sub_font
        ws.append([])
        ws.append(headers)
        for col in range(1, 9):
            c = ws.cell(row=5, column=col)
            c.font = header_font
            c.fill = header_fill
        ws.append(['No data found for the selected filters.'])
        ws.cell(row=6, column=1).font = data_font
        _autofit_columns(ws)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    if scope == 'all':
        cluster_label = 'All_Clusters'
    else:
        cluster_label = cluster_name

    file_timestamp = exported_at.replace(':', '').replace(' ', '_')

    if export_type == 'all':
        filename = f'POS_Sold_Export_{cluster_label}_All_Dates_{file_timestamp}.xlsx'
    else:
        filename = f'POS_Sold_Export_{cluster_label}_{start_date}_to_{end_date}_{file_timestamp}.xlsx'
    return send_file(
        output,
        as_attachment=True,
        download_name=filename,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


def _load_pos_staging_items(staging):
    try:
        items = json.loads(staging.items_json or '[]')
    except (TypeError, ValueError):
        items = []
    return [dict(item) for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def _save_pos_staging_items_and_sync(staging, items):
    from .views import (
        _build_complete_pos_quantities,
        _reconcile_pos_sold_quantities_to_inventory,
        _validate_saved_motif_rows,
    )

    motif_rows = _validate_saved_motif_rows(items, staging.motif_breakdown_json)
    staging.items_json = json.dumps(items)
    staging.motif_breakdown_json = json.dumps(motif_rows)
    quantities = _build_complete_pos_quantities(items, motif_rows)
    _reconcile_pos_sold_quantities_to_inventory(staging.store_id, staging.report_date, quantities)


def _pos_staging_review_redirect_params():
    params = {'tab': 'review'}
    review_store_id = request.form.get('review_store_id', type=int)
    review_date = (request.form.get('review_date') or '').strip()
    if review_store_id:
        params['review_store_id'] = review_store_id
    if review_date:
        params['review_date'] = review_date
    return params


@admin.route('/admin/pos-sold/staging/<int:staging_id>/row/<int:row_index>/edit', methods=['POST'])
@login_required
def edit_staged_pos_sold_entry(staging_id, row_index):
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    staging = PosSoldStaging.query.get_or_404(staging_id)
    redirect_params = _pos_staging_review_redirect_params()
    items = _load_pos_staging_items(staging)
    if row_index < 0 or row_index >= len(items):
        flash('The staged POS Sold row no longer exists.', category='error')
        return redirect(url_for('admin.pos_sold', **redirect_params))
    try:
        new_quantity = max(0, int(request.form.get('quantity', 0)))
    except (TypeError, ValueError):
        flash('Please enter a valid POS Sold quantity.', category='error')
        return redirect(url_for('admin.pos_sold', **redirect_params))

    try:
        item = items[row_index]
        old_values = {
            'quantity': int(item.get('quantity') or 0),
            'gross_sales': float(item.get('gross_sales') or 0.0),
            'discount': float(item.get('discount') or 0.0),
            'net_sales': float(item.get('net_sales') or 0.0),
        }
        item['quantity'] = new_quantity
        if old_values['quantity'] > 0:
            factor = new_quantity / old_values['quantity']
            item['gross_sales'] = round(old_values['gross_sales'] * factor, 2)
            item['discount'] = round(old_values['discount'] * factor, 2)
            item['net_sales'] = round(old_values['net_sales'] * factor, 2)
        elif new_quantity == 0:
            item['gross_sales'] = 0.0
            item['discount'] = 0.0
            item['net_sales'] = 0.0

        _save_pos_staging_items_and_sync(staging, items)
        log_audit_event(
            action='admin.pos_sold_staging.edit',
            entity_type='PosSoldStaging',
            entity_id=staging.id,
            reason='Admin edited a saved POS Sold staging quantity.',
            details={
                'store_id': staging.store_id,
                'report_date': staging.report_date.strftime('%Y-%m-%d'),
                'row_index': row_index,
                'product_name': item.get('product_name'),
                'old': old_values,
                'new': {
                    'quantity': item.get('quantity'),
                    'gross_sales': item.get('gross_sales'),
                    'discount': item.get('discount'),
                    'net_sales': item.get('net_sales'),
                },
            },
        )
        db.session.commit()
        flash('Saved POS Sold quantity updated and synchronized to InvenSync.', category='success')
    except Exception as exc:
        db.session.rollback()
        flash(f'Error updating saved POS Sold entry: {exc}', category='error')
    return redirect(url_for('admin.pos_sold', **redirect_params))


@admin.route('/admin/pos-sold/staging/<int:staging_id>/row/<int:row_index>/delete', methods=['POST'])
@login_required
def delete_staged_pos_sold_entry(staging_id, row_index):
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    staging = PosSoldStaging.query.get_or_404(staging_id)
    redirect_params = _pos_staging_review_redirect_params()
    admin_password = request.form.get('admin_password') or ''
    if not admin_password or not check_password_hash(current_user.password or '', admin_password):
        flash('Admin password is incorrect. Delete was cancelled.', category='error')
        return redirect(url_for('admin.pos_sold', **redirect_params))
    items = _load_pos_staging_items(staging)
    if row_index < 0 or row_index >= len(items):
        flash('The staged POS Sold row no longer exists.', category='error')
        return redirect(url_for('admin.pos_sold', **redirect_params))

    try:
        removed_item = items.pop(row_index)
        if items:
            _save_pos_staging_items_and_sync(staging, items)
        else:
            from .views import _reconcile_pos_sold_quantities_to_inventory
            _reconcile_pos_sold_quantities_to_inventory(staging.store_id, staging.report_date, {})
            db.session.delete(staging)
        log_audit_event(
            action='admin.pos_sold_staging.delete',
            entity_type='PosSoldStaging',
            entity_id=staging_id,
            reason='Admin deleted an entry from saved POS Sold staging.',
            details={
                'store_id': staging.store_id,
                'report_date': staging.report_date.strftime('%Y-%m-%d'),
                'row_index': row_index,
                'deleted_item': removed_item,
            },
        )
        db.session.commit()
        flash('Saved POS Sold entry deleted and InvenSync reconciled.', category='success')
    except Exception as exc:
        db.session.rollback()
        flash(f'Error deleting saved POS Sold entry: {exc}', category='error')
    return redirect(url_for('admin.pos_sold', **redirect_params))


@admin.route('/admin/pos-sold/staging/<int:staging_id>/delete-all', methods=['POST'])
@login_required
def delete_all_staged_pos_sold_entries(staging_id):
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    staging = PosSoldStaging.query.get_or_404(staging_id)
    redirect_params = _pos_staging_review_redirect_params()
    admin_password = request.form.get('admin_password') or ''
    if not admin_password or not check_password_hash(current_user.password or '', admin_password):
        flash('Admin password is incorrect. Delete All was cancelled.', category='error')
        return redirect(url_for('admin.pos_sold', **redirect_params))

    try:
        items = _load_pos_staging_items(staging)
        from .views import _reconcile_pos_sold_quantities_to_inventory
        _reconcile_pos_sold_quantities_to_inventory(staging.store_id, staging.report_date, {})
        details = {
            'store_id': staging.store_id,
            'report_date': staging.report_date.strftime('%Y-%m-%d'),
            'deleted_count': len(items),
            'total_qty': sum(int(item.get('quantity') or 0) for item in items),
        }
        db.session.delete(staging)
        log_audit_event(
            action='admin.pos_sold_staging.delete_all',
            entity_type='PosSoldStaging',
            entity_id=staging_id,
            reason='Admin deleted all saved POS Sold staging entries.',
            details=details,
        )
        db.session.commit()
        flash(f'Deleted {len(items)} saved POS Sold entries and cleared InvenSync Sold quantities.', category='success')
    except Exception as exc:
        db.session.rollback()
        flash(f'Error deleting saved POS Sold entries: {exc}', category='error')
    return redirect(url_for('admin.pos_sold', **redirect_params))


@admin.route('/admin/pos-sold/<int:pos_sold_id>/delete', methods=['POST'])
@login_required
def delete_pos_sold_entry(pos_sold_id):
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    pos_item = PosSold.query.get_or_404(pos_sold_id)
    report = DailyReport.query.get(pos_item.daily_report_id)
    review_store_id = request.form.get('review_store_id', type=int)
    review_date = (request.form.get('review_date') or '').strip()
    admin_password = request.form.get('admin_password') or ''
    redirect_params = {'tab': 'review'}
    if review_store_id:
        redirect_params['review_store_id'] = review_store_id
    if review_date:
        redirect_params['review_date'] = review_date

    if not admin_password or not check_password_hash(current_user.password or '', admin_password):
        flash('Admin password is incorrect. Delete was cancelled.', category='error')
        return redirect(url_for('admin.pos_sold', **redirect_params))

    try:
        details = {
            'pos_sold_id': pos_item.id,
            'daily_report_id': pos_item.daily_report_id,
            'store_id': report.store_id if report else None,
            'report_date': report.report_date.strftime('%Y-%m-%d') if report and report.report_date else None,
            'product_name': pos_item.product_name,
            'quantity': pos_item.quantity,
            'gross_sales': pos_item.gross_sales,
            'discount': pos_item.discount,
            'net_sales': pos_item.net_sales,
        }
        db.session.delete(pos_item)
        db.session.flush()
        remaining_pos_items = PosSold.query.filter_by(daily_report_id=report.id).all()
        if remaining_pos_items:
            from .views import _build_complete_pos_quantities, _reconcile_pos_sold_quantities_to_inventory
            try:
                motif_rows = json.loads(report.pos_motif_breakdown_json or '[]')
            except (TypeError, ValueError):
                motif_rows = []
            if not isinstance(motif_rows, list):
                motif_rows = []
            quantities = _build_complete_pos_quantities(
                [
                    {'product_name': item.product_name, 'quantity': item.quantity}
                    for item in remaining_pos_items
                ],
                motif_rows,
            )
            _reconcile_pos_sold_quantities_to_inventory(report.store_id, report.report_date, quantities)
        else:
            report.pos_gross_sales = 0.0
            report.pos_net_sales = 0.0
            report.pos_tc = 0
            report.pos_motif_breakdown_json = '[]'
            from .views import _reconcile_pos_sold_quantities_to_inventory
            _reconcile_pos_sold_quantities_to_inventory(report.store_id, report.report_date, {})
            PosSoldStaging.query.filter_by(
                store_id=report.store_id,
                report_date=report.report_date,
            ).delete(synchronize_session=False)
            _delete_empty_pending_report(report)
        log_audit_event(
            action='admin.pos_sold.delete',
            entity_type='PosSold',
            entity_id=pos_sold_id,
            reason='Admin deleted POS Sold entry from store/date review.',
            details=details,
        )
        db.session.commit()
        flash('POS Sold entry deleted successfully.', category='success')
    except Exception as exc:
        db.session.rollback()
        flash(f'Error deleting POS Sold entry: {exc}', category='error')

    return redirect(url_for('admin.pos_sold', **redirect_params))


@admin.route('/admin/pos-sold/<int:pos_sold_id>/edit', methods=['POST'])
@login_required
def edit_pos_sold_entry(pos_sold_id):
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    pos_item = PosSold.query.get_or_404(pos_sold_id)
    report = DailyReport.query.get(pos_item.daily_report_id)
    review_store_id = request.form.get('review_store_id', type=int)
    review_date = (request.form.get('review_date') or '').strip()
    redirect_params = {'tab': 'review'}
    if review_store_id:
        redirect_params['review_store_id'] = review_store_id
    if review_date:
        redirect_params['review_date'] = review_date

    try:
        new_quantity = max(0, int(request.form.get('quantity', 0)))
    except (TypeError, ValueError):
        flash('Please enter a valid POS Sold quantity.', category='error')
        return redirect(url_for('admin.pos_sold', **redirect_params))

    try:
        old_quantity = int(pos_item.quantity or 0)
        old_values = {
            'quantity': old_quantity,
            'gross_sales': float(pos_item.gross_sales or 0.0),
            'discount': float(pos_item.discount or 0.0),
            'net_sales': float(pos_item.net_sales or 0.0),
        }
        pos_item.quantity = new_quantity
        if old_quantity > 0:
            factor = new_quantity / old_quantity
            pos_item.gross_sales = round(old_values['gross_sales'] * factor, 2)
            pos_item.discount = round(old_values['discount'] * factor, 2)
            pos_item.net_sales = round(old_values['net_sales'] * factor, 2)
        elif new_quantity == 0:
            pos_item.gross_sales = 0.0
            pos_item.discount = 0.0
            pos_item.net_sales = 0.0

        log_audit_event(
            action='admin.pos_sold.edit',
            entity_type='PosSold',
            entity_id=pos_sold_id,
            reason='Admin edited POS Sold quantity from store/date review.',
            details={
                'pos_sold_id': pos_item.id,
                'daily_report_id': pos_item.daily_report_id,
                'store_id': report.store_id if report else None,
                'report_date': report.report_date.strftime('%Y-%m-%d') if report and report.report_date else None,
                'product_name': pos_item.product_name,
                'old': old_values,
                'new': {
                    'quantity': pos_item.quantity,
                    'gross_sales': pos_item.gross_sales,
                    'discount': pos_item.discount,
                    'net_sales': pos_item.net_sales,
                },
            },
        )
        db.session.commit()
        flash('POS Sold quantity updated successfully.', category='success')
    except Exception as exc:
        db.session.rollback()
        flash(f'Error updating POS Sold entry: {exc}', category='error')

    return redirect(url_for('admin.pos_sold', **redirect_params))


@admin.route('/admin/pos-sold/delete-all', methods=['POST'])
@login_required
def delete_all_pos_sold_entries():
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    review_store_id = request.form.get('review_store_id', type=int)
    review_date_raw = (request.form.get('review_date') or '').strip()
    admin_password = request.form.get('admin_password') or ''
    redirect_params = {'tab': 'review'}
    if review_store_id:
        redirect_params['review_store_id'] = review_store_id
    if review_date_raw:
        redirect_params['review_date'] = review_date_raw

    if not admin_password or not check_password_hash(current_user.password or '', admin_password):
        flash('Admin password is incorrect. Delete All was cancelled.', category='error')
        return redirect(url_for('admin.pos_sold', **redirect_params))

    try:
        review_date = datetime.strptime(review_date_raw, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        flash('Please select a valid review date before deleting all POS Sold entries.', category='error')
        return redirect(url_for('admin.pos_sold', **redirect_params))

    report = DailyReport.query.filter_by(
        store_id=review_store_id,
        report_date=review_date,
    ).first()
    if not report:
        flash('No daily report found for the selected store/date.', category='error')
        return redirect(url_for('admin.pos_sold', **redirect_params))

    pos_items = PosSold.query.filter_by(daily_report_id=report.id).all()
    if not pos_items:
        flash('No POS Sold entries found to delete.', category='info')
        return redirect(url_for('admin.pos_sold', **redirect_params))

    try:
        deleted_count = len(pos_items)
        details = {
            'daily_report_id': report.id,
            'store_id': report.store_id,
            'report_date': review_date.strftime('%Y-%m-%d'),
            'deleted_count': deleted_count,
            'total_qty': sum(int(item.quantity or 0) for item in pos_items),
            'total_gross_sales': sum(float(item.gross_sales or 0.0) for item in pos_items),
            'total_discount': sum(float(item.discount or 0.0) for item in pos_items),
            'total_net_sales': sum(float(item.net_sales or 0.0) for item in pos_items),
        }
        for item in pos_items:
            db.session.delete(item)
        report.pos_gross_sales = 0.0
        report.pos_net_sales = 0.0
        report.pos_tc = 0
        report.pos_motif_breakdown_json = '[]'
        from .views import _reconcile_pos_sold_quantities_to_inventory
        _reconcile_pos_sold_quantities_to_inventory(review_store_id, review_date, {})
        PosSoldStaging.query.filter_by(
            store_id=review_store_id,
            report_date=review_date,
        ).delete(synchronize_session=False)
        _delete_empty_pending_report(report)
        log_audit_event(
            action='admin.pos_sold.delete_all',
            entity_type='DailyReport',
            entity_id=report.id,
            reason='Admin deleted all POS Sold entries from store/date review.',
            details=details,
        )
        db.session.commit()
        flash(f'Deleted {deleted_count} POS Sold entries for the selected store/date.', category='success')
    except Exception as exc:
        db.session.rollback()
        flash(f'Error deleting POS Sold entries: {exc}', category='error')

    return redirect(url_for('admin.pos_sold', **redirect_params))


def _clear_delivery_from_inventory_for_rso_records(store_id, report_date, rso_records):
    inventory = DailyEndingInventory.query.filter_by(
        store_id=store_id,
        inventory_date=report_date,
    ).first()
    if not inventory or not rso_records:
        return 0

    from .views import _match_rso_to_inventory, _recalculate_inventory_item

    alias_lookup = {
        str(normalized_alias or '').strip(): int(product_master_id)
        for normalized_alias, product_master_id in (
            db.session.query(ProductAlias.normalized_alias, ProductAlias.product_master_id)
            .all()
        )
        if str(normalized_alias or '').strip()
    }
    items = DailyEndingInventoryItem.query.filter_by(inventory_id=inventory.id).all()
    cleared_count = 0
    for item in items:
        if not item.product_master_id:
            continue
        product = ProductMaster.query.get(item.product_master_id)
        if not product:
            continue
        if any(_match_rso_to_inventory(rso_record, product, alias_lookup) for rso_record in rso_records):
            item.delivery_qty = 0
            item.delivery_reviewed_date = None
            _recalculate_inventory_item(item)
            cleared_count += 1
    return cleared_count


@admin.route('/admin/delivery')
@login_required
def delivery():
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager', 'Auditor', 'Area Manager', 'Operations Manager'):
        flash('Access denied. Only Admins, Superadmins, General Managers, and Auditors can access this page.', category='error')
        return redirect(url_for('views.home'))

    from .views import _apply_store_scope_filter, _get_area_manager_cluster_ids

    active_tab = (request.args.get('tab') or 'consolidated').strip()
    if active_tab not in ('consolidated', 'review'):
        active_tab = 'consolidated'
    apply_filter = (request.args.get('apply') or '').strip() == '1'
    selected_cluster_id = request.args.get('cluster_id', type=int)
    selected_store_id = request.args.get('store_id', type=int)
    review_store_id = request.args.get('review_store_id', type=int)
    today = datetime.today().date()
    default_start_date_str = today.replace(day=1).strftime('%Y-%m-%d')
    start_date_raw = (request.args.get('start_date') or default_start_date_str).strip()
    end_date_raw = (request.args.get('end_date') or '').strip()
    review_date_raw = (request.args.get('review_date') or today.strftime('%Y-%m-%d')).strip()

    allowed_cluster_ids = _get_area_manager_cluster_ids(current_user)

    clusters = Cluster.query.order_by(Cluster.name.asc()).all()
    if allowed_cluster_ids is not None:
        clusters = [cluster for cluster in clusters if int(cluster.id) in allowed_cluster_ids]
    cluster_lookup = {int(cluster.id): cluster for cluster in clusters}

    stores = _apply_store_scope_filter(Store.query.order_by(Store.name.asc()).all(), request)
    if allowed_cluster_ids is not None:
        stores = [store for store in stores if int(store.cluster_id or 0) in allowed_cluster_ids]
        if not stores:
            flash(
                'No stores are assigned to your clusters yet. Please contact your administrator.',
                category='warning',
            )
    stores_for_selected_cluster = [
        store for store in stores if selected_cluster_id and int(store.cluster_id or 0) == int(selected_cluster_id)
    ] if selected_cluster_id else []

    table_rows = []
    distinct_store_ids = set()
    total_qty = 0
    total_received_qty = 0
    review_rows = []
    review_summary = {
        'rows_count': 0,
        'total_qty': 0,
        'total_received_qty': 0,
    }
    start_date_value = start_date_raw
    end_date_value = end_date_raw
    can_show_results = False
    page = request.args.get('page', 1, type=int)
    per_page = 50

    def _parse_iso_date(value):
        if not value:
            return None
        try:
            return datetime.strptime(value, '%Y-%m-%d').date()
        except (TypeError, ValueError):
            return None

    review_date = _parse_iso_date(review_date_raw) or today
    review_date_value = review_date.strftime('%Y-%m-%d')
    if active_tab == 'review' and review_store_id:
        review_store = Store.query.get(review_store_id)
        if not review_store:
            flash('Selected review store does not exist.', category='error')
            review_store_id = None
        elif allowed_cluster_ids is not None and int(review_store.cluster_id or 0) not in allowed_cluster_ids:
            flash('Selected review store is not assigned to you.', category='error')
            review_store_id = None
        else:
            review_rows = (
                RsoDelivery.query
                .filter_by(store_id=review_store_id, report_date=review_date)
                .order_by(RsoDelivery.rso_no.asc(), RsoDelivery.product_name.asc(), RsoDelivery.id.asc())
                .all()
            )
            review_summary = {
                'rows_count': len(review_rows),
                'total_qty': sum(int(row.quantity or 0) for row in review_rows),
                'total_received_qty': sum(int(row.received_quantity if row.received_quantity is not None else row.quantity or 0) for row in review_rows),
            }

    if apply_filter:
        if not selected_cluster_id:
            flash('Please select a cluster first.', category='error')
        elif allowed_cluster_ids is not None and selected_cluster_id not in allowed_cluster_ids:
            flash('Selected cluster is not assigned to you.', category='error')
            selected_cluster_id = None
        elif selected_cluster_id not in cluster_lookup:
            flash('Selected cluster does not exist.', category='error')
            selected_cluster_id = None
        else:
            start_date = _parse_iso_date(start_date_raw)
            end_date = _parse_iso_date(end_date_raw)
            if not start_date or not end_date:
                flash('Please select valid start and end dates.', category='error')
            else:
                if start_date > end_date:
                    start_date, end_date = end_date, start_date
                start_date_value = start_date.strftime('%Y-%m-%d')
                end_date_value = end_date.strftime('%Y-%m-%d')

                allowed_store_ids = {int(store.id) for store in stores_for_selected_cluster}
                if selected_store_id and selected_store_id not in allowed_store_ids:
                    flash('Selected store does not belong to the chosen cluster.', category='error')
                    selected_store_id = None

                delivery_query = (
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
                        Store.cluster_id == selected_cluster_id,
                        RsoDelivery.report_date >= start_date,
                        RsoDelivery.report_date <= end_date,
                    )
                )
                if selected_store_id:
                    delivery_query = delivery_query.filter(Store.id == selected_store_id)

                delivery_rows = (
                    delivery_query
                    .group_by(Store.id, Store.name, Cluster.name, RsoDelivery.product_name, RsoDelivery.report_date, RsoDelivery.upload_source)
                    .order_by(Store.name.asc(), RsoDelivery.report_date.asc(), RsoDelivery.product_name.asc())
                    .all()
                )
                table_rows = [
                    {
                        'cluster_name': row.cluster_name or 'Unassigned',
                        'store_id': int(row.store_id),
                        'store_name': row.store_name or f'Store {row.store_id}',
                        'report_date': row.report_date,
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
                for row in table_rows:
                    distinct_store_ids.add(int(row['store_id']))
                    total_qty += int(row['quantity'] or 0)
                    total_received_qty += int(row['received_quantity'] or 0)
                can_show_results = True

    total_rows = len(table_rows)
    total_pages = math.ceil(total_rows / per_page) if total_rows > 0 else 1
    page = max(1, min(page, total_pages))
    paginated_rows = table_rows[(page - 1) * per_page : page * per_page]

    return render_template(
        'admin/delivery.html',
        user=current_user,
        active_tab=active_tab,
        clusters=clusters,
        stores=stores,
        stores_for_selected_cluster=stores_for_selected_cluster,
        apply_filter=apply_filter,
        can_show_results=can_show_results,
        selected_cluster_id=selected_cluster_id,
        selected_store_id=selected_store_id,
        review_store_id=review_store_id,
        review_date=review_date_value,
        review_rows=review_rows,
        review_summary=review_summary,
        start_date=start_date_value,
        end_date=end_date_value,
        rows=paginated_rows,
        pagination={'page': page, 'per_page': per_page, 'total_pages': total_pages, 'total_rows': total_rows},
        summary={
            'rows_count': len(table_rows),
            'stores_count': len(distinct_store_ids),
            'total_qty': total_qty,
            'total_received_qty': total_received_qty,
        },
    )


@admin.route('/admin/delivery/export-excel')
@login_required
def export_delivery_excel():
    """Export Delivery consolidated data to Excel - supports date range or all dates"""
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager', 'Auditor', 'Area Manager', 'Operations Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    from .views import _apply_store_scope_filter, _get_area_manager_cluster_ids

    selected_cluster_id = request.args.get('cluster_id', type=int)
    selected_store_id = request.args.get('store_id', type=int)
    start_date_raw = (request.args.get('start_date') or '').strip()
    end_date_raw = (request.args.get('end_date') or '').strip()
    export_type = request.args.get('export_type', 'range')
    scope = (request.args.get('scope') or 'cluster').strip()

    if export_type not in ('range', 'all'):
        export_type = 'range'
    if scope not in ('cluster', 'all'):
        scope = 'cluster'

    allowed_cluster_ids = _get_area_manager_cluster_ids(current_user)

    clusters = Cluster.query.order_by(Cluster.name.asc()).all()
    if allowed_cluster_ids is not None:
        clusters = [cluster for cluster in clusters if int(cluster.id) in allowed_cluster_ids]
    cluster_lookup = {int(cluster.id): cluster for cluster in clusters}

    stores = _apply_store_scope_filter(Store.query.order_by(Store.name.asc()).all(), request)
    if allowed_cluster_ids is not None:
        stores = [store for store in stores if int(store.cluster_id or 0) in allowed_cluster_ids]

    def _parse_iso_date(value):
        if not value:
            return None
        try:
            return datetime.strptime(value, '%Y-%m-%d').date()
        except (TypeError, ValueError):
            return None

    if scope == 'all':
        if not clusters:
            flash('No clusters are available to export.', category='error')
            return redirect(url_for('admin.delivery'))
        source_cluster_ids = {int(cluster.id) for cluster in clusters}
    else:
        if not selected_cluster_id or (allowed_cluster_ids is not None and selected_cluster_id not in allowed_cluster_ids):
            flash('Please select a valid cluster.', category='error')
            return redirect(url_for('admin.delivery'))
        source_cluster_ids = {selected_cluster_id}

    start_date = _parse_iso_date(start_date_raw)
    end_date = _parse_iso_date(end_date_raw)

    if export_type == 'all':
        # Get earliest and latest dates for the selected clusters/store
        earliest_query = db.session.query(func.min(RsoDelivery.report_date)).join(Store).filter(
            Store.cluster_id.in_(source_cluster_ids)
        )
        latest_query = db.session.query(func.max(RsoDelivery.report_date)).join(Store).filter(
            Store.cluster_id.in_(source_cluster_ids)
        )
        if selected_store_id:
            earliest_query = earliest_query.filter(Store.id == selected_store_id)
            latest_query = latest_query.filter(Store.id == selected_store_id)
        
        earliest = earliest_query.scalar()
        latest = latest_query.scalar()
        
        if earliest and latest:
            start_date = earliest
            end_date = latest
        else:
            start_date = end_date = date.today()
    else:
        # Default to month-to-date if not provided
        if not start_date:
            start_date = date.today().replace(day=1)
        if not end_date:
            end_date = date.today()
        
        if start_date > end_date:
            start_date, end_date = end_date, start_date

    allowed_store_ids = {int(store.id) for store in stores if int(store.cluster_id or 0) in source_cluster_ids}
    if selected_store_id and selected_store_id not in allowed_store_ids:
        flash('Selected store does not belong to the chosen cluster(s).', category='error')
        return redirect(url_for('admin.delivery'))

    delivery_query = (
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
        )
        .join(Store, Store.id == RsoDelivery.store_id)
        .outerjoin(Cluster, Cluster.id == Store.cluster_id)
        .filter(
            Store.cluster_id.in_(source_cluster_ids),
            RsoDelivery.report_date >= start_date,
            RsoDelivery.report_date <= end_date,
        )
    )
    if selected_store_id:
        delivery_query = delivery_query.filter(Store.id == selected_store_id)

    delivery_rows = (
        delivery_query
        .group_by(Store.id, Store.name, Cluster.name, RsoDelivery.product_name, RsoDelivery.report_date, RsoDelivery.upload_source)
        .order_by(Store.name.asc(), RsoDelivery.report_date.asc(), RsoDelivery.product_name.asc())
        .all()
    )

    table_rows = [
        {
            'cluster_name': row.cluster_name or 'Unassigned',
            'store_id': int(row.store_id),
            'store_name': row.store_name or f'Store {row.store_id}',
            'report_date': row.report_date,
            'product_name': (row.product_name or '').strip() or 'Unnamed Product',
            'upload_source': row.upload_source or 'delivery',
            'entry_count': int(row.entry_count or 0),
            'quantity': int(row.total_qty or 0),
            'received_quantity': int(row.total_received_qty or 0),
        }
        for row in delivery_rows
    ]

    # Create Excel workbook with one sheet per store
    wb = Workbook()
    wb.remove(wb.active)

    title_font = Font(name="Calibri", size=14, bold=True, color="1E293B")
    sub_font = Font(name="Calibri", size=10, italic=True, color="64748B")
    header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="047857", end_color="047857", fill_type="solid")
    data_font = Font(name="Calibri", size=10, color="0F172A")
    headers = ['Store', 'Date', 'Product', 'Source', 'Entries', 'Qty', 'Received Qty']

    # Meta info
    cluster_name = cluster_lookup.get(selected_cluster_id, Cluster(name='Unknown')).name
    store_name = ''
    if selected_store_id:
        store = Store.query.get(selected_store_id)
        store_name = f" | Store: {store.name}" if store else ''

    if scope == 'all':
        scope_label = 'All Clusters'
    else:
        scope_label = f'Cluster: {cluster_name}'

    if export_type == 'all':
        meta_text = f"{scope_label}{store_name} | All Available Dates"
    else:
        meta_text = f"{scope_label}{store_name} | Date Range: {start_date} to {end_date}"

    exported_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    def _to_sheet_title(name):
        # Excel sheet names: max 31 chars, no []:*?/\ characters
        safe = re.sub(r'[\[\]:*?/\\]', '', str(name or 'Store')).strip()
        safe = safe[:31].strip()
        return safe or 'Store'

    store_groups = {}
    for row in table_rows:
        sid = int(row['store_id'])
        group = store_groups.get(sid)
        if group is None:
            group = {'store_name': row['store_name'], 'rows': []}
            store_groups[sid] = group
        group['rows'].append(row)

    def _write_store_sheet(ws, sname):
        ws.append(["DELIVERY EXPORT"])
        ws.cell(row=1, column=1).font = title_font

        ws.append([f"Store: {sname} | {meta_text}"])
        ws.cell(row=2, column=1).font = sub_font
        ws.append([f"Exported on: {exported_at}"])
        ws.cell(row=3, column=1).font = sub_font
        ws.append([])

        ws.append(headers)
        for col in range(1, 8):
            c = ws.cell(row=5, column=col)
            c.font = header_font
            c.fill = header_fill

    def _append_data_rows(ws, rows):
        for row in rows:
            ws.append([
                row['store_name'],
                row['report_date'].strftime('%Y-%m-%d') if row['report_date'] else '',
                row['product_name'],
                row['upload_source'],
                row['entry_count'],
                row['quantity'],
                row['received_quantity'],
            ])
            for col in range(1, 8):
                c = ws.cell(row=ws.max_row, column=col)
                c.font = data_font

    def _autofit_columns(ws):
        for col in ws.columns:
            max_length = 0
            column = col[0].column_letter
            for cell in col:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 40)
            ws.column_dimensions[column].width = adjusted_width

    used_titles = set()
    for sid in sorted(store_groups.keys()):
        group = store_groups[sid]
        base_title = _to_sheet_title(group['store_name'])
        title = base_title
        counter = 2
        while title in used_titles:
            suffix = f' ({counter})'
            title = base_title[:31 - len(suffix)] + suffix
            counter += 1
        used_titles.add(title)

        ws = wb.create_sheet(title=title)
        _write_store_sheet(ws, group['store_name'])
        _append_data_rows(ws, group['rows'])
        _autofit_columns(ws)

    if not store_groups:
        ws = wb.create_sheet(title='No Data')
        ws.append(["DELIVERY EXPORT"])
        ws.cell(row=1, column=1).font = title_font
        ws.append([meta_text])
        ws.cell(row=2, column=1).font = sub_font
        ws.append([f"Exported on: {exported_at}"])
        ws.cell(row=3, column=1).font = sub_font
        ws.append([])
        ws.append(headers)
        for col in range(1, 8):
            c = ws.cell(row=5, column=col)
            c.font = header_font
            c.fill = header_fill
        ws.append(['No data found for the selected filters.'])
        ws.cell(row=6, column=1).font = data_font
        _autofit_columns(ws)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    if scope == 'all':
        cluster_label = 'All_Clusters'
    else:
        cluster_label = cluster_name

    file_timestamp = exported_at.replace(':', '').replace(' ', '_')

    if export_type == 'all':
        filename = f'Delivery_Export_{cluster_label}_All_Dates_{file_timestamp}.xlsx'
    else:
        filename = f'Delivery_Export_{cluster_label}_{start_date}_to_{end_date}_{file_timestamp}.xlsx'
    return send_file(
        output,
        as_attachment=True,
        download_name=filename,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


@admin.route('/admin/delivery/<int:delivery_id>/delete', methods=['POST'])
@login_required
def delete_delivery_entry(delivery_id):
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    delivery_item = RsoDelivery.query.get_or_404(delivery_id)
    review_store_id = request.form.get('review_store_id', type=int)
    review_date = (request.form.get('review_date') or '').strip()
    admin_password = request.form.get('admin_password') or ''
    redirect_params = {'tab': 'review'}
    if review_store_id:
        redirect_params['review_store_id'] = review_store_id
    if review_date:
        redirect_params['review_date'] = review_date

    if not admin_password or not check_password_hash(current_user.password or '', admin_password):
        flash('Admin password is incorrect. Delete was cancelled.', category='error')
        return redirect(url_for('admin.delivery', **redirect_params))

    try:
        details = {
            'delivery_id': delivery_item.id,
            'store_id': delivery_item.store_id,
            'report_date': delivery_item.report_date.strftime('%Y-%m-%d') if delivery_item.report_date else None,
            'rso_no': delivery_item.rso_no,
            'product_name': delivery_item.product_name,
            'quantity': delivery_item.quantity,
            'received_quantity': delivery_item.received_quantity,
            'upload_source': delivery_item.upload_source,
        }
        cleared_count = _clear_delivery_from_inventory_for_rso_records(
            delivery_item.store_id,
            delivery_item.report_date,
            [delivery_item],
        )
        details['inventory_items_cleared'] = cleared_count
        db.session.delete(delivery_item)
        log_audit_event(
            action='admin.delivery.delete',
            entity_type='RsoDelivery',
            entity_id=delivery_id,
            reason='Admin deleted Delivery entry from store/date review.',
            details=details,
        )
        db.session.commit()
        flash('Delivery entry deleted successfully.', category='success')
    except Exception as exc:
        db.session.rollback()
        flash(f'Error deleting Delivery entry: {exc}', category='error')

    return redirect(url_for('admin.delivery', **redirect_params))


@admin.route('/admin/delivery/<int:delivery_id>/edit', methods=['POST'])
@login_required
def edit_delivery_entry(delivery_id):
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    delivery_item = RsoDelivery.query.get_or_404(delivery_id)
    review_store_id = request.form.get('review_store_id', type=int)
    review_date = (request.form.get('review_date') or '').strip()
    redirect_params = {'tab': 'review'}
    if review_store_id:
        redirect_params['review_store_id'] = review_store_id
    if review_date:
        redirect_params['review_date'] = review_date

    try:
        new_quantity = max(0, int(request.form.get('quantity', 0)))
        received_raw = (request.form.get('received_quantity') or '').strip()
        new_received_quantity = max(0, int(received_raw)) if received_raw else None
    except (TypeError, ValueError):
        flash('Please enter valid Delivery quantities.', category='error')
        return redirect(url_for('admin.delivery', **redirect_params))

    try:
        old_values = {
            'quantity': int(delivery_item.quantity or 0),
            'received_quantity': delivery_item.received_quantity,
        }
        delivery_item.quantity = new_quantity
        delivery_item.received_quantity = new_received_quantity
        log_audit_event(
            action='admin.delivery.edit',
            entity_type='RsoDelivery',
            entity_id=delivery_id,
            reason='Admin edited Delivery quantity from store/date review.',
            details={
                'delivery_id': delivery_item.id,
                'store_id': delivery_item.store_id,
                'report_date': delivery_item.report_date.strftime('%Y-%m-%d') if delivery_item.report_date else None,
                'rso_no': delivery_item.rso_no,
                'product_name': delivery_item.product_name,
                'old': old_values,
                'new': {
                    'quantity': delivery_item.quantity,
                    'received_quantity': delivery_item.received_quantity,
                },
            },
        )
        db.session.commit()
        flash('Delivery quantity updated successfully.', category='success')
    except Exception as exc:
        db.session.rollback()
        flash(f'Error updating Delivery entry: {exc}', category='error')

    return redirect(url_for('admin.delivery', **redirect_params))


@admin.route('/admin/delivery/delete-all', methods=['POST'])
@login_required
def delete_all_delivery_entries():
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    review_store_id = request.form.get('review_store_id', type=int)
    review_date_raw = (request.form.get('review_date') or '').strip()
    admin_password = request.form.get('admin_password') or ''
    redirect_params = {'tab': 'review'}
    if review_store_id:
        redirect_params['review_store_id'] = review_store_id
    if review_date_raw:
        redirect_params['review_date'] = review_date_raw

    if not admin_password or not check_password_hash(current_user.password or '', admin_password):
        flash('Admin password is incorrect. Delete All was cancelled.', category='error')
        return redirect(url_for('admin.delivery', **redirect_params))

    try:
        review_date = datetime.strptime(review_date_raw, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        flash('Please select a valid review date before deleting all Delivery entries.', category='error')
        return redirect(url_for('admin.delivery', **redirect_params))

    delivery_items = RsoDelivery.query.filter_by(
        store_id=review_store_id,
        report_date=review_date,
    ).all()
    if not delivery_items:
        flash('No Delivery entries found to delete.', category='info')
        return redirect(url_for('admin.delivery', **redirect_params))

    try:
        deleted_count = len(delivery_items)
        details = {
            'store_id': review_store_id,
            'report_date': review_date.strftime('%Y-%m-%d'),
            'deleted_count': deleted_count,
            'total_qty': sum(int(item.quantity or 0) for item in delivery_items),
            'total_received_qty': sum(int(item.received_quantity if item.received_quantity is not None else item.quantity or 0) for item in delivery_items),
        }
        cleared_count = _clear_delivery_from_inventory_for_rso_records(
            review_store_id,
            review_date,
            delivery_items,
        )
        details['inventory_items_cleared'] = cleared_count
        for item in delivery_items:
            db.session.delete(item)
        log_audit_event(
            action='admin.delivery.delete_all',
            entity_type='Store',
            entity_id=review_store_id,
            reason='Admin deleted all Delivery entries from store/date review.',
            details=details,
        )
        db.session.commit()
        flash(f'Deleted {deleted_count} Delivery entries for the selected store/date.', category='success')
    except Exception as exc:
        db.session.rollback()
        flash(f'Error deleting Delivery entries: {exc}', category='error')

    return redirect(url_for('admin.delivery', **redirect_params))


@admin.route('/admin/maintenance-mode', methods=['POST'])
@login_required
def toggle_maintenance_mode():
    if current_user.role not in ('Superadmin', 'Admin'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    try:
        mode = MaintenanceMode.query.first()
        if not mode:
            mode = MaintenanceMode(is_enabled=False)
            db.session.add(mode)
        mode.is_enabled = not bool(mode.is_enabled)
        mode.message = (request.form.get('message') or '').strip() or 'We are currently improving the system. Please check back shortly.'
        mode.updated_by = current_user.id
        log_audit_event(
            action='system.maintenance.toggle',
            entity_type='MaintenanceMode',
            entity_id=mode.id or 'global',
            reason='Admin changed system maintenance mode.',
            details={'is_enabled': mode.is_enabled, 'message': mode.message},
        )
        db.session.commit()
        flash(f'Maintenance Mode {"enabled" if mode.is_enabled else "disabled"}.', category='success')
    except Exception as exc:
        db.session.rollback()
        flash(f'Unable to change Maintenance Mode: {str(exc)}', category='error')
    return redirect(request.referrer or url_for('admin.dashboard'))


@admin.route('/admin/dashboard')
@login_required
def dashboard():
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager', 'Auditor', 'Area Manager', 'Operations Manager'):
        flash('Access denied. Only Admins, Superadmins, General Managers, and Auditors can access this page.', category='error')
        return redirect(url_for('views.home'))

    #redirect Admin Accounts to the new v2 dashboard
    if current_user.role in ('Superadmin', 'Admin', 'Operations Manager', 'Auditor'):
        return redirect(url_for('views.v2_main'))

    month_arg = request.args.get('month')
    year_arg = request.args.get('year')
    start_date_arg = request.args.get('start_date')
    end_date_arg = request.args.get('end_date')

    def _parse_iso_date(value):
        if not value:
            return None
        try:
            return datetime.strptime(value, '%Y-%m-%d').date()
        except (TypeError, ValueError):
            return None

    parsed_start_date = _parse_iso_date(start_date_arg)
    parsed_end_date = _parse_iso_date(end_date_arg)

    from .views import _get_dashboard_effective_today
    today = _get_dashboard_effective_today()

    if parsed_start_date or parsed_end_date:
        start_date = parsed_start_date or parsed_end_date
        end_date = parsed_end_date or parsed_start_date
        if start_date > end_date:
            start_date, end_date = end_date, start_date
        year_int = int(start_date.year)
        month_int = int(start_date.month)
    else:
        # Default dashboard filter: first day of effective month up to effective today (10 PM cutoff).
        start_date = today.replace(day=1)
        end_date = today
        year_int = int(start_date.year)
        month_int = int(start_date.month)

    current_month = f'{month_int:02d}'
    current_year = str(year_int)

    from .views import (
        _aggregate_targets_by_day,
        _apply_pos_qty_from_pos_categories,
        _apply_store_scope_filter,
        _build_cluster_manager_summary,
        _build_discount_performance,
        _build_wastage_performance,
        _build_ytd_overview,
        _classify_store_status,
        _format_header_date,
        _get_store_scope_from_request,
    )
    from types import SimpleNamespace

    clusters = Cluster.query.order_by(Cluster.name.asc()).all()
    all_stores = Store.query.all()
    store_scope = _get_store_scope_from_request(request)
    stores = _apply_store_scope_filter(all_stores, request)
    dashboard_store_ids = [int(store.id) for store in stores]
    stores_by_cluster = {}
    store_to_cluster = {}
    for store in stores:
        if store.cluster_id:
            stores_by_cluster.setdefault(store.cluster_id, []).append(store)
            store_to_cluster[store.id] = store.cluster_id

    reports = DailyReport.query.filter(
        DailyReport.store_id.in_(dashboard_store_ids),
        DailyReport.report_date >= start_date,
        DailyReport.report_date <= end_date,
        DailyReport.status == 'Approved',
    ).all()
    _apply_pos_qty_from_pos_categories(reports)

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
        missing_dates = sorted(missing_dates)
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

    invensync_dates_by_store = {}
    if dashboard_store_ids:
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

    def _build_missing_tool_rows(date_map):
        rows = []
        for store in sorted(stores, key=lambda item: (item.name or '').lower()):
            available_dates = date_map.get(int(store.id), set())
            missing_dates = [expected_date for expected_date in expected_dates if expected_date not in available_dates]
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
    daily_report_store_count = dashboard_store_count - len(daily_report_missing_rows)
    invensync_store_count = dashboard_store_count - len(invensync_missing_rows)
    oracle_store_count = (
        db.session.query(StoreProductBuffer.store_id)
        .filter(StoreProductBuffer.store_id.in_(dashboard_store_ids))
        .distinct()
        .count()
        if dashboard_store_ids else 0
    )
    from .views import _build_icount_tool_tracker
    icount_tool_tracker = _build_icount_tool_tracker(stores, start_date, end_date, today=today)

    targets = StoreTarget.query.filter(
        StoreTarget.store_id.in_(dashboard_store_ids),
        StoreTarget.target_date >= start_date,
        StoreTarget.target_date <= end_date
    ).all()

    # Daily trend data for the selected range (consolidated across clusters).
    daily_targets = _aggregate_targets_by_day(targets)
    daily_sales_map = {}
    sbase_store_ids = {int(s.id) for s in stores if bool(getattr(s, 'is_one_year_already', False))}
    daily_sbase_sales_map = {}
    for report in reports:
        date_key = report.report_date.strftime('%Y-%m-%d')
        report_net_sales = float(report.pos_net_sales or 0) + float(report.ci_regular_net_sales or 0)
        daily_sales_map[date_key] = float(daily_sales_map.get(date_key, 0.0) or 0.0) + report_net_sales
        if int(report.store_id) in sbase_store_ids:
            daily_sbase_sales_map[date_key] = float(daily_sbase_sales_map.get(date_key, 0.0) or 0.0) + report_net_sales

    acc_daily_targets = {}
    acc_daily_sales = {}
    mtd_metrics_by_day = {}
    sales_data = []
    sbase_sales_data = []
    target_data = []
    last_year_data = []
    labels = []
    running_sales = 0.0
    running_target = 0.0
    running_ly = 0.0
    running_gbi = 0.0
    cursor = start_date
    while cursor <= end_date:
        date_key = cursor.strftime('%Y-%m-%d')
        day_sales = float(daily_sales_map.get(date_key, 0.0) or 0.0)
        day_sbase_sales = float(daily_sbase_sales_map.get(date_key, 0.0) or 0.0)
        day_target = float(daily_targets.get(date_key, {}).get('target_net', 0.0) or 0.0)
        day_ly = float(daily_targets.get(date_key, {}).get('last_year_net', 0.0) or 0.0)
        day_gbi = float(daily_targets.get(date_key, {}).get('gbi_target', 0.0) or 0.0)

        running_sales += day_sales
        running_target += day_target
        running_ly += day_ly
        running_gbi += day_gbi

        sales_data.append(day_sales)
        sbase_sales_data.append(day_sbase_sales)
        target_data.append(day_target)
        last_year_data.append(day_ly)
        labels.append(cursor.strftime('%b %d'))

        acc_daily_sales[date_key] = {'net_sales': running_sales}
        acc_daily_targets[date_key] = {
            'target_net': running_target,
            'last_year_net': running_ly,
            'gbi_target': running_gbi,
        }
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
        reports,
        start_date,
        end_date,
        store_lookup={int(store.id): store.name for store in stores},
    )
    discount_performance = _build_discount_performance(reports, start_date, end_date)
    ytd_overview = _build_ytd_overview(
        end_date,
        store_ids=[int(store.id) for store in stores],
    )
    summary.setdefault('overview', {}).update(ytd_overview)
    top_products = _build_top_products_from_reports(reports)
    top_products_total_units = sum(item['units'] for item in top_products)

    # Product mix toggles, but grouped per cluster.
    cluster_product_mix_map = {
        cluster.id: {
            'store_id': cluster.id,
            'store_name': cluster.name,
            'segments': [],
            'products_map': {},
            'products': [],
            'total_units': 0,
        }
        for cluster in clusters
    }
    cluster_pos_sold_map = {
        cluster.id: {
            'store_id': cluster.id,
            'store_name': cluster.name,
            'products_map': {},
            'products': [],
            'total_units': 0,
        }
        for cluster in clusters
    }
    category_totals_by_cluster = {}
    palette = [
        '#6366f1', '#10b981', '#f59e0b', '#e11d48', '#0ea5e9',
        '#14b8a6', '#84cc16', '#f97316', '#8b5cf6', '#64748b',
    ]

    category_cache = {}
    alias_lookup = _get_product_alias_lookup()

    report_ids = [int(report.id) for report in reports if getattr(report, 'id', None)]
    if report_ids:
        pos_rows = (
            db.session.query(
                DailyReport.store_id,
                PosSold.product_name,
                func.sum(PosSold.quantity).label('total_qty'),
                func.sum(PosSold.net_sales).label('total_net_sales'),
            )
            .join(DailyReport, DailyReport.id == PosSold.daily_report_id)
            .filter(PosSold.daily_report_id.in_(report_ids))
            .group_by(DailyReport.store_id, PosSold.product_name)
            .all()
        )

        for store_id, product_name, total_qty, total_net_sales in pos_rows:
            cluster_id = store_to_cluster.get(int(store_id))
            if not cluster_id or cluster_id not in cluster_pos_sold_map:
                continue
            qty = int(total_qty or 0)
            if qty <= 0:
                continue
            clean_name = (product_name or '').strip() or 'Unnamed Product'
            if _is_grand_total_product_name(clean_name):
                continue
            canonical_name = alias_lookup.get(_normalize_product_text(clean_name), clean_name)
            resolved_category = _resolve_category_fast(canonical_name, category_cache)
            product_key = f"{_normalize_product_text(canonical_name)}|{_normalize_product_text(resolved_category)}"
            net_sales_value = float(total_net_sales or 0.0)

            category_totals = category_totals_by_cluster.setdefault(cluster_id, {})
            category_totals[resolved_category] = int(category_totals.get(resolved_category, 0) or 0) + qty

            mix_product_bucket = cluster_product_mix_map[cluster_id]['products_map']
            mix_existing = mix_product_bucket.get(product_key) or {
                'name': canonical_name,
                'qty': 0,
                'net_sales': 0.0,
                'category': resolved_category,
            }
            mix_existing['qty'] = int(mix_existing.get('qty', 0) or 0) + qty
            mix_existing['net_sales'] = float(mix_existing.get('net_sales', 0.0) or 0.0) + net_sales_value
            if not mix_existing.get('category'):
                mix_existing['category'] = resolved_category
            mix_product_bucket[product_key] = mix_existing

            product_bucket = cluster_pos_sold_map[cluster_id]['products_map']
            existing = product_bucket.get(product_key) or {
                'name': canonical_name,
                'qty': 0,
                'net_sales': 0.0,
                'category': resolved_category,
            }
            existing['qty'] = int(existing.get('qty', 0) or 0) + qty
            existing['net_sales'] = float(existing.get('net_sales', 0.0) or 0.0) + net_sales_value
            if not existing.get('category'):
                existing['category'] = resolved_category
            product_bucket[product_key] = existing

    cluster_product_mix = []
    for cluster_id, item in cluster_product_mix_map.items():
        category_totals = category_totals_by_cluster.get(cluster_id, {})
        sorted_categories = sorted(
            category_totals.items(),
            key=lambda row: (-int(row[1] or 0), (row[0] or '').lower())
        )
        item['segments'] = [
            {
                'label': category_name,
                'value': int(category_value or 0),
                'color': palette[idx % len(palette)],
            }
            for idx, (category_name, category_value) in enumerate(sorted_categories)
        ]
        item['products'] = sorted(
            [
                {
                    'name': (payload or {}).get('name') or 'Unnamed Product',
                    'qty': int((payload or {}).get('qty', 0) or 0),
                    'net_sales': float((payload or {}).get('net_sales', 0.0) or 0.0),
                    'category': ((payload or {}).get('category') or 'Uncategorized'),
                }
                for payload in item['products_map'].values()
                if int((payload or {}).get('qty', 0) or 0) > 0
            ],
            key=lambda product: (-int(product.get('qty', 0) or 0), (product.get('name') or '').lower())
        )
        item['total_units'] = sum(int(product.get('qty', 0) or 0) for product in item['products'])
        cluster_product_mix.append({
            'store_id': item['store_id'],
            'store_name': item['store_name'],
            'segments': item['segments'],
            'products': item['products'],
            'total_units': item['total_units'],
        })
    cluster_product_mix = sorted(cluster_product_mix, key=lambda item: (item.get('store_name') or '').lower())

    cluster_pos_sold_products = []
    for item in cluster_pos_sold_map.values():
        product_rows = [
            {
                'name': (payload or {}).get('name') or 'Unnamed Product',
                'qty': int((payload or {}).get('qty', 0) or 0),
                'net_sales': float((payload or {}).get('net_sales', 0.0) or 0.0),
                'category': ((payload or {}).get('category') or 'Uncategorized'),
            }
            for _, payload in item['products_map'].items()
            if int((payload or {}).get('qty', 0) or 0) > 0
        ]
        product_rows = sorted(
            product_rows,
            key=lambda product: (-int(product.get('qty', 0) or 0), (product.get('name') or '').lower())
        )
        cluster_pos_sold_products.append({
            'store_id': item['store_id'],
            'store_name': item['store_name'],
            'products': product_rows,
            'total_units': sum(int(product.get('qty', 0) or 0) for product in product_rows),
        })
    cluster_pos_sold_products = sorted(cluster_pos_sold_products, key=lambda item: (item.get('store_name') or '').lower())

    # Per-cluster performance (reusing existing template keys).
    cluster_performance_data = []
    per_store_performance_data = []
    range_days = max((end_date - start_date).days + 1, 1)
    targets_by_store = {}
    for target in targets:
        targets_by_store.setdefault(target.store_id, []).append(target)
    reports_by_store = {}
    for report in reports:
        reports_by_store.setdefault(report.store_id, []).append(report)

    for cluster in clusters:
        cluster_stores = stores_by_cluster.get(cluster.id, [])
        cluster_store_ids = [store.id for store in cluster_stores]
        if not cluster_store_ids:
            continue
        cluster_reports = []
        cluster_targets = []
        for store in sorted(cluster_stores, key=lambda s: (s.name or '').lower()):
            s_reports = reports_by_store.get(store.id, [])
            s_targets = targets_by_store.get(store.id, [])
            cluster_reports.extend(s_reports)
            cluster_targets.extend(s_targets)

            s_act = sum(float(r.pos_net_sales or 0) + float(r.ci_regular_net_sales or 0) for r in s_reports)
            s_ads = s_act / range_days if range_days > 0 else 0
            s_ly = sum(float(t.last_year_net or 0) for t in s_targets)
            s_tgt = sum(float(t.target_net or 0) for t in s_targets)
            s_ar = (((s_act / s_tgt) - 1.0) * 100) if s_tgt > 0 else 0.0
            s_gr = ((s_act / s_ly) - 1.0) if s_ly > 0 else None
            s_status = _classify_store_status(s_ar, s_gr)
            per_store_performance_data.append({
                'store_id': int(store.id),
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

        mtd_sales = sum(float(r.pos_net_sales or 0) + float(r.ci_regular_net_sales or 0) for r in cluster_reports)
        ads = mtd_sales / range_days if range_days > 0 else 0
        cluster_ly_mtd = sum(float(t.last_year_net or 0) for t in cluster_targets)
        cluster_target_mtd = sum(float(t.target_net or 0) for t in cluster_targets)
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

    cluster_performance_data = sorted(cluster_performance_data, key=lambda item: (item.get('store_name') or '').lower())

    top_stores_ads = []
    sorted_by_ads = sorted(cluster_performance_data, key=lambda item: float(item.get('ads', 0) or 0), reverse=True)[:3]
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
    sorted_by_ar = sorted(cluster_performance_data, key=lambda item: float(item.get('ar_tgt_percent', 0) or 0), reverse=True)[:3]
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

    severity_order = {'ICU Critical': 0, 'Critical': 1, 'Recovery': 2, 'Good': 3, 'Excellent': 4}
    status_meta = {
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

    icu_candidates = [item for item in cluster_performance_data if item.get('status') == 'ICU Critical']
    icu_candidates = sorted(
        icu_candidates,
        key=lambda item: (
            severity_order.get(item.get('status', 'Excellent'), 99),
            float(item.get('ar_tgt_percent', 0) or 0),
        )
    )[:3]

    icu_stores = []
    for item in icu_candidates:
        status = item.get('status', 'Recovery')
        meta = status_meta.get(status, status_meta['Recovery'])
        ar_percent = float(item.get('ar_tgt_percent', 0) or 0)
        attainment_percent = max(0.0, ar_percent + 100.0)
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

    return render_template(
        'cluster_manager/cluster_dashboard.html',
        user=current_user,
        layout_template='admin_base.html',
        cluster=SimpleNamespace(name='All Clusters'),
        team_name=f'CFI {store_scope.capitalize()} Dashboard',
        dashboard_action_endpoint='admin.dashboard',
        entity_label='Cluster',
        entity_label_plural='Clusters',
        sales_data=sales_data,
        sbase_sales_data=sbase_sales_data,
        target_data=target_data,
        last_year_data=last_year_data,
        labels=labels,
        current_month=current_month,
        current_year=current_year,
        current_date=datetime.today().date(),
        selected_start_date=start_date.strftime('%Y-%m-%d'),
        selected_end_date=end_date.strftime('%Y-%m-%d'),
        selected_start_date_display=_format_header_date(start_date),
        selected_end_date_display=_format_header_date(end_date),
        store_performance_data=cluster_performance_data,
        top_stores_ads=top_stores_ads,
        top_attainment_ar=top_attainment_ar,
        mtd_metrics_by_day=mtd_metrics_by_day,
        summary=summary,
        top_products=top_products,
        top_products_total_units=top_products_total_units,
        store_product_mix=cluster_product_mix,
        pos_sold_products_by_store=cluster_pos_sold_products,
        icu_stores=icu_stores,
        wastage_performance=wastage_performance,
        discount_performance=discount_performance,
        store_scope=store_scope,
        icount_tool_tracker=icount_tool_tracker,
    )


@admin.route('/api/admin-dashboard-data')
@login_required
def api_admin_dashboard_data(scope_cluster_ids=None, cluster_name_label='All Clusters', team_name_label=None):
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager', 'Auditor', 'Area Manager', 'Operations Manager'):
        return jsonify({'error': 'Access denied'}), 403

    from .views import (
        _aggregate_targets_by_day,
        _apply_pos_qty_from_pos_categories,
        _apply_store_scope_filter,
        _build_cluster_manager_summary,
        _build_discount_performance,
        _build_wastage_performance,
        _build_ytd_overview,
        _classify_store_status,
        _format_header_date,
        _get_store_scope_from_request,
        _parse_iso_date,
        _get_team_name,
        _coalesce_numeric_fields_for_reports,
        _apply_taf_wastage_amounts,
        _build_top_products_from_reports,
        _build_store_product_mix_from_reports,
        _build_pos_sold_products_by_store,
        _get_dashboard_effective_today,
    )
    from types import SimpleNamespace
    from sqlalchemy import func

    month_arg = request.args.get('month')
    year_arg = request.args.get('year')
    start_date_arg = request.args.get('start_date')
    end_date_arg = request.args.get('end_date')

    parsed_start_date = _parse_iso_date(start_date_arg)
    parsed_end_date = _parse_iso_date(end_date_arg)
    today = _get_dashboard_effective_today()

    if parsed_start_date or parsed_end_date:
        start_date = parsed_start_date or parsed_end_date
        end_date = parsed_end_date or parsed_start_date
        if start_date > end_date:
            start_date, end_date = end_date, start_date
        year_int = int(start_date.year)
        month_int = int(start_date.month)
    else:
        start_date = today.replace(day=1)
        end_date = today
        year_int = int(start_date.year)
        month_int = int(start_date.month)

    current_month = f'{month_int:02d}'
    current_year = str(year_int)

    if scope_cluster_ids:
        clusters = Cluster.query.filter(Cluster.id.in_(scope_cluster_ids)).order_by(Cluster.name.asc()).all()
        all_stores = Store.query.filter(Store.cluster_id.in_(scope_cluster_ids)).all()
    else:
        clusters = Cluster.query.order_by(Cluster.name.asc()).all()
        all_stores = Store.query.all()
    store_scope = _get_store_scope_from_request(request)
    stores = _apply_store_scope_filter(all_stores, request)
    dashboard_store_ids = [int(store.id) for store in stores]
    stores_by_cluster = {}
    store_to_cluster = {}
    for store in stores:
        if store.cluster_id:
            stores_by_cluster.setdefault(store.cluster_id, []).append(store)
            store_to_cluster[store.id] = store.cluster_id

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
        missing_dates = sorted(missing_dates)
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

    invensync_dates_by_store = {}
    if dashboard_store_ids:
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

    def _build_missing_tool_rows(date_map):
        rows = []
        for store in sorted(stores, key=lambda item: (item.name or '').lower()):
            available_dates = date_map.get(int(store.id), set())
            missing_dates = [expected_date for expected_date in expected_dates if expected_date not in available_dates]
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
    daily_report_store_count = dashboard_store_count - len(daily_report_missing_rows)
    invensync_store_count = dashboard_store_count - len(invensync_missing_rows)
    oracle_store_count = (
        db.session.query(StoreProductBuffer.store_id)
        .filter(StoreProductBuffer.store_id.in_(dashboard_store_ids))
        .distinct()
        .count()
        if dashboard_store_ids else 0
    )
    from .views import _build_icount_tool_tracker
    icount_tool_tracker = _build_icount_tool_tracker(stores, start_date, end_date, today=today)

    targets = StoreTarget.query.filter(
        StoreTarget.store_id.in_(dashboard_store_ids),
        StoreTarget.target_date >= start_date,
        StoreTarget.target_date <= end_date
    ).all()

    daily_targets = _aggregate_targets_by_day(targets)
    daily_sales_map = {}
    sbase_store_ids = {int(s.id) for s in stores if bool(getattr(s, 'is_one_year_already', False))}
    daily_sbase_sales_map = {}
    for report in reports:
        date_key = report.report_date.strftime('%Y-%m-%d')
        report_net_sales = float(report.pos_net_sales or 0) + float(report.ci_regular_net_sales or 0)
        daily_sales_map[date_key] = float(daily_sales_map.get(date_key, 0.0) or 0.0) + report_net_sales
        if int(report.store_id) in sbase_store_ids:
            daily_sbase_sales_map[date_key] = float(daily_sbase_sales_map.get(date_key, 0.0) or 0.0) + report_net_sales

    sales_data = []
    sbase_sales_data = []
    target_data = []
    last_year_data = []
    labels = []
    mtd_metrics_by_day = {}
    running_sales = 0.0
    running_target = 0.0
    running_ly = 0.0
    running_gbi = 0.0
    cursor = start_date
    while cursor <= end_date:
        date_key = cursor.strftime('%Y-%m-%d')
        day_sales = float(daily_sales_map.get(date_key, 0.0) or 0.0)
        day_sbase_sales = float(daily_sbase_sales_map.get(date_key, 0.0) or 0.0)
        day_target = float(daily_targets.get(date_key, {}).get('target_net', 0.0) or 0.0)
        day_ly = float(daily_targets.get(date_key, {}).get('last_year_net', 0.0) or 0.0)
        day_gbi = float(daily_targets.get(date_key, {}).get('gbi_target', 0.0) or 0.0)

        running_sales += day_sales
        running_target += day_target
        running_ly += day_ly
        running_gbi += day_gbi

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
    ytd_overview = _build_ytd_overview(end_date, store_ids=[int(store.id) for store in stores])
    summary.setdefault('overview', {}).update(ytd_overview)
    top_products = _build_top_products_from_reports(reports)
    top_products_total_units = sum(item['units'] for item in top_products)

    cluster_product_mix_map = {
        cluster.id: {
            'store_id': cluster.id,
            'store_name': cluster.name,
            'segments': [],
            'products_map': {},
            'products': [],
            'total_units': 0,
        }
        for cluster in clusters
    }
    cluster_pos_sold_map = {
        cluster.id: {
            'store_id': cluster.id,
            'store_name': cluster.name,
            'products_map': {},
            'products': [],
            'total_units': 0,
        }
        for cluster in clusters
    }
    category_totals_by_cluster = {}
    palette = [
        '#6366f1', '#10b981', '#f59e0b', '#e11d48', '#0ea5e9',
        '#14b8a6', '#84cc16', '#f97316', '#8b5cf6', '#64748b',
    ]
    category_cache = {}
    alias_lookup = _get_product_alias_lookup()

    report_ids = [int(report.id) for report in reports if getattr(report, 'id', None)]
    if report_ids:
        pos_rows = (
            db.session.query(
                DailyReport.store_id,
                PosSold.product_name,
                func.sum(PosSold.quantity).label('total_qty'),
                func.sum(PosSold.net_sales).label('total_net_sales'),
            )
            .join(DailyReport, DailyReport.id == PosSold.daily_report_id)
            .filter(PosSold.daily_report_id.in_(report_ids))
            .group_by(DailyReport.store_id, PosSold.product_name)
            .all()
        )

        for store_id, product_name, total_qty, total_net_sales in pos_rows:
            cluster_id = store_to_cluster.get(int(store_id))
            if not cluster_id or cluster_id not in cluster_pos_sold_map:
                continue
            qty = int(total_qty or 0)
            if qty <= 0:
                continue
            clean_name = (product_name or '').strip() or 'Unnamed Product'
            if _is_grand_total_product_name(clean_name):
                continue
            canonical_name = alias_lookup.get(_normalize_product_text(clean_name), clean_name)
            resolved_category = _resolve_category_fast(canonical_name, category_cache)
            product_key = f"{_normalize_product_text(canonical_name)}|{_normalize_product_text(resolved_category)}"
            net_sales_value = float(total_net_sales or 0.0)

            category_totals = category_totals_by_cluster.setdefault(cluster_id, {})
            category_totals[resolved_category] = int(category_totals.get(resolved_category, 0) or 0) + qty

            mix_product_bucket = cluster_product_mix_map[cluster_id]['products_map']
            mix_existing = mix_product_bucket.get(product_key) or {
                'name': canonical_name,
                'qty': 0,
                'net_sales': 0.0,
                'category': resolved_category,
            }
            mix_existing['qty'] = int(mix_existing.get('qty', 0) or 0) + qty
            mix_existing['net_sales'] = float(mix_existing.get('net_sales', 0.0) or 0.0) + net_sales_value
            if not mix_existing.get('category'):
                mix_existing['category'] = resolved_category
            mix_product_bucket[product_key] = mix_existing

            product_bucket = cluster_pos_sold_map[cluster_id]['products_map']
            existing = product_bucket.get(product_key) or {
                'name': canonical_name,
                'qty': 0,
                'net_sales': 0.0,
                'category': resolved_category,
            }
            existing['qty'] = int(existing.get('qty', 0) or 0) + qty
            existing['net_sales'] = float(existing.get('net_sales', 0.0) or 0.0) + net_sales_value
            if not existing.get('category'):
                existing['category'] = resolved_category
            product_bucket[product_key] = existing

    cluster_product_mix = []
    for cid, item in cluster_product_mix_map.items():
        ct = category_totals_by_cluster.get(cid, {})
        sorted_categories = sorted(ct.items(), key=lambda row: (-int(row[1] or 0), (row[0] or '').lower()))
        item['segments'] = [
            {'label': cn, 'value': int(cv or 0), 'color': palette[idx % len(palette)]}
            for idx, (cn, cv) in enumerate(sorted_categories)
        ]
        item['products'] = sorted(
            [
                {
                    'name': (p or {}).get('name') or 'Unnamed Product',
                    'qty': int((p or {}).get('qty', 0) or 0),
                    'net_sales': float((p or {}).get('net_sales', 0.0) or 0.0),
                    'category': ((p or {}).get('category') or 'Uncategorized'),
                }
                for p in item['products_map'].values()
                if int((p or {}).get('qty', 0) or 0) > 0
            ],
            key=lambda product: (-int(product.get('qty', 0) or 0), (product.get('name') or '').lower())
        )
        item['total_units'] = sum(int(p.get('qty', 0) or 0) for p in item['products'])
        cluster_product_mix.append({
            'store_id': item['store_id'],
            'store_name': item['store_name'],
            'segments': item['segments'],
            'products': item['products'],
            'total_units': item['total_units'],
        })
    cluster_product_mix = sorted(cluster_product_mix, key=lambda item: (item.get('store_name') or '').lower())

    cluster_pos_sold_products = []
    for item in cluster_pos_sold_map.values():
        product_rows = [
            {
                'name': (p or {}).get('name') or 'Unnamed Product',
                'qty': int((p or {}).get('qty', 0) or 0),
                'net_sales': float((p or {}).get('net_sales', 0.0) or 0.0),
                'category': ((p or {}).get('category') or 'Uncategorized'),
            }
            for _, p in item['products_map'].items()
            if int((p or {}).get('qty', 0) or 0) > 0
        ]
        product_rows = sorted(product_rows, key=lambda p: (-int(p.get('qty', 0) or 0), (p.get('name') or '').lower()))
        cluster_pos_sold_products.append({
            'store_id': item['store_id'],
            'store_name': item['store_name'],
            'products': product_rows,
            'total_units': sum(int(p.get('qty', 0) or 0) for p in product_rows),
        })
    cluster_pos_sold_products = sorted(cluster_pos_sold_products, key=lambda i: (i.get('store_name') or '').lower())

    cluster_performance_data = []
    per_store_performance_data = []
    range_days = max((end_date - start_date).days + 1, 1)
    targets_by_store = {}
    for target in targets:
        targets_by_store.setdefault(target.store_id, []).append(target)
    reports_by_store = {}
    for report in reports:
        reports_by_store.setdefault(report.store_id, []).append(report)

    for cluster in clusters:
        cluster_stores = stores_by_cluster.get(cluster.id, [])
        cluster_store_ids = [store.id for store in cluster_stores]
        if not cluster_store_ids:
            continue
        cluster_reports = []
        cluster_targets = []
        for store in sorted(cluster_stores, key=lambda s: (s.name or '').lower()):
            s_reports = reports_by_store.get(store.id, [])
            s_targets = targets_by_store.get(store.id, [])
            cluster_reports.extend(s_reports)
            cluster_targets.extend(s_targets)

            s_act = sum(float(r.pos_net_sales or 0) + float(r.ci_regular_net_sales or 0) for r in s_reports)
            s_ads = s_act / range_days if range_days > 0 else 0
            s_ly = sum(float(t.last_year_net or 0) for t in s_targets)
            s_tgt = sum(float(t.target_net or 0) for t in s_targets)
            s_ar = (((s_act / s_tgt) - 1.0) * 100) if s_tgt > 0 else 0.0
            s_gr = ((s_act / s_ly) - 1.0) if s_ly > 0 else None
            s_status = _classify_store_status(s_ar, s_gr)
            per_store_performance_data.append({
                'store_id': int(store.id),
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

        mtd_sales = sum(float(r.pos_net_sales or 0) + float(r.ci_regular_net_sales or 0) for r in cluster_reports)
        ads = mtd_sales / range_days if range_days > 0 else 0
        cluster_ly_mtd = sum(float(t.last_year_net or 0) for t in cluster_targets)
        cluster_target_mtd = sum(float(t.target_net or 0) for t in cluster_targets)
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

    cluster_performance_data = sorted(cluster_performance_data, key=lambda i: (i.get('store_name') or '').lower())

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

    severity_order = {'ICU Critical': 0, 'Critical': 1, 'Recovery': 2, 'Good': 3, 'Excellent': 4}
    status_meta = {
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

    icu_candidates = [item for item in cluster_performance_data if item.get('status') == 'ICU Critical']
    icu_candidates = sorted(
        icu_candidates,
        key=lambda item: (
            severity_order.get(item.get('status', 'Excellent'), 99),
            float(item.get('ar_tgt_percent', 0) or 0),
        )
    )[:3]

    icu_stores = []
    for item in icu_candidates:
        status = item.get('status', 'Recovery')
        meta = status_meta.get(status, status_meta['Recovery'])
        ar_percent = float(item.get('ar_tgt_percent', 0) or 0)
        attainment_percent = max(0.0, ar_percent + 100.0)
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


@admin.route('/admin/area-manager-dashboard')
@login_required
def area_manager_dashboard():
    if current_user.role != 'Area Manager':
        flash('Access denied. Only Area Managers can access this page.', category='error')
        return redirect(url_for('views.home'))

    from .views import _format_header_date, _get_store_scope_from_request, _get_dashboard_effective_today
    from types import SimpleNamespace

    month_arg = request.args.get('month')
    year_arg = request.args.get('year')
    start_date_arg = request.args.get('start_date')
    end_date_arg = request.args.get('end_date')

    def _parse_iso_date(value):
        if not value:
            return None
        try:
            return datetime.strptime(value, '%Y-%m-%d').date()
        except (TypeError, ValueError):
            return None

    parsed_start_date = _parse_iso_date(start_date_arg)
    parsed_end_date = _parse_iso_date(end_date_arg)
    today = _get_dashboard_effective_today()

    if parsed_start_date or parsed_end_date:
        start_date = parsed_start_date or parsed_end_date
        end_date = parsed_end_date or parsed_start_date
        if start_date > end_date:
            start_date, end_date = end_date, start_date
    else:
        start_date = today.replace(day=1)
        end_date = today

    assigned_clusters = current_user.assigned_clusters or []
    if not assigned_clusters:
        flash(
            'No clusters are assigned to your account yet. Please contact your administrator.',
            category='warning',
        )

    return render_template(
        'cluster_manager/cluster_dashboard.html',
        user=current_user,
        layout_template='admin_base.html',
        cluster=SimpleNamespace(name='Assigned Clusters'),
        entity_label='Cluster',
        entity_label_plural='Clusters',
        dashboard_action_endpoint='admin.area_manager_dashboard',
        dashboard_api_endpoint='admin.api_area_manager_dashboard_data',
        selected_start_date=start_date.strftime('%Y-%m-%d'),
        selected_end_date=end_date.strftime('%Y-%m-%d'),
        selected_start_date_display=_format_header_date(start_date),
        selected_end_date_display=_format_header_date(end_date),
        store_scope=_get_store_scope_from_request(request),
        team_name=f'{(current_user.full_name or current_user.username or "Area Manager").split()[0]} Area Dashboard',
    )


@admin.route('/api/area-manager-dashboard-data')
@login_required
def api_area_manager_dashboard_data():
    if current_user.role != 'Area Manager':
        return jsonify({'error': 'Access denied'}), 403

    assigned_clusters = current_user.assigned_clusters or []
    cluster_ids = [int(cluster.id) for cluster in assigned_clusters]
    if not cluster_ids:
        return jsonify({'error': 'No clusters are assigned to your account.'}), 403

    return api_admin_dashboard_data(
        scope_cluster_ids=cluster_ids,
        cluster_name_label='Assigned Clusters',
        team_name_label=f'{(current_user.full_name or current_user.username or "Area Manager").split()[0]} Area Dashboard',
    )


@admin.route('admin/users')
@login_required
def users():
    if not _can_manage_users():
        flash('Access denied. Only Admin or Superadmin can access this page.', category='error')
        return redirect(url_for('views.home'))
    
    #redirect Admin Accounts to the new v2 of the inv_sync
    q = (request.args.get('q') or '').strip()
    params = {'m': 'users'}
    if q:
        params['q'] = q
    return redirect(url_for('views.v2_main', **params))
    
    
    from .views import _apply_store_scope_filter

    q = (request.args.get('q') or '').strip()
    user_query = User.query
    if q:
        pattern = f'%{q}%'
        user_query = user_query.filter(
            or_(
                User.full_name.ilike(pattern),
                User.username.ilike(pattern),
                User.email.ilike(pattern),
                User.role.ilike(pattern),
            )
        )

    users = user_query.order_by(User.date_added.desc(), User.id.desc()).all()
    stores = _apply_store_scope_filter(Store.query.order_by(Store.name.asc()).all(), request)
    clusters = Cluster.query.order_by(Cluster.name.asc()).all()
    return render_template('admin/users.html', user=current_user, users=users, stores=stores, clusters=clusters, search_query=q)


@admin.route('/admin/audit-logs')
@login_required
def audit_logs():
    if current_user.role not in ('Superadmin', 'Admin'):
        flash('Access denied. Only Admin or Superadmin can access audit logs.', category='error')
        return redirect(url_for('views.home'))

    page = request.args.get('page', 1, type=int)
    per_page = 50

    total_count = AuditLog.query.count()
    total_pages = math.ceil(total_count / per_page) if total_count > 0 else 1
    page = max(1, min(page, total_pages))
    offset = (page - 1) * per_page

    logs = AuditLog.query.order_by(AuditLog.id.desc()).offset(offset).limit(per_page).all()
    tampered_ids = verify_audit_chain()

    all_tampered = set(AuditLog.query.filter(AuditLog.id.in_(tampered_ids)).all())
    stats = {
        'total': total_count,
        'tampered': len(all_tampered),
        'verified': total_count - len(all_tampered),
    }

    return render_template(
        'admin/audit_logs.html',
        user=current_user,
        logs=logs,
        tampered_ids=tampered_ids,
        stats=stats,
        pagination={'page': page, 'per_page': per_page, 'total_pages': total_pages, 'total_rows': total_count},
    )


@admin.route('/admin/settings')
@login_required
def settings():
    if not _can_manage_users():
        flash('Access denied.', category='error')
        return redirect(url_for('admin.dashboard'))

    pos_sold_count = PosSold.query.count() + PosSoldStaging.query.count() + PosSoldDraft.query.count()
    counts = {
        'rso': RsoDelivery.query.count() + RsoDeliveryDraft.query.count(),
        'pos_sold': pos_sold_count,
        'daily_sales': DailyReport.query.count() + pos_sold_count,
        'invensync': DailyEndingInventory.query.count() + DailyEndingInventoryItem.query.count(),
        'transfers': TafTransfer.query.count() + TafTransferItem.query.count(),
        'targets': StoreTarget.query.count(),
    }
    counts['all_operational'] = (
        counts['rso']
        + counts['daily_sales']
        + counts['invensync']
        + counts['transfers']
        + counts['targets']
    )
    return render_template(
        'admin/settings.html',
        user=current_user,
        clear_options=_CLEAR_DATA_OPTIONS,
        counts=counts,
    )


@admin.route('/admin/settings/export-database.db', methods=['GET'])
@login_required
def export_database_db():
    if current_user.role not in ('Superadmin', 'Admin'):
        flash('Access denied. Only Admin or Superadmin can export the database.', category='error')
        return redirect(url_for('admin.settings'))

    source_engine = db.engine
    target_file = tempfile.NamedTemporaryFile(prefix='cficount-export-', suffix='.db', delete=False)
    target_path = target_file.name
    target_file.close()
    target_engine = None
    try:
        log_audit_event(
            action='admin.database.export.sqlite',
            entity_type='Database',
            details={'format': 'sqlite-db', 'backend': current_app.config.get('DB_BACKEND')},
        )
        db.session.commit()

        target_engine = create_engine(f'sqlite:///{target_path}')
        db.metadata.create_all(target_engine)
        warnings = []

        with source_engine.connect() as source_connection, target_engine.connect() as target_connection:
            source_raw = source_connection.connection.driver_connection
            target_raw = target_connection.connection.driver_connection
            target_cursor = target_raw.cursor()
            target_cursor.execute('PRAGMA foreign_keys = OFF')
            for table in db.metadata.sorted_tables:
                source_cursor = source_raw.cursor()
                target_preparer = target_engine.dialect.identifier_preparer
                table_sql = target_preparer.quote(table.name)
                source_table_sql = source_engine.dialect.identifier_preparer.quote(table.name)
                source_cursor.execute(f'SELECT * FROM {source_table_sql} LIMIT 0')
                source_column_names = [description[0] for description in source_cursor.description]
                target_columns = [column for column in table.columns if column.name in source_column_names]
                source_indexes = [source_column_names.index(column.name) for column in target_columns]
                column_sql = ', '.join(target_preparer.quote(column.name) for column in target_columns)
                placeholders = ', '.join('?' for _ in target_columns)
                insert_sql = f'INSERT INTO {table_sql} ({column_sql}) VALUES ({placeholders})'

                def normalize_value(value):
                    if isinstance(value, (datetime, date)):
                        return value.isoformat(sep=' ') if isinstance(value, datetime) else value.isoformat()
                    if isinstance(value, Decimal):
                        return str(value)
                    if isinstance(value, memoryview):
                        return value.tobytes()
                    if isinstance(value, bytearray):
                        return bytes(value)
                    return value

                def insert_rows(rows):
                    if rows:
                        target_cursor.executemany(
                            insert_sql,
                            [
                                tuple(normalize_value(row[index]) for index in source_indexes)
                                for row in rows
                            ],
                        )

                try:
                    if source_engine.dialect.name == 'sqlite':
                        max_rowid = None
                        try:
                            source_cursor.execute(f'SELECT max(rowid) FROM {source_table_sql} NOT INDEXED')
                            max_rowid = source_cursor.fetchone()[0] or 0
                        except Exception as max_error:
                            if 'malformed' not in str(max_error).lower():
                                raise

                        def read_sqlite_range(first_id, last_id):
                            try:
                                source_cursor.execute(
                                    f'SELECT * FROM {source_table_sql} NOT INDEXED WHERE rowid BETWEEN ? AND ?',
                                    (first_id, last_id),
                                )
                                return source_cursor.fetchall(), []
                            except Exception as range_error:
                                if 'malformed' not in str(range_error).lower() or first_id == last_id:
                                    if 'malformed' in str(range_error).lower():
                                        return [], [first_id]
                                    raise
                                middle = (first_id + last_id) // 2
                                left_rows, left_bad = read_sqlite_range(first_id, middle)
                                right_rows, right_bad = read_sqlite_range(middle + 1, last_id)
                                return left_rows + right_rows, left_bad + right_bad

                        if max_rowid is None:
                            first_unreadable_rowid = None
                            for rowid in range(1, 10_000_001):
                                try:
                                    source_cursor.execute(
                                        f'SELECT * FROM {source_table_sql} NOT INDEXED WHERE rowid = ?',
                                        (rowid,),
                                    )
                                    row = source_cursor.fetchone()
                                except Exception as row_error:
                                    if 'malformed' not in str(row_error).lower():
                                        raise
                                    first_unreadable_rowid = rowid
                                    break
                                if row is not None:
                                    insert_rows([row])
                            if first_unreadable_rowid is not None:
                                warnings.append(
                                    f'{table.name}: rows from rowid {first_unreadable_rowid} onward could not be read.'
                                )
                        else:
                            omitted_rowids = []
                            for first_id in range(1, max_rowid + 1, 1000):
                                rows, bad_rowids = read_sqlite_range(first_id, min(first_id + 999, max_rowid))
                                insert_rows(rows)
                                omitted_rowids.extend(bad_rowids)
                            if omitted_rowids:
                                warnings.append(
                                    f'{table.name}: omitted {len(omitted_rowids)} unreadable row(s) due to corrupt pages.'
                                )
                    else:
                        query = select(table).compile(dialect=source_engine.dialect)
                        source_cursor.execute(str(query))
                        while True:
                            rows = source_cursor.fetchmany(1000)
                            if not rows:
                                break
                            insert_rows(rows)
                finally:
                    source_cursor.close()

            if warnings:
                target_cursor.execute('CREATE TABLE _database_export_warnings (warning TEXT NOT NULL)')
                target_cursor.executemany(
                    'INSERT INTO _database_export_warnings (warning) VALUES (?)',
                    [(warning,) for warning in warnings],
                )
            target_raw.commit()
            target_cursor.close()

        target_engine.dispose()
        target_engine = None
        response = send_file(
            target_path,
            as_attachment=True,
            download_name=f'cficount-database-{datetime.now().strftime("%Y%m%d-%H%M%S")}.db',
            mimetype='application/vnd.sqlite3',
        )
        response.call_on_close(lambda: os.path.exists(target_path) and os.remove(target_path))
        return response
    except Exception as exc:
        db.session.rollback()
        if target_engine is not None:
            target_engine.dispose()
        if os.path.exists(target_path):
            os.remove(target_path)
        current_app.logger.exception('Unable to create SQLite database export.')
        flash(f'Unable to export the database: {type(exc).__name__}: {exc}', category='error')
        return redirect(url_for('admin.settings'))


@admin.route('/admin/settings/clear-data', methods=['POST'])
@login_required
def clear_data():
    if not _can_manage_users():
        flash('Access denied.', category='error')
        return redirect(url_for('admin.dashboard'))

    dataset = (request.form.get('dataset') or '').strip()
    option = _CLEAR_DATA_OPTIONS.get(dataset)
    confirmation = (request.form.get('confirmation') or '').strip()
    if not option:
        flash('Select a valid data set.', category='error')
        return redirect(url_for('admin.settings'))
    if confirmation != option['confirmation']:
        flash(f'Type "{option["confirmation"]}" exactly to confirm.', category='error')
        return redirect(url_for('admin.settings'))

    deleted = {}

    def delete_rows(model, key):
        count = model.query.delete(synchronize_session=False)
        deleted[key] = int(count or 0)

    try:
        if dataset in ('pos_sold', 'daily_sales', 'all_operational'):
            delete_rows(PosSoldDraft, 'pos_sold_drafts')
            delete_rows(PosSoldStaging, 'pos_sold_staging')
            delete_rows(PosSold, 'pos_sold')
        if dataset in ('daily_sales', 'all_operational'):
            delete_rows(DailyReport, 'daily_reports')
        if dataset in ('rso', 'all_operational'):
            delete_rows(RsoDeliveryDraft, 'rso_drafts')
            delete_rows(RsoDelivery, 'rso_deliveries')
        if dataset in ('invensync', 'all_operational'):
            delete_rows(DailyEndingInventoryItem, 'invensync_items')
            delete_rows(DailyEndingInventory, 'invensync_days')
        if dataset in ('transfers', 'all_operational'):
            delete_rows(TafTransferItem, 'transfer_items')
            delete_rows(TafTransfer, 'transfers')
        if dataset in ('targets', 'all_operational'):
            delete_rows(StoreTarget, 'store_targets')

        log_audit_event(
            action='admin.data.clear',
            entity_type='OperationalData',
            entity_id=dataset,
            reason=f'Cleared {option["label"]} from Admin Settings',
            details={'dataset': dataset, 'deleted_rows': deleted},
        )
        db.session.commit()
        total_deleted = sum(deleted.values())
        flash(f'{option["label"]} cleared successfully ({total_deleted} database rows deleted).', category='success')
    except Exception as exc:
        db.session.rollback()
        flash(f'Unable to clear data: {str(exc)}', category='error')

    return redirect(url_for('admin.settings'))


@admin.route('admin/users/create', methods=['POST'])
@login_required
def create_user():
    if not _can_manage_users():
        flash('Access denied. Only Admin or Superadmin can manage users.', category='error')
        return redirect(url_for('views.home'))

    try:
        full_name = (request.form.get('full_name') or '').strip()
        username = (request.form.get('username') or '').strip()
        email = (request.form.get('email') or '').strip()
        role = (request.form.get('role') or '').strip()
        assigned_store_ids_raw = request.form.getlist('assigned_store_ids')
        password = request.form.get('password') or ''
        confirm_password = request.form.get('confirm_password') or ''

        if not full_name or not username or not email or not role or not password:
            flash('All required fields must be filled.', category='error')
            return redirect(url_for('admin.users'))

        if password != confirm_password:
            flash('Passwords do not match!', category='error')
            return redirect(url_for('admin.users'))

        if len(password) < 6:
            flash('Password must be at least 6 characters.', category='error')
            return redirect(url_for('admin.users'))

        assigned_store_id = None
        assigned_stores = []
        if role == 'Inventory Staff':
            assigned_store_ids = [int(value) for value in assigned_store_ids_raw if str(value).isdigit()]
            assigned_stores = Store.query.filter(Store.id.in_(assigned_store_ids)).order_by(Store.name.asc()).all() if assigned_store_ids else []
            if not assigned_stores:
                flash('At least one Assigned Store is required for Inventory Staff.', category='error')
                return redirect(url_for('admin.users'))
            assigned_store_id = assigned_stores[0].id

        assigned_clusters = []
        if role == 'Area Manager':
            assigned_cluster_ids = [int(value) for value in request.form.getlist('assigned_cluster_ids') if str(value).isdigit()]
            assigned_clusters = Cluster.query.filter(Cluster.id.in_(assigned_cluster_ids)).order_by(Cluster.name.asc()).all() if assigned_cluster_ids else []
            if not assigned_clusters:
                flash('At least one Cluster must be assigned to an Area Manager.', category='error')
                return redirect(url_for('admin.users'))
            if len(assigned_clusters) > 6:
                flash('An Area Manager can be assigned a maximum of 6 clusters.', category='error')
                return redirect(url_for('admin.users'))
        
        # Check if user already exists
        if User.query.filter_by(email=email).first():
            flash('Email already exists!', category='error')
            return redirect(url_for('admin.users'))
        
        if User.query.filter_by(username=username).first():
            flash('Username already exists!', category='error')
            return redirect(url_for('admin.users'))
        
        # Create new user
        new_user = User(
            full_name=full_name,
            username=username,
            email=email,
            role=role,
            assigned_store_id=assigned_store_id,
            password=generate_password_hash(password, method='pbkdf2:sha256')
        )
        
        db.session.add(new_user)
        db.session.flush()
        new_user.assigned_stores = assigned_stores
        new_user.assigned_clusters = assigned_clusters
        log_audit_event(
            action='admin.user.create',
            entity_type='User',
            entity_id=new_user.id,
            reason='New user account created by administrator.',
            details={
                'username': new_user.username,
                'email': new_user.email,
                'role': new_user.role,
                'assigned_store_id': new_user.assigned_store_id,
                'assigned_store_ids': [store.id for store in new_user.assigned_stores],
                'assigned_cluster_ids': [cluster.id for cluster in new_user.assigned_clusters],
            },
        )
        db.session.commit()
        
        flash(f'User {username} created successfully!', category='success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error creating user: {str(e)}', category='error')
    
    return redirect(url_for('admin.users'))

@admin.route('admin/users/<int:user_id>/update', methods=['POST'])
@login_required
def update_user(user_id):
    if not _can_manage_users():
        flash('Access denied. Only Admin or Superadmin can manage users.', category='error')
        return redirect(url_for('views.home'))

    try:
        user = User.query.get_or_404(user_id)
        previous_state = {
            'full_name': user.full_name,
            'username': user.username,
            'email': user.email,
            'role': user.role,
            'assigned_store_id': user.assigned_store_id,
            'assigned_store_ids': [store.id for store in user.assigned_stores],
            'assigned_cluster_ids': [cluster.id for cluster in user.assigned_clusters],
        }
        full_name = (request.form.get('full_name') or '').strip()
        username = (request.form.get('username') or '').strip()
        email = (request.form.get('email') or '').strip()
        role = (request.form.get('role') or '').strip()
        assigned_store_ids_raw = request.form.getlist('assigned_store_ids')
        new_password = request.form.get('new_password') or ''
        confirm_new_password = request.form.get('confirm_new_password') or ''

        if not full_name or not username or not email or not role:
            flash('Full name, username, email, and role are required.', category='error')
            return redirect(url_for('admin.users'))

        existing_email = User.query.filter(User.email == email, User.id != user_id).first()
        if existing_email:
            flash('Email already exists!', category='error')
            return redirect(url_for('admin.users'))

        existing_username = User.query.filter(User.username == username, User.id != user_id).first()
        if existing_username:
            flash('Username already exists!', category='error')
            return redirect(url_for('admin.users'))

        user.full_name = full_name
        user.username = username
        user.email = email
        user.role = role

        if role == 'Inventory Staff':
            assigned_store_ids = [int(value) for value in assigned_store_ids_raw if str(value).isdigit()]
            assigned_stores = Store.query.filter(Store.id.in_(assigned_store_ids)).order_by(Store.name.asc()).all() if assigned_store_ids else []
            if not assigned_stores:
                flash('At least one Assigned Store is required for Inventory Staff.', category='error')
                return redirect(url_for('admin.users'))
            user.assigned_stores = assigned_stores
            user.assigned_store_id = assigned_stores[0].id
        else:
            user.assigned_stores = []
            user.assigned_store_id = None

        if role == 'Area Manager':
            assigned_cluster_ids = [int(value) for value in request.form.getlist('assigned_cluster_ids') if str(value).isdigit()]
            assigned_clusters = Cluster.query.filter(Cluster.id.in_(assigned_cluster_ids)).order_by(Cluster.name.asc()).all() if assigned_cluster_ids else []
            if not assigned_clusters:
                flash('At least one Cluster must be assigned to an Area Manager.', category='error')
                return redirect(url_for('admin.users'))
            if len(assigned_clusters) > 6:
                flash('An Area Manager can be assigned a maximum of 6 clusters.', category='error')
                return redirect(url_for('admin.users'))
            user.assigned_clusters = assigned_clusters
        else:
            user.assigned_clusters = []

        if new_password or confirm_new_password:
            if new_password != confirm_new_password:
                flash('New password and confirm password do not match.', category='error')
                return redirect(url_for('admin.users'))
            if len(new_password) < 6:
                flash('New password must be at least 6 characters.', category='error')
                return redirect(url_for('admin.users'))
            user.password = generate_password_hash(new_password, method='pbkdf2:sha256')

        log_audit_event(
            action='admin.user.update',
            entity_type='User',
            entity_id=user.id,
            reason='User account updated by administrator.',
            details={
                'before': previous_state,
                'after': {
                    'full_name': user.full_name,
                    'username': user.username,
                    'email': user.email,
                    'role': user.role,
                    'assigned_store_id': user.assigned_store_id,
                    'assigned_store_ids': [store.id for store in user.assigned_stores],
                    'assigned_cluster_ids': [cluster.id for cluster in user.assigned_clusters],
                    'password_changed': bool(new_password),
                },
            },
        )
        db.session.commit()
        flash(f'User {user.username} updated successfully!', category='success')

    except Exception as e:
        db.session.rollback()
        flash(f'Error updating user: {str(e)}', category='error')

    return redirect(url_for('admin.users'))


@admin.route('admin/users/<int:user_id>/delete', methods=['POST'])
@login_required
def delete_user(user_id):
    if not _can_manage_users():
        flash('Access denied. Only Admin or Superadmin can manage users.', category='error')
        return redirect(url_for('views.home'))

    try:
        user = User.query.get_or_404(user_id)
        if current_user.id == user.id:
            flash('You cannot delete your own account.', category='error')
            return redirect(url_for('admin.users'))

        deleted_snapshot = {
            'username': user.username,
            'email': user.email,
            'role': user.role,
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
        flash(f'User {user.username} deleted successfully!', category='success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting user: {str(e)}', category='error')

    return redirect(url_for('admin.users'))


@admin.route('admin/stores')
def stores():
    from .views import _apply_store_scope_filter

    stores = _apply_store_scope_filter(Store.query.all(), request)
    # Get users with Store Manager role who are not already managing a store
    assigned_manager_ids = [s.manager_id for s in stores if s.manager_id]
    available_managers = User.query.filter(
        User.role == 'Store Manager',
        ~User.id.in_(assigned_manager_ids)
    ).all()
    
    
    # Get all store managers for the edit modal dropdown
    all_managers = User.query.filter(User.role == 'Store Manager').all()
    return render_template('admin/stores.html', user=current_user, stores=stores, managers=available_managers, all_managers=all_managers)


@admin.route('admin/stores/create', methods=['POST'])
def create_store():
    try:
        name = request.form.get('name')
        address = request.form.get('address')
        manager_id = request.form.get('manager_id')
        is_one_year_already = request.form.get('is_one_year_already', '0') == '1'
        
        # Validate required fields
        if not name or not address:
            flash('Store name and address are required!', category='error')
            return redirect(url_for('admin.stores'))
        
        # Check if store already exists
        if Store.query.filter_by(name=name).first():
            flash('Store with this name already exists!', category='error')
            return redirect(url_for('admin.stores'))
        
        # Create new store
        new_store = Store(
            name=name,
            address=address,
            is_one_year_already=is_one_year_already,
            manager_id=int(manager_id) if manager_id and manager_id != "" else None
        )
        
        db.session.add(new_store)
        db.session.flush()
        log_audit_event(
            action='admin.store.create',
            entity_type='Store',
            entity_id=new_store.id,
            reason='Store created by administrator.',
            details={
                'name': new_store.name,
                'address': new_store.address,
                'store_group': new_store.store_group,
                'is_one_year_already': new_store.is_one_year_already,
                'manager_id': new_store.manager_id,
            },
        )
        db.session.commit()
        
        flash(f'Store "{name}" created successfully!', category='success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error creating store: {str(e)}', category='error')
    
    return redirect(url_for('admin.stores'))


@admin.route('admin/stores/<int:store_id>/assign-manager', methods=['POST'])
def assign_store_manager(store_id):
    try:
        store = Store.query.get_or_404(store_id)
        manager_id = request.form.get('manager_id')
        previous_manager_id = store.manager_id

        if not manager_id:
            flash('Please select a manager!', category='error')
            return redirect(url_for('admin.stores'))

        # Verify the manager exists and has the correct role
        manager = User.query.get(int(manager_id))
        if not manager or manager.role != 'Store Manager':
            flash('Invalid manager selection!', category='error')
            return redirect(url_for('admin.stores'))

        # Check if manager is already assigned to another store
        existing_store = Store.query.filter_by(manager_id=int(manager_id)).first()
        if existing_store and existing_store.id != store_id:
            flash(f'Manager {manager.full_name} is already assigned to {existing_store.name}!', category='error')
            return redirect(url_for('admin.stores'))

        store.manager_id = int(manager_id)
        log_audit_event(
            action='admin.store.assign_manager',
            entity_type='Store',
            entity_id=store.id,
            reason='Store manager reassigned.',
            details={
                'store_name': store.name,
                'previous_manager_id': previous_manager_id,
                'new_manager_id': store.manager_id,
            },
        )
        db.session.commit()

        flash(f'Manager "{manager.full_name}" assigned to store "{store.name}" successfully!', category='success')

    except Exception as e:
        db.session.rollback()
        flash(f'Error assigning manager: {str(e)}', category='error')

    return redirect(url_for('admin.stores'))


@admin.route('admin/stores/<int:store_id>/update', methods=['POST'])
@login_required
def update_store(store_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        flash('Access denied. Only Admins and Superadmins can update stores.', category='error')
        return redirect(url_for('views.home'))

    try:
        store = Store.query.get_or_404(store_id)
        previous_state = {
            'name': store.name,
            'address': store.address,
            'is_one_year_already': store.is_one_year_already,
            'manager_id': store.manager_id,
        }

        name = (request.form.get('name') or '').strip()
        address = (request.form.get('address') or '').strip()
        is_one_year_already = request.form.get('is_one_year_already', '0') == '1'
        manager_id_raw = (request.form.get('manager_id') or '').strip()

        if not name or not address:
            flash('Store name and address are required!', category='error')
            return redirect(url_for('admin.stores'))

        # Check if name changed and if new name already exists
        if name != store.name:
            existing = Store.query.filter(Store.name == name, Store.id != store_id).first()
            if existing:
                flash('Store with this name already exists!', category='error')
                return redirect(url_for('admin.stores'))

        # Handle manager assignment
        new_manager_id = None
        if manager_id_raw:
            new_manager_id = int(manager_id_raw)
            # Verify the manager exists and has the correct role
            manager = User.query.get(new_manager_id)
            if not manager or manager.role != 'Store Manager':
                flash('Invalid manager selection!', category='error')
                return redirect(url_for('admin.stores'))

            # Check if manager is already assigned to another store
            existing_store = Store.query.filter_by(manager_id=new_manager_id).first()
            if existing_store and existing_store.id != store_id:
                flash(f'Manager {manager.full_name} is already assigned to {existing_store.name}!', category='error')
                return redirect(url_for('admin.stores'))

        store.name = name
        store.address = address
        store.is_one_year_already = is_one_year_already
        store.manager_id = new_manager_id

        log_audit_event(
            action='admin.store.update',
            entity_type='Store',
            entity_id=store.id,
            reason='Store updated by administrator.',
            details={
                'before': previous_state,
                'after': {
                    'name': store.name,
                    'address': store.address,
                    'is_one_year_already': store.is_one_year_already,
                    'manager_id': store.manager_id,
                },
            },
        )
        db.session.commit()

        flash(f'Store "{name}" updated successfully!', category='success')

    except Exception as e:
        db.session.rollback()
        flash(f'Error updating store: {str(e)}', category='error')

    return redirect(url_for('admin.stores'))


@admin.route('admin/stores/<int:store_id>/delete', methods=['POST'])
@login_required
def delete_store(store_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        flash('Access denied. Only Admins and Superadmins can delete stores.', category='error')
        return redirect(url_for('views.home'))

    try:
        store = Store.query.get_or_404(store_id)
        store_snapshot = {
            'name': store.name,
            'address': store.address,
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
        flash(f'Store "{store_snapshot["name"]}" deleted successfully!', category='success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting store: {str(e)}', category='error')

    return redirect(url_for('admin.stores'))


# Cluster Routes
@admin.route('admin/clusters')
@login_required
def clusters():
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager', 'Area Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    from .views import _apply_store_scope_filter, _get_area_manager_cluster_ids

    # For Area Manager, filter clusters to only assigned ones
    allowed_cluster_ids = _get_area_manager_cluster_ids(current_user)
    if allowed_cluster_ids is not None:
        clusters = Cluster.query.filter(Cluster.id.in_(allowed_cluster_ids)).all()
    else:
        clusters = Cluster.query.all()
    
    for cluster in clusters:
        cluster.stores = _apply_store_scope_filter(cluster.stores, request)
    # Get users with Cluster Manager role who are not already managing a cluster
    assigned_manager_ids = [c.manager_id for c in clusters if c.manager_id]
    managers = User.query.filter(
        User.role == 'Cluster Manager',
        ~User.id.in_(assigned_manager_ids)
    ).all()
    return render_template(
        'admin/clusters.html',
        user=current_user,
        clusters=clusters,
        managers=managers,
        can_manage_clusters=current_user.role in ('Superadmin', 'Admin'),
    )


@admin.route('admin/clusters/create', methods=['POST'])
@login_required
def create_cluster():
    if current_user.role not in ('Superadmin', 'Admin'):
        flash('Access denied.', category='error')
        return redirect(url_for('admin.clusters'))

    try:
        name = request.form.get('name')
        description = request.form.get('description')
        manager_id = request.form.get('manager_id')
        
        # Validate required fields
        if not name:
            flash('Cluster name is required!', category='error')
            return redirect(url_for('admin.clusters'))
        
        # Check if cluster already exists
        if Cluster.query.filter_by(name=name).first():
            flash('Cluster with this name already exists!', category='error')
            return redirect(url_for('admin.clusters'))
        
        # Create new cluster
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
                'name': new_cluster.name,
                'description': new_cluster.description,
                'manager_id': new_cluster.manager_id,
            },
        )
        db.session.commit()
        
        flash(f'Cluster "{name}" created successfully!', category='success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error creating cluster: {str(e)}', category='error')
    
    return redirect(url_for('admin.clusters'))


@admin.route('admin/clusters/<int:cluster_id>/manage')
@login_required
def manage_cluster(cluster_id):
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    from .views import _apply_store_scope_filter

    cluster = Cluster.query.get_or_404(cluster_id)
    cluster.stores = _apply_store_scope_filter(cluster.stores, request)
    # Get stores that are not assigned to any cluster
    available_stores = _apply_store_scope_filter(Store.query.filter_by(cluster_id=None).all(), request)
    # Get users with Cluster Manager role who are not already managing a cluster
    assigned_manager_ids = [c.manager_id for c in Cluster.query.all() if c.manager_id and c.id != cluster_id]
    available_managers = User.query.filter(
        User.role == 'Cluster Manager',
        ~User.id.in_(assigned_manager_ids)
    ).all()
    
    
    
    return render_template(
        'admin/cluster_manage.html',
        user=current_user,
        cluster=cluster,
        available_stores=available_stores,
        available_managers=available_managers,
        can_manage_clusters=current_user.role in ('Superadmin', 'Admin'),
    )


@admin.route('admin/clusters/<int:cluster_id>/add-stores', methods=['POST'])
@login_required
def add_stores_to_cluster(cluster_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        flash('Access denied.', category='error')
        return redirect(url_for('admin.manage_cluster', cluster_id=cluster_id))

    try:
        cluster = Cluster.query.get_or_404(cluster_id)
        store_ids = request.form.getlist('store_ids')
        
        if not store_ids:
            flash('Please select at least one store!', category='error')
            return redirect(url_for('admin.manage_cluster', cluster_id=cluster_id))
        
        # Add stores to cluster
        added_count = 0
        added_store_ids = []
        for store_id in store_ids:
            store = Store.query.get(int(store_id))
            if store and store.cluster_id is None:
                store.cluster_id = cluster_id
                added_count += 1
                added_store_ids.append(store.id)
        
        log_audit_event(
            action='admin.cluster.add_stores',
            entity_type='Cluster',
            entity_id=cluster.id,
            reason='Stores added to cluster.',
            details={
                'cluster_name': cluster.name,
                'added_store_ids': added_store_ids,
                'count': added_count,
            },
        )
        db.session.commit()
        flash(f'{added_count} store(s) added to cluster successfully!', category='success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error adding stores: {str(e)}', category='error')
    
    return redirect(url_for('admin.manage_cluster', cluster_id=cluster_id))


@admin.route('admin/clusters/<int:cluster_id>/remove-store/<int:store_id>', methods=['POST'])
@login_required
def remove_store_from_cluster(cluster_id, store_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        flash('Access denied.', category='error')
        return redirect(url_for('admin.manage_cluster', cluster_id=cluster_id))

    try:
        store = Store.query.get_or_404(store_id)
        
        if store.cluster_id != cluster_id:
            flash('Store does not belong to this cluster!', category='error')
            return redirect(url_for('admin.manage_cluster', cluster_id=cluster_id))
        
        previous_cluster_id = store.cluster_id
        store.cluster_id = None
        log_audit_event(
            action='admin.cluster.remove_store',
            entity_type='Cluster',
            entity_id=cluster_id,
            reason='Store removed from cluster.',
            details={
                'store_id': store.id,
                'store_name': store.name,
                'previous_cluster_id': previous_cluster_id,
            },
        )
        db.session.commit()
        
        flash(f'Store "{store.name}" removed from cluster!', category='success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error removing store: {str(e)}', category='error')
    
    return redirect(url_for('admin.manage_cluster', cluster_id=cluster_id))


@admin.route('admin/clusters/<int:cluster_id>/delete', methods=['POST'])
@login_required
def delete_cluster(cluster_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        flash('Access denied.', category='error')
        return redirect(url_for('admin.clusters'))

    try:
        cluster = Cluster.query.get_or_404(cluster_id)
        affected_store_ids = [store.id for store in cluster.stores]
        
        # Unassign all stores from this cluster
        for store in cluster.stores:
            store.cluster_id = None
        log_audit_event(
            action='admin.cluster.delete',
            entity_type='Cluster',
            entity_id=cluster.id,
            reason='Cluster deleted by administrator.',
            details={
                'cluster_name': cluster.name,
                'unassigned_store_ids': affected_store_ids,
            },
        )
        
        db.session.delete(cluster)
        db.session.commit()
        
        flash(f'Cluster "{cluster.name}" deleted successfully!', category='success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting cluster: {str(e)}', category='error')
    
    return redirect(url_for('admin.clusters'))


@admin.route('admin/clusters/<int:cluster_id>/assign-manager', methods=['POST'])
@login_required
def assign_manager(cluster_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        flash('Access denied.', category='error')
        return redirect(url_for('admin.manage_cluster', cluster_id=cluster_id))

    try:
        cluster = Cluster.query.get_or_404(cluster_id)
        manager_id = request.form.get('manager_id')
        previous_manager_id = cluster.manager_id
        
        if not manager_id:
            flash('Please select a manager!', category='error')
            return redirect(url_for('admin.manage_cluster', cluster_id=cluster_id))
        
        # Verify the manager exists and has the correct role
        manager = User.query.get(int(manager_id))
        if not manager or manager.role != 'Cluster Manager':
            flash('Invalid manager selection!', category='error')
            return redirect(url_for('admin.manage_cluster', cluster_id=cluster_id))
        
        cluster.manager_id = int(manager_id)
        log_audit_event(
            action='admin.cluster.assign_manager',
            entity_type='Cluster',
            entity_id=cluster.id,
            reason='Cluster manager reassigned.',
            details={
                'cluster_name': cluster.name,
                'previous_manager_id': previous_manager_id,
                'new_manager_id': cluster.manager_id,
            },
        )
        db.session.commit()
        
        flash(f'Manager "{manager.full_name}" assigned to cluster successfully!', category='success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error assigning manager: {str(e)}', category='error')
    
    return redirect(url_for('admin.manage_cluster', cluster_id=cluster_id))


# Store Targets Routes
@admin.route('/admin/targets')
@login_required
def targets():
    
    #Testing the new Store Targets Engine v2
    return redirect(url_for('views.v2_main', m='store_targets'))
    
    if current_user.role not in ('Superadmin', 'General Manager'):
        flash('Access denied. Only Superadmins and General Managers can access this page.', category='error')
        return redirect(url_for('views.home'))
    
    clusters = Cluster.query.order_by(Cluster.name.asc()).all()
    selected_cluster_id = request.args.get('cluster_id', type=int)
    selected_store_id = request.args.get('store_id', type=int)
    selected_month = (request.args.get('target_month') or date.today().strftime('%Y-%m')).strip()
    clear_target_draft = request.args.get('saved') == '1'

    # Filter stores by selected cluster (or show all when cluster is not selected)
    if selected_cluster_id:
        stores = Store.query.filter_by(cluster_id=selected_cluster_id).order_by(Store.name.asc()).all()
    else:
        stores = Store.query.order_by(Store.name.asc()).all()

    # If selected store is not in filtered list, reset it
    store_ids = {store.id for store in stores}
    if selected_store_id and selected_store_id not in store_ids:
        selected_store_id = None

    targets_data = []
    target_rows = []
    target_cluster_data_url = None
    
    if selected_store_id:
        selected_store = Store.query.get(selected_store_id)
        if selected_store and not selected_cluster_id:
            selected_cluster_id = selected_store.cluster_id

        # Fetch targets for selected store, optionally filtered by month.
        targets_query = StoreTarget.query.filter_by(store_id=selected_store_id)
        month_start = None
        next_month = None
        if selected_month:
            try:
                month_start = datetime.strptime(selected_month, '%Y-%m').date().replace(day=1)
                next_month = datetime(month_start.year + 1, 1, 1).date() if month_start.month == 12 else datetime(month_start.year, month_start.month + 1, 1).date()
                targets_query = targets_query.filter(
                    StoreTarget.target_date >= month_start,
                    StoreTarget.target_date < next_month,
                )
            except ValueError:
                selected_month = date.today().strftime('%Y-%m')
                month_start = datetime.strptime(selected_month, '%Y-%m').date().replace(day=1)
                next_month = datetime(month_start.year + 1, 1, 1).date() if month_start.month == 12 else datetime(month_start.year, month_start.month + 1, 1).date()
                targets_query = targets_query.filter(
                    StoreTarget.target_date >= month_start,
                    StoreTarget.target_date < next_month,
                )
        targets = targets_query.order_by(StoreTarget.target_date.asc()).all()
        targets_data = targets

        if month_start and next_month:
            target_by_date = {target.target_date: target for target in targets}
            current_date = month_start
            while current_date < next_month:
                target = target_by_date.get(current_date)
                target_rows.append({
                    'date': current_date,
                    'target_net': float(target.target_net or 0) if target else 0.0,
                    'last_year_net': float(target.last_year_net or 0) if target else 0.0,
                    'gbi_target': float(target.gbi_target or 0) if target else 0.0,
                })
                current_date += timedelta(days=1)

            if selected_store and selected_store.cluster_id:
                target_cluster_data_url = url_for(
                    'views.cluster_manager_cluster_data',
                    cluster_id=selected_store.cluster_id,
                    store_id=selected_store_id,
                    month=f'{month_start.month:02d}',
                    year=str(month_start.year),
                )
    
    return render_template(
        'admin/targets.html',
        user=current_user,
        clusters=clusters,
        stores=stores,
        selected_cluster_id=selected_cluster_id,
        selected_store_id=selected_store_id,
        selected_month=selected_month,
        targets_data=targets_data,
        target_rows=target_rows,
        target_cluster_data_url=target_cluster_data_url,
        clear_target_draft=clear_target_draft,
    )


@admin.route('/admin/targets/save', methods=['POST'])
@login_required
def save_targets():
    if current_user.role not in ('Superadmin', 'General Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    cluster_id = request.form.get('cluster_id', type=int)
    store_id = request.form.get('store_id', type=int)
    selected_month = (request.form.get('target_month') or '').strip()

    if not store_id:
        flash('Please select a store.', category='error')
        return redirect(url_for('admin.targets', cluster_id=cluster_id, target_month=selected_month))

    selected_store = Store.query.get(store_id)
    if not selected_store:
        flash('Selected store was not found.', category='error')
        return redirect(url_for('admin.targets', cluster_id=cluster_id, target_month=selected_month))

    if not cluster_id:
        cluster_id = selected_store.cluster_id

    try:
        month_start = datetime.strptime(selected_month, '%Y-%m').date().replace(day=1)
    except ValueError:
        flash('Please select a valid month.', category='error')
        return redirect(url_for('admin.targets', cluster_id=cluster_id, store_id=store_id))

    next_month = datetime(month_start.year + 1, 1, 1).date() if month_start.month == 12 else datetime(month_start.year, month_start.month + 1, 1).date()
    existing_targets = {
        target.target_date: target
        for target in StoreTarget.query.filter(
            StoreTarget.store_id == store_id,
            StoreTarget.target_date >= month_start,
            StoreTarget.target_date < next_month,
        ).all()
    }

    date_values = request.form.getlist('target_date[]')
    target_net_values = request.form.getlist('target_net[]')
    last_year_net_values = request.form.getlist('last_year_net[]')
    gbi_target_values = request.form.getlist('gbi_target[]')

    saved_count = 0
    save_success = False
    try:
        for idx, raw_date in enumerate(date_values):
            target_date = datetime.strptime(str(raw_date or '').strip(), '%Y-%m-%d').date()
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

            target.target_net = float(target_net_values[idx] or 0) if idx < len(target_net_values) else 0.0
            target.last_year_net = float(last_year_net_values[idx] or 0) if idx < len(last_year_net_values) else 0.0
            target.gbi_target = float(gbi_target_values[idx] or 0) if idx < len(gbi_target_values) else 0.0
            saved_count += 1

        log_audit_event(
            action='admin.targets.month_save',
            entity_type='StoreTarget',
            entity_id=store_id,
            reason='Monthly store targets saved from grid.',
            details={
                'store_id': store_id,
                'target_month': selected_month,
                'records_saved': saved_count,
            },
        )
        db.session.commit()
        save_success = True
        flash(f'Saved {saved_count} target rows for {selected_month}. Cluster Data will show them under TARGET (NET), LAST YEAR (NET), and GBI TARGET for {selected_store.name}.', category='success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error saving targets: {str(e)}', category='error')

    redirect_params = {
        'cluster_id': cluster_id,
        'store_id': store_id,
        'target_month': selected_month,
    }
    if save_success:
        redirect_params['saved'] = '1'
    return redirect(url_for('admin.targets', **redirect_params))


@admin.route('/admin/targets/upload', methods=['POST'])
@login_required
def upload_targets():
    if current_user.role not in ('Superadmin', 'General Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))
    
    try:
        store_id = request.form.get('store_id')
        cluster_id = request.form.get('cluster_id', type=int)
        if not cluster_id and store_id:
            selected_store = Store.query.get(int(store_id))
            if selected_store:
                cluster_id = selected_store.cluster_id
        
        if not store_id:
            flash('Please select a store!', category='error')
            return redirect(url_for('admin.targets', cluster_id=cluster_id))
        
        # Check if file is uploaded
        if 'file' not in request.files:
            flash('No file uploaded!', category='error')
            return redirect(url_for('admin.targets', cluster_id=cluster_id, store_id=store_id))
        
        file = request.files['file']
        
        if file.filename == '':
            flash('No file selected!', category='error')
            return redirect(url_for('admin.targets', cluster_id=cluster_id, store_id=store_id))
        
        if not file.filename.endswith(('.xlsx', '.xls')):
            flash('Please upload an Excel file (.xlsx or .xls)!', category='error')
            return redirect(url_for('admin.targets', cluster_id=cluster_id, store_id=store_id))
        
        # Read Excel file
        df = pd.read_excel(file)
        
        # Validate columns
        required_columns = ['Date', 'Target (Net)', 'Last Year (Net)']
        optional_columns = ['GBI Target']
        all_columns = required_columns + optional_columns
        
        # Check if required columns exist
        missing_required = [col for col in required_columns if col not in df.columns]
        if missing_required:
            flash(f'Excel file must contain required columns: {", ".join(missing_required)}', category='error')
            return redirect(url_for('admin.targets', cluster_id=cluster_id, store_id=store_id))
        
        # Check if GBI Target column exists
        has_gbi_target = 'GBI Target' in df.columns

        # Prepare rows first so we only delete existing data when upload contains valid target dates.
        prepared_targets = []
        uploaded_months = set()
        for index, row in df.iterrows():
            try:
                if pd.isna(row['Date']):
                    continue

                target_date = pd.to_datetime(row['Date']).date()
                target_net = float(row['Target (Net)']) if pd.notna(row['Target (Net)']) else 0.0
                last_year_net = float(row['Last Year (Net)']) if pd.notna(row['Last Year (Net)']) else 0.0
                gbi_target = 0.0
                if has_gbi_target:
                    gbi_target = float(row['GBI Target']) if pd.notna(row['GBI Target']) else 0.0

                prepared_targets.append({
                    'target_date': target_date,
                    'target_net': target_net,
                    'last_year_net': last_year_net,
                    'gbi_target': gbi_target,
                })
                uploaded_months.add((int(target_date.year), int(target_date.month)))
            except Exception:
                continue

        if not prepared_targets:
            flash('No valid target rows found in the uploaded file.', category='error')
            return redirect(url_for('admin.targets', cluster_id=cluster_id, store_id=store_id))

        # Delete only the matching store + uploaded month(s), keeping other months untouched.
        for year, month in uploaded_months:
            month_start = datetime(year, month, 1).date()
            next_month_start = datetime(year + 1, 1, 1).date() if month == 12 else datetime(year, month + 1, 1).date()
            StoreTarget.query.filter(
                StoreTarget.store_id == int(store_id),
                StoreTarget.target_date >= month_start,
                StoreTarget.target_date < next_month_start,
            ).delete(synchronize_session=False)

        # Insert new targets
        added_count = 0
        for item in prepared_targets:
            new_target = StoreTarget(
                store_id=int(store_id),
                target_date=item['target_date'],
                target_net=item['target_net'],
                gbi_target=item['gbi_target'],
                last_year_net=item['last_year_net'],
                uploaded_by=current_user.id
            )
            db.session.add(new_target)
            added_count += 1
        
        log_audit_event(
            action='admin.targets.upload',
            entity_type='StoreTarget',
            entity_id=store_id,
            reason='Store targets uploaded from Excel.',
            details={
                'store_id': int(store_id),
                'records_uploaded': added_count,
                'filename': file.filename,
            },
        )
        db.session.commit()
        flash(f'Successfully uploaded {added_count} target records!', category='success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error uploading file: {str(e)}', category='error')
    
    return redirect(url_for('admin.targets', cluster_id=cluster_id, store_id=store_id))


@admin.route('/admin/targets/update', methods=['POST'])
@login_required
def update_target():
    if current_user.role not in ('Superadmin', 'General Manager'):
        return {'success': False, 'message': 'Access denied'}, 403
    
    try:
        data = request.get_json()
        target_id = data.get('target_id')
        field = data.get('field')
        value = data.get('value')
        
        # Validate input
        if not target_id or not field or value is None:
            return {'success': False, 'message': 'Missing required fields'}, 400
        
        # Get the target
        target = StoreTarget.query.get(target_id)
        if not target:
            return {'success': False, 'message': 'Target not found'}, 404
        
        # Update the field
        if field == 'target_net':
            previous_value = target.target_net
            target.target_net = float(value)
        elif field == 'last_year_net':
            previous_value = target.last_year_net
            target.last_year_net = float(value)
        elif field == 'gbi_target':
            previous_value = target.gbi_target
            target.gbi_target = float(value)
        else:
            return {'success': False, 'message': 'Invalid field'}, 400
        
        log_audit_event(
            action='admin.targets.update',
            entity_type='StoreTarget',
            entity_id=target.id,
            reason='Single target value updated.',
            details={
                'field': field,
                'previous_value': previous_value,
                'new_value': value,
            },
        )
        db.session.commit()
        return {'success': True, 'message': 'Target updated successfully'}, 200
        
    except Exception as e:
        db.session.rollback()
        return {'success': False, 'message': str(e)}, 500


@admin.route('/admin/product-masterlist')
@login_required
def product_masterlist():
    q = (request.args.get('q') or '').strip()
    params = {'m': 'product_masterlist'}
    if q:
        params['q'] = q
    return redirect(url_for('views.v2_main', **params))
    
    
    
    
    if current_user.role not in ('Superadmin', 'Admin'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    q = (request.args.get('q') or '').strip()
    product_query = ProductMaster.query
    if q:
        pattern = f'%{q}%'
        product_query = product_query.filter(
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

    products = (
        product_query
        .options(selectinload(ProductMaster.aliases))
        .order_by(ProductMaster.id.asc())
        .limit(500)
        .all()
    )
    total_products = ProductMaster.query.count()

    return render_template(
        'admin/product_masterlist.html',
        user=current_user,
        products=products,
        total_products=total_products,
        search_query=q,
    )


@admin.route('/admin/add-product', methods=['POST'])
@login_required
def add_product():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'success': False, 'message': 'Access denied.'}), 403

    try:
        data = request.get_json()
        
        # Validate required fields
        required_fields = ['code', 'description', 'category', 'tp', 'sp_p', 'sp_np']
        for field in required_fields:
            if not data.get(field):
                return jsonify({'success': False, 'message': f'Missing required field: {field}'}), 400

        # Check if code already exists
        existing_product = ProductMaster.query.filter_by(code=int(data['code'])).first()
        if existing_product:
            return jsonify({'success': False, 'message': 'Product with this code already exists.'}), 400

        # Create new product
        five_percent_price = float(data['sp_np'])
        product = ProductMaster(
            code=int(data['code']),
            description=data['description'].strip(),
            category=data['category'].strip(),
            sub_category=data.get('sub_category', '').strip() or None,
            tp=float(data['tp']),
            sp_p=Store.calculate_tier_price(five_percent_price, '10_percent'),
            sp_np=five_percent_price,
            shelf_life=data.get('shelf_life', '').strip() or None
        )

        db.session.add(product)
        db.session.commit()

        # Record initial prices as the first price history entry
        db.session.add(ProductPriceChangeLog(
            product_id=product.id,
            change_type='CREATE',
            product_code=str(product.code) if product.code is not None else None,
            product_description=product.description,
            old_tp=None,
            new_tp=product.tp,
            old_sp_p=None,
            new_sp_p=product.sp_p,
            old_sp_np=None,
            new_sp_np=product.sp_np,
            changed_by=current_user.id,
            changed_by_username=getattr(current_user, 'username', None),
        ))
        db.session.commit()

        # Log audit event
        log_audit_event(
            current_user.id,
            'CREATE',
            'ProductMaster',
            product.id,
            {'action': 'Added new product', 'code': product.code, 'description': product.description}
        )

        return jsonify({'success': True, 'message': 'Product added successfully.'}), 200

    except ValueError as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Invalid data format: {str(e)}'}), 400
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Error adding product: {str(e)}'}), 500


@admin.route('/admin/edit-product/<int:product_id>', methods=['POST'])
@login_required
def edit_product(product_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'success': False, 'message': 'Access denied.'}), 403

    try:
        data = request.get_json()
        
        # Find product
        product = ProductMaster.query.get(product_id)
        if not product:
            return jsonify({'success': False, 'message': 'Product not found.'}), 404

        # Validate required fields
        required_fields = ['code', 'description', 'category', 'tp', 'sp_p', 'sp_np']
        for field in required_fields:
            if not data.get(field):
                return jsonify({'success': False, 'message': f'Missing required field: {field}'}), 400

        # Check if code already exists for another product
        code = int(data['code'])
        existing_product = ProductMaster.query.filter(
            ProductMaster.code == code,
            ProductMaster.id != product_id
        ).first()
        if existing_product:
            return jsonify({'success': False, 'message': 'Another product with this code already exists.'}), 400

        # Capture previous prices before updating
        old_prices = {
            'tp': product.tp,
            'sp_p': product.sp_p,
            'sp_np': product.sp_np,
        }

        # Update product
        product.code = code
        product.description = data['description'].strip()
        product.category = data['category'].strip()
        product.sub_category = data.get('sub_category', '').strip() or None
        product.tp = float(data['tp'])
        product.sp_np = float(data['sp_np'])
        product.sp_p = Store.calculate_tier_price(product.sp_np, '10_percent')
        product.shelf_life = data.get('shelf_life', '').strip() or None

        db.session.commit()

        # Record price changes (only when at least one price actually changed)
        new_prices = {
            'tp': product.tp,
            'sp_p': product.sp_p,
            'sp_np': product.sp_np,
        }
        if any(
            (old_prices[key] or 0) != (new_prices[key] or 0)
            for key in ('tp', 'sp_p', 'sp_np')
        ):
            db.session.add(ProductPriceChangeLog(
                product_id=product.id,
                change_type='UPDATE',
                product_code=str(product.code) if product.code is not None else None,
                product_description=product.description,
                old_tp=old_prices['tp'],
                new_tp=new_prices['tp'],
                old_sp_p=old_prices['sp_p'],
                new_sp_p=new_prices['sp_p'],
                old_sp_np=old_prices['sp_np'],
                new_sp_np=new_prices['sp_np'],
                changed_by=current_user.id,
                changed_by_username=getattr(current_user, 'username', None),
            ))
            db.session.commit()

        # Log audit event
        log_audit_event(
            current_user.id,
            'UPDATE',
            'ProductMaster',
            product.id,
            {'action': 'Updated product', 'code': product.code, 'description': product.description}
        )

        return jsonify({'success': True, 'message': 'Product updated successfully.'}), 200

    except ValueError as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Invalid data format: {str(e)}'}), 400
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Error updating product: {str(e)}'}), 500


@admin.route('/admin/delete-product/<int:product_id>', methods=['POST'])
@login_required
def delete_product(product_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'success': False, 'message': 'Access denied.'}), 403

    try:
        # Find product
        product = ProductMaster.query.get(product_id)
        if not product:
            return jsonify({'success': False, 'message': 'Product not found.'}), 404

        # Store product info for audit log
        product_code = product.code
        product_description = product.description

        # Delete product
        db.session.delete(product)
        db.session.commit()

        # Log audit event
        log_audit_event(
            current_user.id,
            'DELETE',
            'ProductMaster',
            product_id,
            {'action': 'Deleted product', 'code': product_code, 'description': product_description}
        )

        return jsonify({'success': True, 'message': 'Product deleted successfully.'}), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Error deleting product: {str(e)}'}), 500




@admin.route('/admin/system-analyzer/link-product', methods=['POST'])
@login_required
def link_system_analyzer_product():
    if current_user.role not in ('Superadmin', 'Admin'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    alias_name = (request.form.get('alias_name') or '').strip()
    master_product_name = (request.form.get('master_product_name') or '').strip()
    start_date = (request.form.get('start_date') or '').strip()
    end_date = (request.form.get('end_date') or '').strip()

    redirect_url = url_for(
        'admin.system_analyzer',
        start_date=start_date,
        end_date=end_date,
    )

    if not alias_name or not master_product_name:
        flash('Please provide the detected product name and master product name.', category='error')
        return redirect(redirect_url)

    normalized_alias = _normalize_product_text(alias_name)
    normalized_target = _normalize_product_text(master_product_name)
    if not normalized_alias or not normalized_target:
        flash('Invalid product names for linking.', category='error')
        return redirect(redirect_url)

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
        flash('Master product not found. Please type a valid masterlist product name.', category='error')
        return redirect(redirect_url)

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
        flash(f'Linked "{alias_name}" to "{linked_master_name}". POS and RSO matching will now use the master product.', category='success')
    except Exception as exc:
        db.session.rollback()
        flash(f'Error linking product alias: {str(exc)}', category='error')

    return redirect(redirect_url)


@admin.route('/admin/system-analyzer')
@login_required
def system_analyzer():
    if current_user.role not in ('Superadmin', 'Admin'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    today = datetime.today().date()
    default_start = today.replace(day=1)
    start_date_raw = (request.args.get('start_date') or '').strip()
    end_date_raw = (request.args.get('end_date') or '').strip()
    link_alias = (request.args.get('link_alias') or '').strip()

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

    def _is_in_masterlist_fuzzy(normalized_name, threshold=0.80):
        if not normalized_name:
            return False
        if normalized_name in match_result_cache:
            return match_result_cache[normalized_name]

        pos_variants = _build_name_variants(normalized_name)
        if any(variant in master_match_names for variant in pos_variants):
            match_result_cache[normalized_name] = True
            return True

        for pos_variant in pos_variants:
            for master_variant in master_match_names_list:
                similarity = SequenceMatcher(None, pos_variant, master_variant).ratio()
                if similarity >= threshold:
                    match_result_cache[normalized_name] = True
                    return True

        match_result_cache[normalized_name] = False
        return False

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
        canonical_normalized_name = _normalize_product_text(canonical_name)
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
            'latest_report_date': row.latest_report_date,
        })

    unmatched_items = sorted(
        unmatched_items,
        key=lambda item: (
            item.get('latest_report_date') or datetime.min.date(),
            int(item.get('total_qty', 0) or 0),
        ),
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
            'latest_report_date': row.latest_report_date,
        })

    unmatched_rso_items.sort(
        key=lambda item: (
            item.get('latest_report_date') or datetime.min.date(),
            int(item.get('total_qty', 0) or 0),
        ),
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

    return render_template(
        'admin/system_analyzer.html',
        user=current_user,
        start_date=start_date.strftime('%Y-%m-%d'),
        end_date=end_date.strftime('%Y-%m-%d'),
        link_alias=link_alias,
        master_name_options=master_name_options,
        unmatched_items=unmatched_items,
        unmatched_rso_items=unmatched_rso_items,
        pos_upload_details=pos_upload_details,
        rso_upload_details=rso_upload_details,
        summary={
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
    )


@admin.route('/admin/product-masterlist/upload', methods=['POST'])
@login_required
def upload_product_masterlist():
    if current_user.role not in ('Superadmin', 'Admin'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    try:
        if 'file' not in request.files:
            flash('No file uploaded for product masterlist.', category='error')
            return redirect(url_for('admin.product_masterlist'))

        file = request.files['file']
        if not file or file.filename == '':
            flash('No file selected for product masterlist.', category='error')
            return redirect(url_for('admin.product_masterlist'))

        filename_lower = (file.filename or '').lower()
        if filename_lower.endswith('.csv'):
            df = pd.read_csv(file)
        elif filename_lower.endswith(('.xlsx', '.xls')):
            df = pd.read_excel(file)
        else:
            flash('Please upload a .csv, .xlsx, or .xls file.', category='error')
            return redirect(url_for('admin.product_masterlist'))

        required_columns = ['CODE', 'DESCRIPTION', 'CATEGORY', 'SUB_CATEGORY', 'TP', 'SP_P', 'SHELF_LIFE']

        def _norm_col_name(col_name):
            text_value = str(col_name or '').strip().upper().replace('\xa0', ' ')
            return ' '.join(text_value.split())

        normalized_column_map = {}
        for original_col in df.columns:
            normalized_column_map[_norm_col_name(original_col)] = original_col

        missing_columns = [col for col in required_columns if col not in normalized_column_map]
        if 'SP_NP' not in normalized_column_map and 'SP_T' not in normalized_column_map:
            missing_columns.append('SP_NP')
        if missing_columns:
            # Flexible TP mapping for real-world files:
            # accept common TP aliases or fallback to the 5th column when present.
            if 'TP' in missing_columns:
                tp_aliases = (
                    'TRANSFER PRICE',
                    'TRANSFER_PRICE',
                    'T.P',
                    'T P',
                    'TP ',
                )
                resolved_tp_col = None
                for alias in tp_aliases:
                    alias_key = _norm_col_name(alias)
                    if alias_key in normalized_column_map:
                        resolved_tp_col = normalized_column_map[alias_key]
                        break
                if resolved_tp_col is None and len(df.columns) >= 5:
                    resolved_tp_col = df.columns[4]

                if resolved_tp_col is not None:
                    normalized_column_map['TP'] = resolved_tp_col
                    missing_columns = [col for col in missing_columns if col != 'TP']

            if missing_columns:
                flash(
                    'Missing required columns: '
                    f'{", ".join(missing_columns)}. '
                    'Expected CODE, DESCRIPTION, CATEGORY, SUB_CATEGORY, TP, SP_P, SP_NP/SP_T, SHELF_LIFE.',
                    category='error'
                )
                return redirect(url_for('admin.product_masterlist'))

        code_col = normalized_column_map['CODE']
        description_col = normalized_column_map['DESCRIPTION']
        category_col = normalized_column_map['CATEGORY']
        sub_category_col = normalized_column_map['SUB_CATEGORY']
        tp_col = normalized_column_map['TP']
        sp_p_col = normalized_column_map['SP_P']
        sp_np_col = normalized_column_map.get('SP_NP') or normalized_column_map.get('SP_T')
        shelf_life_col = normalized_column_map['SHELF_LIFE']

        created_count = 0
        updated_count = 0
        skipped_count = 0

        for _, row in df.iterrows():
            code_raw = None if pd.isna(row[code_col]) else row[code_col]
            description_value = '' if pd.isna(row[description_col]) else str(row[description_col]).strip()
            category_value = '' if pd.isna(row[category_col]) else str(row[category_col]).strip()
            sub_category_value = '' if pd.isna(row[sub_category_col]) else str(row[sub_category_col]).strip()
            tp_raw = None if pd.isna(row[tp_col]) else row[tp_col]
            sp_p_raw = None if pd.isna(row[sp_p_col]) else row[sp_p_col]
            sp_np_raw = None if pd.isna(row[sp_np_col]) else row[sp_np_col]
            shelf_life_value = '' if pd.isna(row[shelf_life_col]) else str(row[shelf_life_col]).strip()

            if not description_value or not category_value:
                skipped_count += 1
                continue

            code_value = None
            if code_raw is not None and str(code_raw).strip() != '':
                try:
                    code_value = int(float(str(code_raw).strip()))
                except (TypeError, ValueError):
                    code_value = None

            sp_p_value = None
            if sp_p_raw is not None and str(sp_p_raw).strip() != '':
                try:
                    sp_p_value = float(str(sp_p_raw).strip().replace(',', ''))
                except (TypeError, ValueError):
                    sp_p_value = None

            tp_value = None
            if tp_raw is not None and str(tp_raw).strip() != '':
                try:
                    tp_value = float(str(tp_raw).strip().replace(',', ''))
                except (TypeError, ValueError):
                    tp_value = None

            sp_np_value = None
            if sp_np_raw is not None and str(sp_np_raw).strip() != '':
                try:
                    sp_np_value = float(str(sp_np_raw).strip().replace(',', ''))
                except (TypeError, ValueError):
                    sp_np_value = None

            # Insert-as-masterlist behavior: keep rows even when code repeats.
            db.session.add(
                ProductMaster(
                    code=code_value,
                    description=description_value,
                    category=category_value,
                    sub_category=sub_category_value or None,
                    tp=tp_value,
                    sp_p=sp_p_value,
                    sp_np=sp_np_value,
                    shelf_life=shelf_life_value or None,
                )
            )
            created_count += 1

        log_audit_event(
            action='admin.product_masterlist.upload',
            entity_type='ProductMaster',
            entity_id='bulk',
            reason='Uploaded product masterlist file.',
            details={
                'filename': file.filename,
                'created_count': created_count,
                'updated_count': updated_count,
                'skipped_count': skipped_count,
            },
        )
        db.session.commit()

        flash(
            f'Product masterlist uploaded. Inserted: {created_count}, Skipped: {skipped_count}.',
            category='success'
        )
    except Exception as exc:
        db.session.rollback()
        flash(f'Error uploading product masterlist: {str(exc)}', category='error')

    return redirect(url_for('admin.product_masterlist'))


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


@admin.route('/admin/invensync')
@login_required
def invensync():
    """Admin view for Invensync ending inventory from all stores"""
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager', 'Auditor', 'Area Manager', 'Operations Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))
    
    #redirect Admin Accounts to the new v2 of the inv_sync
    q = (request.args.get('q') or '').strip()
    params = {'m': 'invensync_v2'}
    if q:
        params['q'] = q
    return redirect(url_for('views.v2_main', **params))



    selected_tab = request.args.get('tab', 'summary')
    if current_user.role in ('General Manager', 'Auditor', 'Area Manager') and selected_tab in ('config', 'store_config'):
        selected_tab = 'summary'

    selected_date = date.today()
    update_cutoff_date = selected_date - timedelta(days=1)
    month_start = selected_date.replace(day=1)

    from .views import (
        _apply_store_scope_filter,
        _get_invensync_data_state,
        _get_latest_meaningful_invensync_by_store,
        _get_user_presence_states,
    )

    # Get all stores
    stores = Store.query.order_by(Store.name.asc()).all()
    stores = _apply_store_scope_filter(stores, request)

    # Ignore empty records created by simply opening an InvenSync date. Use
    # each store's latest finalized or meaningfully populated inventory day.
    inventory_by_store = _get_latest_meaningful_invensync_by_store(
        [store.id for store in stores]
    )
    manager_presence = _get_user_presence_states(store.manager_id for store in stores)

    # Build store summary data
    store_summaries = []
    for store in stores:
        inventory = inventory_by_store.get(store.id)
        data_state = _get_invensync_data_state(inventory)
        update_status = _build_admin_invensync_update_status(store.id, month_start, update_cutoff_date)
        
        store_summaries.append({
            'store': store,
            'inventory': inventory,
            'has_data': data_state != 'empty',
            'data_state': data_state,
            'presence_state': manager_presence.get(store.manager_id, 'offline'),
            'update_status': update_status,
        })

    products = ProductMaster.query.order_by(ProductMaster.category.asc(), ProductMaster.description.asc()).all()
    config, config_data = _get_global_invensync_config()
    preview_store = stores[0] if stores else None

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

    return render_template(
        'admin/invensync.html',
        user=current_user,
        stores=stores,
        store_summaries=store_summaries,
        products=products,
        preview_store=preview_store,
        selected_tab=selected_tab,
        selected_date=selected_date.strftime('%Y-%m-%d'),
        update_cutoff_date=update_cutoff_date.strftime('%Y-%m-%d'),
        today=date.today().strftime('%Y-%m-%d'),
        global_invensync_config=config_data,
        store_invensync_configs=config_data.get('store_configs', {}),
        config_fields=config_fields,
    )


#Optimized version which improves the old one by 10x :-P
@admin.route('/admin/invensync/export_excel_v2/store/<int:store_id>')
@login_required
def export_invensync_store_excel_v2(store_id):
    from flask import current_app
    try:
        if current_user.role not in ('Superadmin', 'Admin', 'General Manager', 'Auditor', 'Area Manager', 'Operations Manager'):
            return {'type': 'error', 'message': 'Access denied.'}

        from sqlalchemy import func
        from openpyxl.cell import WriteOnlyCell
        from .views import _get_area_manager_cluster_ids

        store = Store.query.get_or_404(store_id)

        allowed_cluster_ids = _get_area_manager_cluster_ids(current_user)
        if allowed_cluster_ids is not None:
            if int(store.cluster_id or 0) not in allowed_cluster_ids:
                return {'type': 'error', 'message': 'Access denied. You are not assigned to this store\'s cluster.'}

        export_type = request.args.get('export_type', 'single')
        if export_type not in ('single', 'range', 'all'):
            export_type = 'single'

        def _parse_iso_date(value):
            if not value:
                return None
            try:
                return datetime.strptime(value, '%Y-%m-%d').date()
            except (TypeError, ValueError):
                return None

        today = date.today()
        start_date = _parse_iso_date(request.args.get('start_date', ''))
        end_date = _parse_iso_date(request.args.get('end_date', ''))
        single_date = _parse_iso_date(request.args.get('date', ''))

        if export_type == 'single':
            if not single_date:
                single_date = today
            start_date = end_date = single_date
        elif export_type == 'range':
            if not start_date:
                start_date = today.replace(day=1)
            if not end_date:
                end_date = today
            if start_date > end_date:
                start_date, end_date = end_date, start_date
        else:
            earliest, latest = db.session.query(
                func.min(DailyEndingInventory.inventory_date),
                func.max(DailyEndingInventory.inventory_date)
            ).filter(DailyEndingInventory.store_id == store.id).one()
            if earliest and latest:
                start_date, end_date = earliest, latest
            else:
                start_date = end_date = today

        rows = db.session.query(
            DailyEndingInventory.inventory_date,
            DailyEndingInventoryItem.product_code,
            ProductMaster.code,
            DailyEndingInventoryItem.product_description,
            ProductMaster.category,
            DailyEndingInventoryItem.beginning_qty,
            DailyEndingInventoryItem.delivery_qty,
            DailyEndingInventoryItem.trans_in_qty,
            DailyEndingInventoryItem.bo_qty,
            DailyEndingInventoryItem.adv_del_qty,
            DailyEndingInventoryItem.starlink_sold_qty,
            DailyEndingInventoryItem.trans_out_qty,
            DailyEndingInventoryItem.wastage_qty,
            DailyEndingInventoryItem.wastage_amount,
            DailyEndingInventoryItem.csi_qty,
            DailyEndingInventoryItem.quantity_sold,
            DailyEndingInventoryItem.ending_d5_qty,
            DailyEndingInventoryItem.ending_d4_qty,
            DailyEndingInventoryItem.ending_d3_qty,
            DailyEndingInventoryItem.total_ending_qty,
            DailyEndingInventoryItem.total_peso_srp,
            DailyEndingInventoryItem.theo_ending_qty,
            DailyEndingInventoryItem.variance_qty,
            DailyEndingInventoryItem.variance_peso,
            DailyEndingInventoryItem.remarks,
        ).select_from(DailyEndingInventoryItem).join(
            DailyEndingInventory,
            DailyEndingInventoryItem.inventory_id == DailyEndingInventory.id
        ).outerjoin(
            ProductMaster,
            DailyEndingInventoryItem.product_master_id == ProductMaster.id
        ).filter(
            DailyEndingInventory.store_id == store.id,
            DailyEndingInventory.inventory_date >= start_date,
            DailyEndingInventory.inventory_date <= end_date
        ).order_by(
            DailyEndingInventory.inventory_date.asc(),
            DailyEndingInventoryItem.product_description.asc()
        ).all()

        if not rows:
            return {'type': 'error', 'message': f'No InvenSync data found for {store.name} in the selected range'}

        has_date_col = export_type in ('range', 'all')
        cluster_name = store.cluster.name if store.cluster else 'Unassigned'

        if export_type == 'single':
            title_text = f"INVEN SYNC EXPORT - {store.name}"
            meta_text = f"Date: {start_date.strftime('%B %d, %Y')} | Store: {store.name} (ID: {store.id}) | Cluster: {cluster_name}"
        elif export_type == 'range':
            title_text = f"INVEN SYNC EXPORT - {store.name}"
            meta_text = f"Date Range: {start_date.strftime('%B %d, %Y')} to {end_date.strftime('%B %d, %Y')} | Store: {store.name} (ID: {store.id}) | Cluster: {cluster_name}"
        else:
            title_text = f"INVEN SYNC EXPORT - {store.name} (ALL DATES)"
            meta_text = f"All Available Dates | Store: {store.name} (ID: {store.id}) | Cluster: {cluster_name}"

        headers = [
            'Product Code', 'Product', 'Category',
            'Beginning', 'Delivery', 'Trans-In', 'BO', 'Adv Del',
            'Trans-Out', 'Waste Qty', 'Waste Amt', 'CSI', 'Sold',
            'Ending D+5', 'Ending D+4', 'Ending D+3',
            'Total Ending', 'Total Peso SRP', 'Theo Ending',
            'Variance Qty', 'Variance Peso', 'Remarks'
        ]
        if has_date_col:
            headers = ['Date'] + headers

        date_offset = 1 if has_date_col else 0
        money_start = 15 + date_offset
        variance_idx = 19 + date_offset

        table = []
        for r in rows:
            values = []
            if has_date_col:
                values.append(r[0].strftime('%Y-%m-%d'))
            values.extend([
                r[1] or r[2] or '',
                r[3],
                r[4] or '',
                *r[5:23],
                r[23] or '',
            ])
            table.append(values)

        widths = [len(h) for h in headers]
        widths[0] = max(widths[0], len(title_text), len(meta_text))
        for values in table:
            for i, v in enumerate(values):
                if v is None:
                    continue
                l = len(str(v))
                if l > widths[i]:
                    widths[i] = l

        wb = Workbook(write_only=True)
        ws = wb.create_sheet(title=f"InvenSync {store.name}"[:31])

        for i, w in enumerate(widths):
            ws.column_dimensions[get_column_letter(i + 1)].width = min(w + 2, 40)

        title_font = Font(name="Calibri", size=14, bold=True, color="1E293B")
        sub_font = Font(name="Calibri", size=10, italic=True, color="64748B")
        header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="047857", end_color="047857", fill_type="solid")
        data_font = Font(name="Calibri", size=10, color="0F172A")
        green_font = Font(name="Calibri", size=10, color="059669", bold=True)
        red_font = Font(name="Calibri", size=10, color="DC2626", bold=True)

        c = WriteOnlyCell(ws, value=title_text)
        c.font = title_font
        ws.append([c])

        c = WriteOnlyCell(ws, value=meta_text)
        c.font = sub_font
        ws.append([c])
        ws.append([])

        header_cells = []
        for h in headers:
            c = WriteOnlyCell(ws, value=h)
            c.font = header_font
            c.fill = header_fill
            header_cells.append(c)
        ws.append(header_cells)

        for values in table:
            row_cells = list(values)
            for i in range(money_start, len(values) - 1):
                c = WriteOnlyCell(ws, value=values[i])
                c.font = data_font
                c.number_format = '#,##0.00'
                row_cells[i] = c
            v = values[variance_idx]
            if v is not None and v != 0:
                c = WriteOnlyCell(ws, value=v)
                c.font = red_font if v < 0 else green_font
                c.number_format = '#,##0.00'
                row_cells[variance_idx] = c
            ws.append(row_cells)

        output = io.BytesIO()
        wb.save(output)
        output.seek(0)

        if export_type == 'single':
            filename = f'InvenSync_{store.name}_{start_date.strftime("%Y-%m-%d")}.xlsx'
        elif export_type == 'range':
            filename = f'InvenSync_{store.name}_{start_date.strftime("%Y-%m-%d")}_to_{end_date.strftime("%Y-%m-%d")}.xlsx'
        else:
            filename = f'InvenSync_{store.name}_All_Dates.xlsx'

        response = send_file(
            output,
            as_attachment=True,
            download_name=filename,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response.headers['Content-Length'] = output.getbuffer().nbytes
        return response
    except Exception as e:
        import traceback
        current_app.logger.error(f"Error in export_invensync_store_excel_v2: {e}\n{traceback.format_exc()}")
        return {'type': 'error', 'message': f'Error exporting data: {str(e)}'}


@admin.route('/admin/invensync/export-excel')
@login_required
def export_invensync_excel():
    """Export InvenSync store summaries to Excel"""
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager', 'Auditor', 'Area Manager', 'Operations Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    from .views import (
        _apply_store_scope_filter,
        _get_area_manager_cluster_ids,
        _get_invensync_data_state,
        _get_latest_meaningful_invensync_by_store,
        _get_user_presence_states,
    )

    # For Area Manager, filter by assigned clusters
    allowed_cluster_ids = _get_area_manager_cluster_ids(current_user)

    # Get all stores
    stores = Store.query.order_by(Store.name.asc()).all()
    stores = _apply_store_scope_filter(stores, request)

    if allowed_cluster_ids is not None:
        stores = [store for store in stores if int(store.cluster_id or 0) in allowed_cluster_ids]

    selected_date = date.today()
    update_cutoff_date = selected_date - timedelta(days=1)
    month_start = selected_date.replace(day=1)

    inventory_by_store = _get_latest_meaningful_invensync_by_store(
        [store.id for store in stores]
    )
    manager_presence = _get_user_presence_states(store.manager_id for store in stores)

    # Build store summary data (same logic as main view)
    store_summaries = []
    for store in stores:
        inventory = inventory_by_store.get(store.id)
        data_state = _get_invensync_data_state(inventory)
        update_status = _build_admin_invensync_update_status(store.id, month_start, update_cutoff_date)

        store_summaries.append({
            'store': store,
            'inventory': inventory,
            'has_data': data_state != 'empty',
            'data_state': data_state,
            'presence_state': manager_presence.get(store.manager_id, 'offline'),
            'update_status': update_status,
        })

    # Create Excel workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "InvenSync Export"

    title_font = Font(name="Calibri", size=14, bold=True, color="1E293B")
    sub_font = Font(name="Calibri", size=10, italic=True, color="64748B")
    header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="6366F1", end_color="6366F1", fill_type="solid")
    data_font = Font(name="Calibri", size=10, color="0F172A")
    green_font = Font(name="Calibri", size=10, color="059669", bold=True)
    amber_font = Font(name="Calibri", size=10, color="B45309", bold=True)
    red_font = Font(name="Calibri", size=10, color="DC2626", bold=True)
    blue_font = Font(name="Calibri", size=10, color="2563EB", bold=True)

    # Title
    ws.append(["INVEN SYNC STORE SUMMARY EXPORT"])
    ws.cell(row=1, column=1).font = title_font

    # Meta info
    ws.append([f"As of: {selected_date.strftime('%B %d, %Y')} | Store Scope: {request.cookies.get('store_scope', 'official').capitalize()}"])
    ws.cell(row=2, column=1).font = sub_font
    ws.append([])

    # Headers
    headers = [
        'Store ID', 'Store Name', 'Cluster', 'Inventory Date', 'Data State', 
        'Manager Presence', 'Inventory Status', 'POS Sold Status', 'Delivery Status'
    ]
    ws.append(headers)
    for col in range(1, 10):
        c = ws.cell(row=4, column=col)
        c.font = header_font
        c.fill = header_fill

    # Data rows
    for summary in store_summaries:
        store = summary['store']
        inventory = summary['inventory']
        data_state = summary['data_state']
        presence_state = summary['presence_state']
        update_status = summary['update_status']

        inv_status = update_status['inventory']
        pos_status = update_status['pos_sold']
        del_status = update_status['delivery']

        # Inventory status
        if inv_status['is_up_to_date']:
            inv_text = f"Up to date ({inv_status['latest_date'].strftime('%b %d, %Y') if inv_status['latest_date'] else 'N/A'})"
        else:
            inv_text = f"Missing ({inv_status['missing_count']} days)"

        # POS Sold status
        if pos_status['is_up_to_date']:
            pos_text = f"Up to date ({pos_status['latest_date'].strftime('%b %d, %Y') if pos_status['latest_date'] else 'N/A'})"
        else:
            pos_text = f"Missing ({pos_status['missing_count']} days)"

        # Delivery status
        if del_status['is_up_to_date']:
            del_text = f"Up to date ({del_status['latest_date'].strftime('%b %d, %Y') if del_status['latest_date'] else 'N/A'})"
        else:
            del_text = f"Missing ({del_status['missing_count']} days)"

        cluster_name = store.cluster.name if store.cluster else 'Unassigned'

        ws.append([
            store.id,
            store.name,
            cluster_name,
            inventory.inventory_date.strftime('%Y-%m-%d') if inventory and inventory.inventory_date else 'N/A',
            data_state.capitalize(),
            presence_state.capitalize(),
            inv_text,
            pos_text,
            del_text,
        ])

        row_num = ws.max_row
        # Color code data state
        state_cell = ws.cell(row=row_num, column=5)
        state_cell.font = data_font
        if data_state == 'finalized':
            state_cell.font = green_font
        elif data_state == 'draft':
            state_cell.font = amber_font
        elif data_state == 'empty':
            state_cell.font = red_font

        # Color code presence
        pres_cell = ws.cell(row=row_num, column=6)
        pres_cell.font = data_font
        if presence_state == 'active':
            pres_cell.font = green_font
        elif presence_state == 'online':
            pres_cell.font = blue_font
        elif presence_state == 'idle':
            pres_cell.font = amber_font
        elif presence_state == 'offline':
            pres_cell.font = red_font

    # Auto-adjust column widths
    for col in ws.columns:
        max_length = 0
        column = col[0].column_letter
        for cell in col:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = min(max_length + 2, 50)
        ws.column_dimensions[column].width = adjusted_width

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    filename = f'InvenSync_Export_{selected_date.strftime("%Y-%m-%d")}.xlsx'
    return send_file(
        output,
        as_attachment=True,
        download_name=filename,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


@admin.route('/admin/invensync/export-excel/store/<int:store_id>')
@login_required
def export_invensync_store_excel(store_id):
    """Export single store's InvenSync detail to Excel - supports single date, date range, or all dates"""
    try:
        if current_user.role not in ('Superadmin', 'Admin', 'General Manager', 'Auditor', 'Area Manager', 'Operations Manager'):
            flash('Access denied.', category='error')
            return redirect(url_for('views.home'))

        from .views import (
            _apply_store_scope_filter,
            _get_invensync_data_state,
            _get_latest_meaningful_invensync_by_store,
            _get_user_presence_states,
            _get_area_manager_cluster_ids,
        )
        from flask import current_app

        store = Store.query.get_or_404(store_id)

        # For Area Manager, verify they have access to this store's cluster
        allowed_cluster_ids = _get_area_manager_cluster_ids(current_user)
        if allowed_cluster_ids is not None:
            if int(store.cluster_id or 0) not in allowed_cluster_ids:
                flash('Access denied. You are not assigned to this store\'s cluster.', category='error')
                return redirect(url_for('views.home'))

        export_type = request.args.get('export_type', 'single')
        if export_type not in ('single', 'range', 'all'):
            export_type = 'single'

        def _parse_iso_date(value):
            if not value:
                return None
            try:
                return datetime.strptime(value, '%Y-%m-%d').date()
            except (TypeError, ValueError):
                return None

        today = date.today()
        start_date = _parse_iso_date(request.args.get('start_date', ''))
        end_date = _parse_iso_date(request.args.get('end_date', ''))
        single_date = _parse_iso_date(request.args.get('date', ''))

        if export_type == 'single':
            if not single_date:
                single_date = today
            start_date = end_date = single_date
        elif export_type == 'range':
            if not start_date:
                start_date = today.replace(day=1)
            if not end_date:
                end_date = today
            if start_date > end_date:
                start_date, end_date = end_date, start_date
        else:  # 'all'
            # Get earliest and latest inventory dates for this store
            earliest = DailyEndingInventory.query.filter_by(store_id=store.id).order_by(DailyEndingInventory.inventory_date.asc()).first()
            latest = DailyEndingInventory.query.filter_by(store_id=store.id).order_by(DailyEndingInventory.inventory_date.desc()).first()
            if earliest and latest:
                start_date = earliest.inventory_date
                end_date = latest.inventory_date
            else:
                start_date = end_date = today

        # Query inventories in the date range
        inventories = DailyEndingInventory.query.filter(
            DailyEndingInventory.store_id == store.id,
            DailyEndingInventory.inventory_date >= start_date,
            DailyEndingInventory.inventory_date <= end_date
        ).order_by(DailyEndingInventory.inventory_date.asc()).all()

        if not inventories:
            flash(f'No InvenSync data found for {store.name} in the selected range', category='warning')
            return redirect(url_for('admin.invensync'))

        # Collect all items from all inventories, sorted by date then product
        all_items = []
        for inv in inventories:
            items = DailyEndingInventoryItem.query.filter_by(inventory_id=inv.id).order_by(DailyEndingInventoryItem.product_description.asc()).all()
            for item in items:
                all_items.append({
                    'inventory_date': inv.inventory_date,
                    'item': item
                })

        config, config_data = _get_global_invensync_config()

        # Create Excel workbook
        wb = Workbook()
        ws = wb.active
        ws.title = f"InvenSync {store.name}"

        title_font = Font(name="Calibri", size=14, bold=True, color="1E293B")
        sub_font = Font(name="Calibri", size=10, italic=True, color="64748B")
        header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="047857", end_color="047857", fill_type="solid")
        data_font = Font(name="Calibri", size=10, color="0F172A")
        money_font = Font(name="Calibri", size=10, color="0F172A")
        green_font = Font(name="Calibri", size=10, color="059669", bold=True)
        red_font = Font(name="Calibri", size=10, color="DC2626", bold=True)

        # Title
        if export_type == 'single':
            title_text = f"INVEN SYNC EXPORT - {store.name}"
            meta_text = f"Date: {start_date.strftime('%B %d, %Y')} | Store: {store.name} (ID: {store.id}) | Cluster: {store.cluster.name if store.cluster else 'Unassigned'}"
        elif export_type == 'range':
            title_text = f"INVEN SYNC EXPORT - {store.name}"
            meta_text = f"Date Range: {start_date.strftime('%B %d, %Y')} to {end_date.strftime('%B %d, %Y')} | Store: {store.name} (ID: {store.id}) | Cluster: {store.cluster.name if store.cluster else 'Unassigned'}"
        else:
            title_text = f"INVEN SYNC EXPORT - {store.name} (ALL DATES)"
            meta_text = f"All Available Dates | Store: {store.name} (ID: {store.id}) | Cluster: {store.cluster.name if store.cluster else 'Unassigned'}"

        ws.append([title_text])
        ws.cell(row=1, column=1).font = title_font

        # Meta info
        ws.append([meta_text])
        ws.cell(row=2, column=1).font = sub_font
        ws.append([])

        # Headers - add Date column for range/all exports
        if export_type in ('range', 'all'):
            headers = [
                'Date', 'Product Code', 'Product', 'Category',
                'Beginning', 'Delivery', 'Trans-In', 'BO', 'Adv Del', 'Starlink Sold',
                'Trans-Out', 'Waste Qty', 'Waste Amt', 'CSI', 'Sold',
                'Ending D+5', 'Ending D+4', 'Ending D+3',
                'Total Ending', 'Total Peso SRP', 'Theo Ending',
                'Variance Qty', 'Variance Peso', 'Remarks'
            ]
        else:
            headers = [
                'Product Code', 'Product', 'Category',
                'Beginning', 'Delivery', 'Trans-In', 'BO', 'Adv Del', 'Starlink Sold',
                'Trans-Out', 'Waste Qty', 'Waste Amt', 'CSI', 'Sold',
                'Ending D+5', 'Ending D+4', 'Ending D+3',
                'Total Ending', 'Total Peso SRP', 'Theo Ending',
                'Variance Qty', 'Variance Peso', 'Remarks'
            ]
        ws.append(headers)
        for col in range(1, len(headers) + 1):
            c = ws.cell(row=4, column=col)
            c.font = header_font
            c.fill = header_fill

        # Data rows
        has_date_col = export_type in ('range', 'all')
        date_col_idx = 1 if has_date_col else 0
        variance_col_idx = 20 if has_date_col else 19  # Variance Qty column index (0-based)

        for entry in all_items:
            inv_date = entry['inventory_date']
            item = entry['item']
            product = ProductMaster.query.get(item.product_master_id) if item.product_master_id else None
            
            row_data = []
            if has_date_col:
                row_data.append(inv_date.strftime('%Y-%m-%d'))
            row_data.extend([
                item.product_code or (product.code if product else ''),
                item.product_description,
                product.category if product else '',
                item.beginning_qty,
                item.delivery_qty,
                item.trans_in_qty,
                item.bo_qty,
                item.adv_del_qty,
                getattr(item, 'starlink_sold_qty', 0),
                item.trans_out_qty,
                item.wastage_qty,
                item.wastage_amount,
                item.csi_qty,
                item.quantity_sold,
                item.ending_d5_qty,
                item.ending_d4_qty,
                item.ending_d3_qty,
                item.total_ending_qty,
                item.total_peso_srp,
                item.theo_ending_qty,
                item.variance_qty,
                item.variance_peso,
                item.remarks or '',
            ])
            ws.append(row_data)
            
            row_num = ws.max_row
            for col_idx in range(1, len(headers) + 1):
                c = ws.cell(row=row_num, column=col_idx)
                # Date column and first 3 cols are text, monetary cols >= 16 (or 17 with date) are money
                money_start = 16 + date_col_idx
                c.font = data_font if col_idx < money_start else money_font
                if col_idx >= money_start:
                    c.number_format = '#,##0.00'
                # Color variance (Variance Qty)
                if col_idx == variance_col_idx + 1:  # 1-based index
                    if c.value is not None and c.value != 0:
                        c.font = red_font if c.value < 0 else green_font

        # Auto-adjust column widths
        for col in ws.columns:
            max_length = 0
            column = col[0].column_letter
            for cell in col:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 40)
            ws.column_dimensions[column].width = adjusted_width

        output = io.BytesIO()
        wb.save(output)
        output.seek(0)

        if export_type == 'single':
            filename = f'InvenSync_{store.name}_{start_date.strftime("%Y-%m-%d")}.xlsx'
        elif export_type == 'range':
            filename = f'InvenSync_{store.name}_{start_date.strftime("%Y-%m-%d")}_to_{end_date.strftime("%Y-%m-%d")}.xlsx'
        else:
            filename = f'InvenSync_{store.name}_All_Dates.xlsx'
        return send_file(
            output,
            as_attachment=True,
            download_name=filename,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
    except Exception as e:
        import traceback
        current_app.logger.error(f"Error in export_invensync_store_excel: {e}\n{traceback.format_exc()}")
        flash(f'Error exporting data: {str(e)}', category='error')
        return redirect(url_for('admin.invensync'))

@admin.route('/admin/oracle')
@login_required
def admin_oracle():
    if current_user.role not in ('Superadmin', 'Admin', 'General Manager', 'Auditor', 'Area Manager', 'Operations Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    from datetime import date
    from .views import _apply_store_scope_filter, _get_team_name

    all_clusters = (
        Cluster.query
        .options(selectinload(Cluster.stores).selectinload(Store.manager))
        .order_by(Cluster.name.asc())
        .all()
    )

    scoped = []
    for item in all_clusters:
        item_stores = _apply_store_scope_filter(list(item.stores), request)
        if item_stores:
            scoped.append((item, item_stores))

    if not scoped:
        flash('No clusters with accessible stores were found.', category='error')
        return redirect(url_for('views.home'))

    requested_id = request.args.get('cluster_id', type=int)
    cluster, cluster_stores = next(
        ((c, s) for c, s in scoped if c.id == requested_id),
        scoped[0],
    )
    stores = sorted(cluster_stores, key=lambda s: (s.name or '').lower())
    store_ids = [int(s.id) for s in stores]

    products = ProductMaster.query.order_by(ProductMaster.description.asc()).all()

    buffers_map = {}
    buffer_fields = ('buffer_pct', 'buffer_percent', 'buffer', 'percentage', 'pct')
    for row in StoreProductBuffer.query.filter(StoreProductBuffer.store_id.in_(store_ids)).all():
        field = next((f for f in buffer_fields if hasattr(row, f)), None)
        value = getattr(row, field) if field else None
        if value is not None:
            buffers_map.setdefault(int(row.store_id), {})[int(row.product_id)] = float(value)

    # Fetch and serialize Oracle orders for this cluster's stores
    from .models import OracleOrder
    from sqlalchemy.orm import joinedload
    oracle_orders = (
        OracleOrder.query
        .options(
            joinedload(OracleOrder.creator),
            joinedload(OracleOrder.product),
            joinedload(OracleOrder.store)
        )
        .filter(OracleOrder.store_id.in_(store_ids) if store_ids else db.false())
        .order_by(OracleOrder.created_at.desc())
        .all()
    )

    def serialize_oracle_order(order):
        creator = order.creator
        store = order.store
        # reviewer relationship removed - looked up from reviewed_by integer
        reviewer = User.query.get(order.reviewed_by) if order.reviewed_by else None
        reviewer_name = reviewer.full_name or reviewer.username if reviewer else ''
        approver = User.query.get(order.approved_by) if order.approved_by else None
        approver_name = approver.full_name or approver.username if approver else ''
        return {
            'id': order.id,
            'orderDate': order.order_date.isoformat(),
            'deliveryDate': order.delivery_date.isoformat(),
            'storeId': order.store_id,
            'storeName': store.name if store else '',
            'productId': order.product_id,
            'productName': order.product.description if order.product else str(order.product_id),
            'suggested': order.suggested_qty,
            'minSug': order.min_suggested_qty,
            'maxSug': order.max_suggested_qty,
            'finalOrder': order.quantity,
            'totalCost': order.quantity * float(order.product.tp or 0) if order.product else 0,
            'unitCost': float(order.product.tp or 0) if order.product else 0,
            'manager': creator.full_name or creator.username if creator else '',
            'timestamp': order.created_at.isoformat() if order.created_at else '',
            'status': (order.status or 'pending').lower(),
            'reviewer': reviewer_name,
            'reviewedAt': order.reviewed_at.isoformat() if order.reviewed_at else '',
            'approvedBy': approver_name,
            'rejectionReason': order.rejection_reason or '',
            'approvalComment': order.approval_comment or '',
        }

    serialized_oracle_orders = [serialize_oracle_order(order) for order in oracle_orders]
    oracle_pending_approvals = [item for item in serialized_oracle_orders if item['status'] == 'pending']
    oracle_approval_history = [item for item in serialized_oracle_orders if item['status'] in ('approved', 'rejected') and item['reviewedAt']]

    can_approve = current_user.role in ('Superadmin', 'Admin', 'General Manager', 'Area Manager', 'Operations Manager')

    return render_template(
        'admin/oracle.html',
        user=current_user,
        admin_shell=True,
        cluster=cluster,
        stores=stores,
        products=products,
        buffers_map=buffers_map,
        can_approve_oracle_orders=can_approve,
        oracle_pending_approvals=oracle_pending_approvals,
        oracle_approval_history=oracle_approval_history,
        selected_date=request.args.get('date') or date.today().isoformat(),
        cluster_sidebar_cluster_id=cluster.id,
    )

@admin.route('/admin/invensync/config', methods=['POST'])
@login_required
def update_invensync_config():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'success': False, 'message': 'Access denied.'}), 403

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

        return jsonify({'success': True, 'message': 'Global Invensync settings updated.'})
    except Exception as exc:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(exc)}), 500


@admin.route('/admin/invensync/store-config', methods=['POST'])
@login_required
def update_store_invensync_config():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'success': False, 'message': 'Access denied.'}), 403

    try:
        data = request.get_json(force=True) or {}
        store_id = int(data.get('store_id', 0) or 0)
        store = Store.query.get(store_id)
        if not store:
            return jsonify({'success': False, 'message': 'Store not found.'}), 404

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

        return jsonify({
            'success': True,
            'message': msg,
            'store_config': store_cfg,
            'auto_relock_columns': newly_scheduled,
        })
    except (TypeError, ValueError):
        return jsonify({'success': False, 'message': 'Select a valid store.'}), 400
    except Exception as exc:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(exc)}), 500


@admin.route('/admin/invensync/inventory-correction', methods=['POST'])
@login_required
def save_invensync_inventory_correction():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'success': False, 'message': 'Access denied.'}), 403

    editable_fields = {
        'beginning_qty', 'delivery_qty', 'trans_in_qty', 'bo_qty',
        'adv_del_qty', 'starlink_sold_qty', 'trans_out_qty', 'wastage_qty', 'csi_qty',
        'quantity_sold', 'ending_d5_qty', 'ending_d4_qty',
        'ending_d3_qty', 'remarks', 'final_order_qty',
    }
    numeric_fields = editable_fields - {'remarks'}
    nullable_numeric_fields = {'final_order_qty', 'quantity_sold'}
    
    try:
        data = request.get_json(force=True) or {}
        inventory_id = int(data.get('inventory_id', 0) or 0)
        inventory = DailyEndingInventory.query.get(inventory_id)
        if not inventory:
            return jsonify({'success': False, 'message': 'Inventory not found.'}), 404

        changes = data.get('changes', [])
        if not isinstance(changes, list) or not changes:
            return jsonify({'success': False, 'message': 'No changes were submitted.'}), 400

        changed_items = {}
        audit_changes = []
        for change in changes:
            field = str(change.get('field', '')).strip()
            if field not in editable_fields and current_user.role not in ('Superadmin', 'Admin'):
                return jsonify({'success': False, 'message': f'{field or "Unknown field"} cannot be edited.'}), 400

            item_id = int(change.get('item_id', 0) or 0)
            item = DailyEndingInventoryItem.query.filter_by(
                id=item_id,
                inventory_id=inventory.id,
            ).first()
            if not item:
                return jsonify({'success': False, 'message': 'An inventory item was not found.'}), 404


            old_value = getattr(item, field)
            if field in numeric_fields:
                raw_value = change.get('value')
                if raw_value is None or str(raw_value).strip() == '':
                    new_value = None if field in nullable_numeric_fields else 0
                else:
                    new_value = int(float(raw_value))
            else:
                new_value = str(change.get('value') or '').strip()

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

        # Keep totals, theoretical inventory, and variances consistent.
        from .views import _recalculate_inventory_item
        for item in changed_items.values():
            _recalculate_inventory_item(item)

        log_audit_event(
            action='UPDATE',
            entity_type='InvenSync Admin Correction',
            entity_id=inventory.id,
            details={
                'store_id': inventory.store_id,
                'inventory_date': str(inventory.inventory_date),
                'changes': audit_changes,
            },
        )
        db.session.commit()
        return jsonify({
            'success': True,
            'message': f'{len(audit_changes)} inventory cell change(s) saved.',
        })
    except (TypeError, ValueError):
        db.session.rollback()
        return jsonify({'success': False, 'message': 'Enter a valid whole number.'}), 400
    except Exception as exc:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(exc)}), 500


@admin.route('/admin/invensync/unlock-scope', methods=['POST'])
@login_required
def update_invensync_unlock_scope():
    """Persist admin unlock/lock scope for a selected store/date inventory page."""
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'success': False, 'message': 'Access denied.'}), 403

    try:
        data = request.get_json(force=True) or {}
        inventory_id = int(data.get('inventory_id', 0) or 0)
        action = str(data.get('action') or '').strip().lower()
        scope = str(data.get('scope') or '').strip().lower()
        raw_cells = data.get('cells', [])

        if action not in ('unlock', 'lock') or scope not in ('all', 'cells'):
            return jsonify({'success': False, 'message': 'Invalid lock action.'}), 400

        inventory = DailyEndingInventory.query.get(inventory_id)
        if not inventory:
            return jsonify({'success': False, 'message': 'Inventory not found.'}), 404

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

        config, config_data = _get_global_invensync_config()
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
                return jsonify({'success': False, 'message': 'No valid cells selected.'}), 400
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

        # Purge unlock entries older than 30 days to prevent config bloat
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

        log_audit_event(
            action=f'admin.invensync.{action}_{scope}',
            entity_type='DailyEndingInventory',
            entity_id=inventory.id,
            details={
                'store_id': inventory.store_id,
                'inventory_date': date_key,
                'scope': scope,
                'cell_count': len(normalized_cells),
            },
            commit=True,
        )

        message = (
            'All InvenSync cells are now unlocked for this store/date.'
            if action == 'unlock' and scope == 'all'
            else 'All InvenSync cells are now locked again for this store/date.'
            if action == 'lock' and scope == 'all'
            else f'{len(normalized_cells)} selected cell(s) {"unlocked" if action == "unlock" else "locked"} for this store/date.'
        )
        return jsonify({'success': True, 'message': message})
    except (TypeError, ValueError):
        return jsonify({'success': False, 'message': 'Invalid unlock request.'}), 400
    except Exception as exc:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(exc)}), 500


@admin.route('/admin/invensync/force-beginning', methods=['POST'])
@login_required
def force_invensync_beginning():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'success': False, 'message': 'Access denied.'}), 403

    try:
        data = request.get_json(force=True) or {}
        store_id = int(data.get('store_id', 0) or 0)
        store = Store.query.get(store_id)
        if not store:
            return jsonify({'success': False, 'message': 'Store not found.'}), 404

        config, config_data = _get_global_invensync_config()
        forced_ids = {
            int(item) for item in config_data.get('force_beginning_store_ids', [])
            if str(item).isdigit()
        }
        forced_ids.add(store_id)
        config_data['force_beginning_store_ids'] = sorted(forced_ids)
        config.config_data = json.dumps(config_data)
        db.session.commit()
        return jsonify({
            'success': True,
            'message': f'Beginning entry enabled for {store.name}. It will turn off after Beginning is saved.'
        })
    except (TypeError, ValueError):
        return jsonify({'success': False, 'message': 'Select a valid store.'}), 400
    except Exception as exc:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(exc)}), 500


@admin.route('/admin/invensync/backfill-pos-sold', methods=['POST'])
@login_required
def backfill_pos_sold():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'success': False, 'message': 'Access denied.'}), 403

    try:
        from .views import backfill_pos_sold_from_staging
        result = backfill_pos_sold_from_staging(user_id=current_user.id)
        db.session.commit()
        return jsonify({
            'success': True,
            'message': (
                f'Backfill complete. {result["created"]} date(s) had PosSold created from staging. '
                f'{result["skipped"]} already had PosSold or had no data. '
                f'{result["total_staging"]} total staging record(s) checked.'
            ),
        })
    except Exception as exc:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(exc)}), 500


@admin.route('/admin/invensync/unfinalize', methods=['POST'])
@login_required
def unfinalize_inventory():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'success': False, 'message': 'Access denied.'}), 403

    try:
        data = request.get_json(force=True) or {}
        inventory_id = int(data.get('inventory_id', 0) or 0)
        if not inventory_id:
            return jsonify({'success': False, 'message': 'Missing inventory_id.'}), 400

        inventory = DailyEndingInventory.query.get(inventory_id)
        if not inventory:
            return jsonify({'success': False, 'message': 'Inventory record not found.'}), 404
        if not inventory.is_finalized:
            return jsonify({'success': False, 'message': 'This inventory is not finalized.'}), 400

        inventory.is_finalized = False
        inventory.finalized_at = None
        inventory.finalized_by = None

        config, config_data = _get_global_invensync_config()
        admin_unlocks = config_data.get('admin_unlocks', {})
        store_key = str(inventory.store_id)
        date_key = inventory.inventory_date.isoformat() if hasattr(inventory.inventory_date, 'isoformat') else str(inventory.inventory_date)
        if store_key in admin_unlocks and isinstance(admin_unlocks[store_key], dict):
            admin_unlocks[store_key].pop(date_key, None)
            if not admin_unlocks[store_key]:
                del admin_unlocks[store_key]
        config.config_data = json.dumps(config_data)

        db.session.commit()
        return jsonify({
            'success': True,
            'message': f'Inventory for {inventory.inventory_date.strftime("%b %d, %Y")} has been unfinalized. Store can now edit and save.',
        })
    except Exception as exc:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(exc)}), 500


@admin.route('/admin/update-store-pricing', methods=['POST'], endpoint='update_store_pricing')
@login_required
def update_store_pricing():
    """Update store pricing tier (premium/non_premium)"""
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    
    try:
        data = request.get_json()
        store_id = data.get('store_id')
        tier = data.get('tier')
        
        if not store_id or tier not in ['5_percent', '10_percent', '30_percent']:
            return jsonify({'success': False, 'message': 'Invalid data'}), 400
        
        store = Store.query.get(store_id)
        if not store:
            return jsonify({'success': False, 'message': 'Store not found'}), 404
        
        # Update store group
        old_tier = store.store_group
        store.store_group = tier
        db.session.commit()
        
        # Log this action (don't let audit logging fail the update)
        try:
            log_audit_event(
                action='UPDATE_STORE_PRICING',
                entity_type='Store',
                entity_id=store.id,
                details=f'Changed store "{store.name}" pricing tier from {old_tier} to {tier}',
                actor_user=current_user.id
            )
        except Exception as audit_error:
            # Log audit error but don't fail the transaction
            print(f'Audit logging error: {audit_error}')
        
        return jsonify({'success': True, 'message': f'Updated to {tier}'})
    
    except Exception as e:
        db.session.rollback()
        import traceback
        error_trace = traceback.format_exc()
        print(f'Error updating store pricing: {error_trace}')
        return jsonify({'success': False, 'message': f'Server error: {str(e)}'}), 500


@admin.route('/admin/taf')
@login_required
def admin_taf():
    """Admin view for Transaction Activity Forms from all stores"""
    if current_user.role not in ('Superadmin', 'Admin', 'Auditor', 'Area Manager'):
        flash('Access denied.', category='error')
        return redirect(url_for('admin.dashboard'))

    # Get selected date (default to today)
    selected_date_str = request.args.get('date', '')
    if selected_date_str:
        try:
            selected_date = datetime.strptime(selected_date_str, '%Y-%m-%d').date()
        except ValueError:
            selected_date = date.today()
    else:
        selected_date = date.today()

    page = request.args.get('page', 1, type=int)
    search_query = (request.args.get('q') or '').strip()
    type_filter = (request.args.get('type') or '').strip().lower()
    status_filter = (request.args.get('status') or '').strip().lower()
    store_filter = (request.args.get('store') or '').strip().lower()

    transfer_query = TafTransfer.query.options(
        selectinload(TafTransfer.store),
        selectinload(TafTransfer.submitter)
    ).outerjoin(Store, TafTransfer.store_id == Store.id).filter(
        func.lower(func.trim(TafTransfer.transaction_type)) != 'charge slip'
    )

    if search_query:
        like_query = f'%{search_query.lower()}%'
        transfer_query = transfer_query.filter(or_(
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
        transfer_query = transfer_query.filter(func.lower(func.trim(TafTransfer.transaction_type)).in_(type_values))

    if status_filter:
        status_expression = func.lower(func.trim(TafTransfer.status))
        if status_filter == 'pending':
            transfer_query = transfer_query.filter(or_(
                status_expression == status_filter,
                TafTransfer.status.is_(None),
                func.trim(TafTransfer.status) == '',
            ))
        else:
            transfer_query = transfer_query.filter(status_expression == status_filter)

    if store_filter:
        transfer_query = transfer_query.filter(func.lower(func.trim(Store.name)) == store_filter)

    transfer_query = transfer_query.order_by(
        TafTransfer.transaction_date.desc(),
        TafTransfer.id.desc()
    )
    pagination = transfer_query.paginate(page=page, per_page=20, error_out=False)
    transfers = pagination.items
    base_count_query = TafTransfer.query.filter(
        func.lower(func.trim(TafTransfer.transaction_type)) != 'charge slip'
    )
    total_transfers = base_count_query.count()
    pending_transfers = base_count_query.filter(
        or_(
            func.lower(func.trim(TafTransfer.status)) == 'pending',
            TafTransfer.status.is_(None),
            func.trim(TafTransfer.status) == '',
        )
    ).count()

    # Get item counts for each transfer
    transfer_ids = [transfer.id for transfer in transfers]
    item_count_by_transfer = {}
    if transfer_ids:
        item_count_by_transfer = {
            int(transfer_id): int(item_count or 0)
            for transfer_id, item_count in (
                db.session.query(
                    TafTransferItem.transfer_id,
                    func.count(TafTransferItem.id),
                )
                .filter(TafTransferItem.transfer_id.in_(transfer_ids))
                .group_by(TafTransferItem.transfer_id)
                .all()
            )
        }

    return render_template(
        'admin/taf.html',
        user=current_user,
        transfers=transfers,
        item_count_by_transfer=item_count_by_transfer,
        selected_date=selected_date.strftime('%Y-%m-%d'),
        pagination=pagination,
        total_transfers=total_transfers,
        pending_transfers=pending_transfers,
        received_transfers=max(0, total_transfers - pending_transfers),
        filter_stores=Store.query.order_by(Store.name.asc()).all(),
        filters={
            'q': search_query,
            'type': type_filter,
            'status': status_filter,
            'store': store_filter,
        },
    )


def _recalculate_daily_inventory_item(item):
    from .views import _recalculate_inventory_item
    _recalculate_inventory_item(item)


def _find_or_create_inventory_item_for_product(inventory, product):
    inventory_item = DailyEndingInventoryItem.query.filter_by(
        inventory_id=inventory.id,
        product_master_id=product.id,
    ).first()
    if not inventory_item:
        inventory_item = DailyEndingInventoryItem(
            inventory_id=inventory.id,
            product_master_id=product.id,
            product_code=product.code,
            product_description=product.description,
            srp_price=Store.price_for_product(
                product,
                inventory.store.store_group if inventory.store else '10_percent',
            ),
        )
        db.session.add(inventory_item)
        db.session.flush()
    return inventory_item


def _non_wastage_taf_trans_out_quantity(store, transaction_date, item_name):
    if not store or not transaction_date or not item_name:
        return 0
    quantity = (
        db.session.query(func.coalesce(func.sum(TafTransferItem.quantity), 0))
        .join(TafTransfer, TafTransfer.id == TafTransferItem.transfer_id)
        .filter(TafTransfer.store_id == store.id)
        .filter(TafTransfer.transaction_date == transaction_date)
        .filter(TafTransferItem.item_name == item_name)
        .filter(func.lower(func.trim(TafTransfer.transaction_type)).in_([
            'product transfer',
            'egi plant transfer',
            'supplies transfer',
        ]))
        .scalar()
    )
    return int(quantity or 0)


def _clamp_taf_trans_out_without_wastage(store, transaction_date, item_name, current_qty, wastage_qty):
    expected_non_wastage_qty = _non_wastage_taf_trans_out_quantity(store, transaction_date, item_name)
    adjusted_qty = max(0, int(current_qty or 0) - int(wastage_qty or 0))
    return max(expected_non_wastage_qty, adjusted_qty)


def _sync_taf_wastage_inventory_for_store_date(store, transaction_date):
    from .views import _build_taf_wastage_quantity_by_master_id

    if not store or not transaction_date:
        return

    inventory = DailyEndingInventory.query.filter_by(
        store_id=store.id,
        inventory_date=transaction_date,
    ).first()
    if not inventory:
        inventory = DailyEndingInventory(
            store_id=store.id,
            inventory_date=transaction_date,
            created_by=current_user.id,
        )
        db.session.add(inventory)
        db.session.flush()

    wastage_by_master_id = _build_taf_wastage_quantity_by_master_id(store, transaction_date)
    for product_master_id, quantity in wastage_by_master_id.items():
        product = ProductMaster.query.get(product_master_id)
        if not product:
            continue
        inventory_item = _find_or_create_inventory_item_for_product(inventory, product)
        inventory_item.wastage_qty = max(0, int(quantity or 0))
        _recalculate_daily_inventory_item(inventory_item)


def _reverse_inventory_trans_quantities(transfer_record):
    from .models import DailyEndingInventory, DailyEndingInventoryItem
    from .views import _resolve_product_master_id, _find_or_create_inventory_item, _recalculate_inventory_item, _sync_taf_csi_inventory_for_store_date

    transaction_type = str(transfer_record.transaction_type or '').strip()
    transaction_date = transfer_record.transaction_date
    transfer_from = transfer_record.transfer_from
    transfer_to = transfer_record.transfer_to

    source_store = Store.query.filter_by(name=transfer_from).first() or transfer_record.store
    if transaction_type == 'Charge Slip':
        if source_store and transaction_date:
            charge_type = str(transfer_record.charge_type or 'Charge').strip()
            if charge_type == 'Spoilage':
                _sync_taf_wastage_inventory_for_store_date(source_store, transaction_date)
            else:
                _sync_taf_csi_inventory_for_store_date(source_store, transaction_date)
        return

    transfer_items = TafTransferItem.query.filter_by(transfer_id=transfer_record.id).all()

    if source_store:
        source_inventory = DailyEndingInventory.query.filter_by(
            store_id=source_store.id,
            inventory_date=transaction_date
        ).first()
        if source_inventory:
            for item in transfer_items:
                item_name = item.item_name
                quantity = item.quantity
                product_master_id = _resolve_product_master_id(item_name)
                source_inv_item = _find_or_create_inventory_item(
                    source_inventory, product_master_id, item_name
                )
                if transaction_type == 'Wastage Transfer':
                    source_inv_item.wastage_qty = max(0, (source_inv_item.wastage_qty or 0) - quantity)
                    source_inv_item.trans_out_qty = _clamp_taf_trans_out_without_wastage(
                        source_store, transaction_date, item_name,
                        source_inv_item.trans_out_qty, quantity,
                    )
                else:
                    source_inv_item.trans_out_qty = max(0, (source_inv_item.trans_out_qty or 0) - quantity)
                _recalculate_inventory_item(source_inv_item)

    if transaction_type == 'Product Transfer':
        dest_store = Store.query.filter_by(name=transfer_to).first()
        if dest_store:
            dest_inventory = DailyEndingInventory.query.filter_by(
                store_id=dest_store.id,
                inventory_date=transaction_date
            ).first()
            if dest_inventory:
                for item in transfer_items:
                    item_name = item.item_name
                    quantity = item.received_quantity if item.received_quantity is not None else item.quantity
                    product_master_id = _resolve_product_master_id(item_name)
                    dest_inv_item = _find_or_create_inventory_item(
                        dest_inventory, product_master_id, item_name
                    )
                    dest_inv_item.trans_in_qty = max(0, (dest_inv_item.trans_in_qty or 0) - quantity)
                    _recalculate_inventory_item(dest_inv_item)


def _apply_inventory_trans_quantities(transfer_record):
    from .views import _resolve_product_master_id, _find_or_create_inventory_item, _recalculate_inventory_item, _sync_taf_csi_inventory_for_store_date

    transaction_type = str(transfer_record.transaction_type or '').strip()
    source_store = Store.query.filter_by(name=transfer_record.transfer_from).first() or transfer_record.store

    if transaction_type == 'Charge Slip':
        if source_store and transfer_record.transaction_date:
            charge_type = str(transfer_record.charge_type or 'Charge').strip()
            if charge_type == 'Spoilage':
                _sync_taf_wastage_inventory_for_store_date(source_store, transfer_record.transaction_date)
            else:
                _sync_taf_csi_inventory_for_store_date(source_store, transfer_record.transaction_date)
        return

    source_inventory = DailyEndingInventory.query.filter_by(
        store_id=source_store.id,
        inventory_date=transfer_record.transaction_date,
    ).first() if source_store else None

    destination_store = Store.query.filter_by(name=transfer_record.transfer_to).first()
    destination_inventory = DailyEndingInventory.query.filter_by(
        store_id=destination_store.id,
        inventory_date=transfer_record.transaction_date,
    ).first() if destination_store and transaction_type == 'Product Transfer' else None

    if transaction_type == 'Wastage Transfer':
        _sync_taf_wastage_inventory_for_store_date(source_store, transfer_record.transaction_date)
        return

    for transfer_item in transfer_record.items:
        if source_inventory:
            product_master_id = _resolve_product_master_id(transfer_item.item_name)
            source_item = _find_or_create_inventory_item(
                source_inventory, product_master_id, transfer_item.item_name
            )
            source_item.trans_out_qty = (source_item.trans_out_qty or 0) + int(transfer_item.quantity or 0)
            _recalculate_inventory_item(source_item)

        if destination_inventory:
            product_master_id = _resolve_product_master_id(transfer_item.item_name)
            destination_item = _find_or_create_inventory_item(
                destination_inventory, product_master_id, transfer_item.item_name
            )
            received_qty = transfer_item.received_quantity
            quantity = int(received_qty if received_qty is not None else transfer_item.quantity or 0)
            destination_item.trans_in_qty = (destination_item.trans_in_qty or 0) + quantity
            _recalculate_inventory_item(destination_item)


@admin.route('/admin/taf/edit/<int:transfer_id>', methods=['GET', 'POST'])
@login_required
def admin_edit_taf(transfer_id):
    if current_user.role not in ('Superadmin', 'Admin', 'Inventory Staff'):
        flash('Access denied.', category='error')
        return redirect(url_for('admin.dashboard'))

    transfer = TafTransfer.query.options(selectinload(TafTransfer.items)).get_or_404(transfer_id)
    if request.method == 'POST':
        try:
            from .views import _sync_taf_csi_inventory_for_store_date

            old_store = transfer.store or Store.query.filter_by(name=transfer.transfer_from).first()
            old_date = transfer.transaction_date
            old_charge_type = str(transfer.charge_type or 'Charge').strip()
            old_transaction_type = str(transfer.transaction_type or '').strip()

            _reverse_inventory_trans_quantities(transfer)
            transfer.transaction_date = datetime.strptime(request.form['transaction_date'], '%Y-%m-%d').date()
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

            # Sync old store/date/type inventory if date or type changed
            if old_transaction_type == 'Charge Slip' and old_store and old_date:
                if old_date != transfer.transaction_date or old_charge_type != transfer.charge_type or transfer.transaction_type != 'Charge Slip':
                    if old_charge_type == 'Spoilage':
                        _sync_taf_wastage_inventory_for_store_date(old_store, old_date)
                    else:
                        _sync_taf_csi_inventory_for_store_date(old_store, old_date)

            _apply_inventory_trans_quantities(transfer)
            log_audit_event(
                action='taf.edit', entity_type='TafTransfer', entity_id=transfer.id,
                reason=f'Admin edited TAF transfer {transfer.control_no}',
                details={'control_no': transfer.control_no, 'item_count': len(item_names)},
            )
            db.session.commit()
            flash('TAF updated successfully.', category='success')
            if transfer.transaction_type == 'Charge Slip':
                return redirect(url_for('admin.admin_charge_slips'))
            return redirect(url_for('admin.admin_taf'))
        except Exception as exc:
            db.session.rollback()
            flash(f'Unable to update TAF: {str(exc)}', category='error')

    product_rows = (
        ProductMaster.query
        .filter(ProductMaster.description.isnot(None))
        .order_by(ProductMaster.description.asc())
        .all()
    )
    product_names = []
    product_price_map = {}
    store_obj = transfer.store or Store.query.filter_by(name=transfer.transfer_from).first()
    store_group = store_obj.store_group if store_obj else '10_percent'
    for row in product_rows:
        p_name = str(getattr(row, 'description', '') or '').strip()
        if not p_name:
            continue
        if p_name not in product_names:
            product_names.append(p_name)
        price_val = Store.price_for_product(row, store_group)
        if price_val is None or price_val == 0.0:
            price_val = getattr(row, 'tp', 0.0)
        product_price_map[p_name] = float(price_val or 0.0)

    return render_template(
        'admin/taf_edit.html',
        user=current_user,
        transfer=transfer,
        stores=Store.query.order_by(Store.name.asc()).all(),
        product_names=product_names,
        product_price_map=product_price_map,
    )


@admin.route('/admin/taf/delete/<int:transfer_id>', methods=['POST'])
@login_required
def admin_delete_taf(transfer_id):
    """Delete a TAF transfer and reverse inventory changes"""
    if current_user.role not in ('Superadmin', 'Admin', 'Inventory Staff'):
        return jsonify({'success': False, 'error': 'Access denied.'}), 403

    try:
        from .views import _sync_taf_csi_inventory_for_store_date

        # Get the transfer record
        transfer = TafTransfer.query.get_or_404(transfer_id)
        store = transfer.store or Store.query.filter_by(name=transfer.transfer_from).first()
        trans_date = transfer.transaction_date
        charge_type = str(transfer.charge_type or 'Charge').strip()
        transaction_type = str(transfer.transaction_type or '').strip()
        
        # For non-Charge-Slip transfers, reverse inventory before deleting record
        if transaction_type != 'Charge Slip':
            _reverse_inventory_trans_quantities(transfer)
        
        # Log the deletion
        log_audit_event(
            action='taf.delete',
            entity_type='TafTransfer',
            entity_id=transfer.id,
            reason=f'Admin deleted TAF transfer {transfer.control_no}',
            details={
                'control_no': transfer.control_no,
                'transaction_type': transfer.transaction_type,
                'store_id': transfer.store_id,
                'transaction_date': transfer.transaction_date.strftime('%Y-%m-%d') if transfer.transaction_date else None,
            },
        )
        
        # Delete the transfer (cascade will delete items)
        db.session.delete(transfer)
        db.session.commit()

        # If Charge Slip, reconcile InvenSync after deletion from DB
        if transaction_type == 'Charge Slip' and store and trans_date:
            if charge_type == 'Spoilage':
                _sync_taf_wastage_inventory_for_store_date(store, trans_date)
            else:
                _sync_taf_csi_inventory_for_store_date(store, trans_date)
            db.session.commit()
        
        return jsonify({
            'success': True,
            'message': f'Transfer {transfer.control_no} deleted successfully'
        })
    except Exception as e:
        db.session.rollback()
        import traceback
        error_trace = traceback.format_exc()
        print(f'Error deleting TAF: {error_trace}')
        return jsonify({'success': False, 'error': f'Failed to delete transfer: {str(e)}'}), 500


@admin.route('/admin/charge-slips')
@admin.route('/admin/charge-slip')
@login_required
def admin_charge_slips():
    if current_user.role not in ('Superadmin', 'Admin', 'Inventory Staff'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    selected_date_str = (request.args.get('date') or '').strip()
    selected_date = None
    if selected_date_str:
        try:
            selected_date = datetime.strptime(selected_date_str, '%Y-%m-%d').date()
        except ValueError:
            selected_date = None

    page = request.args.get('page', 1, type=int)
    search_query = (request.args.get('q') or '').strip()
    charge_type_filter = (request.args.get('charge_type') or '').strip().lower()
    status_filter = (request.args.get('status') or '').strip().lower()
    store_filter = (request.args.get('store') or '').strip().lower()

    query = TafTransfer.query.options(
        selectinload(TafTransfer.store),
        selectinload(TafTransfer.submitter)
    ).outerjoin(Store, TafTransfer.store_id == Store.id).filter(
        func.lower(func.trim(TafTransfer.transaction_type)) == 'charge slip'
    )

    if selected_date:
        query = query.filter(TafTransfer.transaction_date == selected_date)

    if search_query:
        like_query = f'%{search_query.lower()}%'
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
        status_expression = func.lower(func.trim(TafTransfer.status))
        if status_filter == 'pending':
            query = query.filter(or_(
                status_expression == status_filter,
                TafTransfer.status.is_(None),
                func.trim(TafTransfer.status) == '',
            ))
        else:
            query = query.filter(status_expression == status_filter)

    if store_filter:
        query = query.filter(func.lower(func.trim(Store.name)) == store_filter)

    query = query.order_by(
        TafTransfer.transaction_date.desc(),
        TafTransfer.id.desc()
    )

    pagination = query.paginate(page=page, per_page=20, error_out=False)
    charge_slips = pagination.items

    transfer_ids = [slip.id for slip in charge_slips]
    item_count_by_transfer = {}
    if transfer_ids:
        item_count_by_transfer = {
            int(transfer_id): int(item_count or 0)
            for transfer_id, item_count in (
                db.session.query(
                    TafTransferItem.transfer_id,
                    func.count(TafTransferItem.id),
                )
                .filter(TafTransferItem.transfer_id.in_(transfer_ids))
                .group_by(TafTransferItem.transfer_id)
                .all()
            )
        }

    all_charge_slips = TafTransfer.query.filter(
        func.lower(func.trim(TafTransfer.transaction_type)) == 'charge slip'
    ).all()

    total_count = len(all_charge_slips)
    total_net_amount = sum(float(slip.net_total or slip.grand_total or 0.0) for slip in all_charge_slips)
    total_spoilage_count = sum(1 for slip in all_charge_slips if str(slip.charge_type or '').strip().lower() == 'spoilage')

    return render_template(
        'admin/charge_slips.html',
        user=current_user,
        charge_slips=charge_slips,
        item_count_by_transfer=item_count_by_transfer,
        selected_date=selected_date.strftime('%Y-%m-%d') if selected_date else '',
        pagination=pagination,
        total_count=total_count,
        total_net_amount=total_net_amount,
        total_spoilage_count=total_spoilage_count,
        filter_stores=Store.query.order_by(Store.name.asc()).all(),
        filters={
            'date': selected_date_str,
            'q': search_query,
            'charge_type': charge_type_filter,
            'status': status_filter,
            'store': store_filter,
        },
    )


# ================================================
# Supply Management (admin side)
# ================================================

@admin.route('/admin/supply')
@login_required
def supply_management():
    if current_user.role not in ('Superadmin', 'Admin'):
        flash('Access denied.', category='error')
        return redirect(url_for('views.home'))

    active_tab = (request.args.get('tab') or 'requests').strip()
    if active_tab not in ('requests', 'items'):
        active_tab = 'requests'

    status_filter = (request.args.get('status') or '').strip()
    q = (request.args.get('q') or '').strip()
    category_filter = (request.args.get('category') or '').strip()

    requests_query = SupplyRequest.query.options(selectinload(SupplyRequest.items))
    if status_filter in ('Pending', 'Approved', 'Rejected'):
        requests_query = requests_query.filter(SupplyRequest.status == status_filter)
    if q:
        pattern = f'%{q}%'
        requests_query = requests_query.filter(
            or_(
                SupplyRequest.request_no.ilike(pattern),
                SupplyRequest.store_name.ilike(pattern),
            )
        )

    all_requests = (
        requests_query
        .order_by(SupplyRequest.created_at.desc(), SupplyRequest.id.desc())
        .limit(500)
        .all()
    )
    pending_count = SupplyRequest.query.filter_by(status='Pending').count()

    items_query = SupplyItem.query
    if category_filter:
        items_query = items_query.filter(SupplyItem.category == category_filter)
    if q:
        pattern = f'%{q}%'
        items_query = items_query.filter(
            or_(
                SupplyItem.item_name.ilike(pattern),
                SupplyItem.category.ilike(pattern),
            )
        )

    all_items = items_query.order_by(SupplyItem.category.asc(), SupplyItem.item_name.asc()).all()
    categories = [c[0] for c in db.session.query(SupplyItem.category).distinct().order_by(SupplyItem.category.asc()).all()]

    return render_template(
        'admin/supply_management.html',
        user=current_user,
        requests=all_requests,
        items=all_items,
        categories=categories,
        active_tab=active_tab,
        status_filter=status_filter,
        category_filter=category_filter,
        search_query=q,
        pending_count=pending_count,
    )


@admin.route('/admin/supply-request/<int:request_id>/approve', methods=['POST'])
@login_required
def admin_approve_supply_request(request_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'success': False, 'error': 'Access denied.'}), 403

    supply_request = SupplyRequest.query.options(selectinload(SupplyRequest.items)).get_or_404(request_id)
    if supply_request.status != 'Pending':
        return jsonify({'success': False, 'error': f'This request is already {supply_request.status.lower()}.'}), 400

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
            'success': False,
            'error': 'Insufficient stock. Update the supply item stock first.',
            'insufficient_items': insufficient,
        }), 400

    try:
        for line in supply_request.items:
            if line.supply_item_id:
                item = SupplyItem.query.get(line.supply_item_id)
                if item:
                    item.available_stock = max(0, item.available_stock - line.quantity)

        supply_request.status = 'Approved'
        supply_request.approved_by = current_user.id
        supply_request.approved_at = func.now()

        log_audit_event(
            action='admin.supply_request.approve',
            entity_type='SupplyRequest',
            entity_id=supply_request.id,
            reason=f'Admin approved supply request {supply_request.request_no}',
            details={
                'request_no': supply_request.request_no,
                'store_id': supply_request.store_id,
                'store_name': supply_request.store_name,
                'items': len(supply_request.items),
            },
        )

        db.session.commit()
        return jsonify({
            'success': True,
            'message': f'Supply request {supply_request.request_no} approved. Stock updated.',
        })
    except Exception as e:
        db.session.rollback()
        print(f'Error approving supply request: {e}')
        return jsonify({'success': False, 'error': f'Failed to approve request: {str(e)}'}), 500


@admin.route('/admin/supply-request/<int:request_id>/reject', methods=['POST'])
@login_required
def admin_reject_supply_request(request_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'success': False, 'error': 'Access denied.'}), 403

    supply_request = SupplyRequest.query.get_or_404(request_id)
    if supply_request.status != 'Pending':
        return jsonify({'success': False, 'error': f'This request is already {supply_request.status.lower()}.'}), 400

    supply_request.status = 'Rejected'
    supply_request.rejected_by = current_user.id
    supply_request.rejected_at = func.now()

    log_audit_event(
        action='admin.supply_request.reject',
        entity_type='SupplyRequest',
        entity_id=supply_request.id,
        reason=f'Admin rejected supply request {supply_request.request_no}',
        details={
            'request_no': supply_request.request_no,
            'store_id': supply_request.store_id,
            'store_name': supply_request.store_name,
        },
    )

    db.session.commit()
    return jsonify({
        'success': True,
        'message': f'Supply request {supply_request.request_no} rejected.',
    })


@admin.route('/admin/supply-request/<int:request_id>/delete', methods=['POST'])
@login_required
def admin_delete_supply_request(request_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'success': False, 'error': 'Access denied.'}), 403

    supply_request = SupplyRequest.query.get_or_404(request_id)
    request_no = supply_request.request_no

    log_audit_event(
        action='admin.supply_request.delete',
        entity_type='SupplyRequest',
        entity_id=supply_request.id,
        reason=f'Admin deleted supply request {request_no}',
        details={
            'request_no': request_no,
            'store_id': supply_request.store_id,
            'store_name': supply_request.store_name,
            'status': supply_request.status,
        },
    )

    db.session.delete(supply_request)
    db.session.commit()
    return jsonify({'success': True, 'message': f'Supply request {request_no} deleted.'})


# ================================================
# Supply Items masterlist (admin side)
# ================================================

@admin.route('/admin/supply-items/create', methods=['POST'])
@login_required
def admin_create_supply_item():
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'success': False, 'error': 'Access denied.'}), 403

    data = request.get_json() or {}
    category = str(data.get('category') or '').strip()[:100]
    item_name = str(data.get('item_name') or '').strip()[:255]
    try:
        available_stock = max(0, int(data.get('available_stock') or 0))
    except (TypeError, ValueError):
        available_stock = 0

    if not category or not item_name:
        return jsonify({'success': False, 'error': 'Category and item name are required.'}), 400

    existing = SupplyItem.query.filter(
        SupplyItem.category == category,
        SupplyItem.item_name == item_name,
    ).first()
    if existing:
        return jsonify({'success': False, 'error': 'An item with this name already exists in this category.'}), 400

    item = SupplyItem(category=category, item_name=item_name, available_stock=available_stock)
    db.session.add(item)
    db.session.flush()

    log_audit_event(
        action='admin.supply_item.create',
        entity_type='SupplyItem',
        entity_id=item.id,
        reason=f'Admin created supply item {item_name}',
        details={'category': category, 'item_name': item_name, 'available_stock': available_stock},
    )

    db.session.commit()
    return jsonify({'success': True, 'message': f'Supply item "{item_name}" created.', 'id': item.id})


@admin.route('/admin/supply-items/<int:item_id>/update', methods=['POST'])
@login_required
def admin_update_supply_item(item_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'success': False, 'error': 'Access denied.'}), 403

    item = SupplyItem.query.get_or_404(item_id)
    data = request.get_json() or {}
    category = str(data.get('category') or '').strip()[:100]
    item_name = str(data.get('item_name') or '').strip()[:255]
    try:
        available_stock = max(0, int(data.get('available_stock') or 0))
    except (TypeError, ValueError):
        available_stock = 0

    if not category or not item_name:
        return jsonify({'success': False, 'error': 'Category and item name are required.'}), 400

    duplicate = SupplyItem.query.filter(
        SupplyItem.category == category,
        SupplyItem.item_name == item_name,
        SupplyItem.id != item.id,
    ).first()
    if duplicate:
        return jsonify({'success': False, 'error': 'An item with this name already exists in this category.'}), 400

    old_stock = item.available_stock
    item.category = category
    item.item_name = item_name
    item.available_stock = available_stock

    log_audit_event(
        action='admin.supply_item.update',
        entity_type='SupplyItem',
        entity_id=item.id,
        reason=f'Admin updated supply item {item_name}',
        details={
            'category': category,
            'item_name': item_name,
            'old_stock': old_stock,
            'new_stock': available_stock,
        },
    )

    db.session.commit()
    return jsonify({'success': True, 'message': f'Supply item "{item_name}" updated.'})


@admin.route('/admin/supply-items/<int:item_id>/delete', methods=['POST'])
@login_required
def admin_delete_supply_item(item_id):
    if current_user.role not in ('Superadmin', 'Admin'):
        return jsonify({'success': False, 'error': 'Access denied.'}), 403

    item = SupplyItem.query.get_or_404(item_id)
    item_name = item.item_name
    category = item.category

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
    return jsonify({'success': True, 'message': f'Supply item "{item_name}" deleted.'})





@admin.route('/admin/set_theme', methods=['POST'])
def themes():
    theme = request.form.get("theme")

    if 'theme' not in session:
        session['theme'] = theme

    session['theme'] = theme

    return theme

@admin.route('/store-manager/set_theme', methods=['POST'])
def themes_store():
    theme = request.form.get("theme")

    if 'theme' not in session:
        session['theme'] = theme

    session['theme'] = theme

    return theme
