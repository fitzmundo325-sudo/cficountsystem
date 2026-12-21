from . import db
from flask_login import UserMixin
from sqlalchemy.sql import func
from sqlalchemy import event
from decimal import Decimal, ROUND_HALF_UP

inventory_staff_store = db.Table(
    'inventory_staff_store',
    db.Column('user_id', db.Integer, db.ForeignKey('user.id'), primary_key=True),
    db.Column('store_id', db.Integer, db.ForeignKey('store.id'), primary_key=True),
)

area_manager_cluster = db.Table(
    'area_manager_cluster',
    db.Column('user_id', db.Integer, db.ForeignKey('user.id'), primary_key=True),
    db.Column('cluster_id', db.Integer, db.ForeignKey('cluster.id'), primary_key=True),
)

class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(100), unique=True)
    username = db.Column(db.String(100), unique=True)
    full_name = db.Column(db.String(100))
    role = db.Column(db.String(100))
    assigned_store_id = db.Column(db.Integer, db.ForeignKey('store.id'), nullable=True, index=True)
    date_added = db.Column(db.DateTime(timezone=True), default=func.now())
    last_activity_at = db.Column(db.DateTime(timezone=True), nullable=True, index=True)
    last_login_at = db.Column(db.DateTime(timezone=True), nullable=True)
    last_interaction_at = db.Column(db.DateTime(timezone=True), nullable=True)
    password = db.Column(db.String(100))
    assigned_store = db.relationship('Store', foreign_keys=[assigned_store_id], lazy=True)
    assigned_stores = db.relationship(
        'Store',
        secondary=inventory_staff_store,
        lazy=True,
        backref=db.backref('assigned_inventory_staff', lazy=True),
    )
    # Relationship for clusters managed by this user
    managed_clusters = db.relationship('Cluster', backref='manager', lazy=True)
    # Relationship for clusters assigned to this Area Manager
    assigned_clusters = db.relationship(
        'Cluster',
        secondary=area_manager_cluster,
        lazy=True,
        backref=db.backref('area_managers', lazy=True),
    )
    # Relationship for stores managed by this user
    managed_stores = db.relationship('Store', backref='manager', foreign_keys='Store.manager_id', lazy=True)

class Cluster(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True)
    description = db.Column(db.String(200))
    manager_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    date_added = db.Column(db.DateTime(timezone=True), default=func.now())
    # Relationship for stores in this cluster
    stores = db.relationship('Store', backref='cluster', lazy=True)

class Store(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))
    address = db.Column(db.String(200))
    store_group = db.Column(db.String(20), nullable=False, default='10_percent')
    is_one_year_already = db.Column(db.Boolean, default=False, nullable=False)
    cluster_id = db.Column(db.Integer, db.ForeignKey('cluster.id'), nullable=True)
    manager_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    date_added = db.Column(db.DateTime(timezone=True), default=func.now())
    # Relationship for daily reports
    daily_reports = db.relationship('DailyReport', backref='store', lazy=True)

    NON_PREMIUM_STORE_NAMES = {
        'burgos',
        'sm tacloban',
        'rob north',
        'rob tac',
        'palo',
        'dulag',
        'burauen',
        'tanauan',
        'abuyog',
        'kananga',
        'alang alang',
        'carigara',
        'airport',
    }

    @staticmethod
    def _normalize_store_name(name):
        return ' '.join((name or '').strip().lower().split())

    @classmethod
    def determine_store_group(cls, name):
        normalized_name = cls._normalize_store_name(name)
        if normalized_name in cls.NON_PREMIUM_STORE_NAMES:
            return '5_percent'
        return '10_percent'

    @staticmethod
    def pricing_rate(store_group):
        return {
            'non_premium': 0.05,
            'premium': 0.10,
            '5_percent': 0.05,
            '10_percent': 0.10,
            '30_percent': 0.30,
        }.get(str(store_group or '').lower(), 0.10)

    @classmethod
    def calculate_tier_price(cls, current_five_percent_price, store_group):
        five_percent_price = Decimal(str(current_five_percent_price or 0))
        rate = Decimal(str(cls.pricing_rate(store_group)))
        if rate == Decimal('0.05'):
            return float(five_percent_price)
        original_price = five_percent_price / Decimal('1.05')
        raw_price = original_price * (Decimal('1') + rate)
        rounded_price = (raw_price / Decimal('5')).quantize(Decimal('1'), rounding=ROUND_HALF_UP) * Decimal('5')
        return float(rounded_price)

    @classmethod
    def price_for_product(cls, product, store_group):
        """Calculate a tier price from SP_NP, the current 5% price."""
        five_percent_price = getattr(product, 'sp_np', None)
        if five_percent_price in (None, 0):
            five_percent_price = getattr(product, 'sp_p', None)
        return cls.calculate_tier_price(five_percent_price, store_group)


@event.listens_for(Store, 'before_insert')
def _set_store_group_before_insert(mapper, connection, target):
    target.store_group = Store.determine_store_group(target.name)

class DailyReport(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    store_id = db.Column(db.Integer, db.ForeignKey('store.id'), nullable=False)
    report_date = db.Column(db.Date, nullable=False)
    submitted_at = db.Column(db.DateTime(timezone=True), default=func.now())
    submitted_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    status = db.Column(db.String(20), default='Pending')  # Pending, Approved, Rejected
    
    # POS Sales
    pos_gross_sales = db.Column(db.Float(53), default=0.0)
    pos_net_sales = db.Column(db.Float(53), default=0.0)
    pos_tc = db.Column(db.Integer, default=0)
    pos_motif_breakdown_json = db.Column(db.Text, nullable=True)
    
    # CI Regular Sales
    ci_regular_gross_sales = db.Column(db.Float(53), default=0.0)
    ci_regular_net_sales = db.Column(db.Float(53), default=0.0)
    ci_tc = db.Column(db.Integer, default=0)
    
    # CI Details
    ci_number = db.Column(db.String(50))
    ci_sales_discount = db.Column(db.Float(53), default=0.0)
    
    # SGA (Should be in Net Sales)
    boothselling_sales = db.Column(db.Float(53), default=0.0)
    boothselling_tc = db.Column(db.Integer, default=0)
    bulk_order_sales = db.Column(db.Float(53), default=0.0)
    bulk_order_tc = db.Column(db.Integer, default=0)
    reseller_sales = db.Column(db.Float(53), default=0.0)
    reseller_tc = db.Column(db.Integer, default=0)
    tieup_sales = db.Column(db.Float(53), default=0.0)
    tieup_tc = db.Column(db.Integer, default=0)
    gow_sales = db.Column(db.Float(53), default=0.0)
    gow_tc = db.Column(db.Integer, default=0)
    ambulant_sales = db.Column(db.Float(53), default=0.0)
    ambulant_tc = db.Column(db.Integer, default=0)
    extended_hours_sales = db.Column(db.Float(53), default=0.0)
    extended_hours_tc = db.Column(db.Integer, default=0)
    
    # Aggregators (Should be in Net Sales)
    gds_sales = db.Column(db.Float(53), default=0.0)
    gds_tc = db.Column(db.Integer, default=0)
    grab_sales = db.Column(db.Float(53), default=0.0)
    grab_tc = db.Column(db.Integer, default=0)
    foodpanda_sales = db.Column(db.Float(53), default=0.0)
    foodpanda_tc = db.Column(db.Integer, default=0)
    paymaya_sales = db.Column(db.Float(53), default=0.0)
    paymaya_tc = db.Column(db.Integer, default=0)
    gcash_sales = db.Column(db.Float(53), default=0.0)
    gcash_tc = db.Column(db.Integer, default=0)
    
    # LDTS (Last Day To Sell) - Tomorrow
    ldts_gc = db.Column(db.Integer, default=0)
    ldts_rolls = db.Column(db.Integer, default=0)
    ldts_premium = db.Column(db.Integer, default=0)
    
    # Ending Inventory
    ending_inv_gc = db.Column(db.Integer, default=0)
    ending_inv_rolls = db.Column(db.Integer, default=0)
    ending_inv_premium = db.Column(db.Integer, default=0)
    ending_inv_slices = db.Column(db.Integer, default=0)
    ending_inv_mamon = db.Column(db.Integer, default=0)
    
    # Spoilage (Amount only)
    spoilage_gc = db.Column(db.Float(53), default=0.0)
    spoilage_rolls = db.Column(db.Float(53), default=0.0)
    spoilage_premium = db.Column(db.Float(53), default=0.0)
    spoilage_others = db.Column(db.Float(53), default=0.0)
    
    # Discount Monitoring
    senior_pwd_discount = db.Column(db.Float(53), default=0.0)
    promo_ldts_discount = db.Column(db.Float(53), default=0.0)
    bulk_orders_discount = db.Column(db.Float(53), default=0.0)
    
    # Calculated Spoilage
    total_net_spoilage = db.Column(db.Float(53), default=0.0)
    spoilage_percentage = db.Column(db.Float(53), default=0.0)
    mtd_percentage = db.Column(db.Float(53), default=0.0)
    
    # Relationship
    submitter = db.relationship('User', foreign_keys=[submitted_by])
    pos_sold_items = db.relationship('PosSold', backref='daily_report', lazy=True, cascade='all, delete-orphan')

    __table_args__ = (
        db.Index('ix_daily_report_store_date', 'store_id', 'report_date'),
        db.Index('ix_daily_report_store_status', 'store_id', 'status'),
    )


class PosSold(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    daily_report_id = db.Column(db.Integer, db.ForeignKey('daily_report.id'), nullable=False, index=True)
    product_name = db.Column(db.String(255), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=0)
    gross_sales = db.Column(db.Float(53), nullable=False, default=0.0)
    discount = db.Column(db.Float(53), nullable=False, default=0.0)
    net_sales = db.Column(db.Float(53), nullable=False, default=0.0)
    z_reading_image_path = db.Column(db.String(500), nullable=True)
    uploaded_at = db.Column(db.DateTime(timezone=True), default=func.now())

    __table_args__ = (
        db.Index('ix_pos_sold_report_product', 'daily_report_id', 'product_name'),
    )


class PosSoldStaging(db.Model):
    __tablename__ = 'pos_sold_staging'

    id = db.Column(db.Integer, primary_key=True)
    store_id = db.Column(db.Integer, db.ForeignKey('store.id'), nullable=False, index=True)
    report_date = db.Column(db.Date, nullable=False, index=True)
    items_json = db.Column(db.Text, nullable=False, default='[]')
    motif_breakdown_json = db.Column(db.Text, nullable=False, default='[]')
    z_reading_image_path = db.Column(db.String(500), nullable=True)
    saved_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    saved_at = db.Column(db.DateTime(timezone=True), default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), default=func.now(), onupdate=func.now())

    __table_args__ = (
        db.UniqueConstraint('store_id', 'report_date', name='uq_pos_sold_staging_store_date'),
    )


class PosSoldDraft(db.Model):
    __tablename__ = 'pos_sold_draft'

    id = db.Column(db.Integer, primary_key=True)
    store_id = db.Column(db.Integer, db.ForeignKey('store.id'), nullable=False, index=True)
    report_date = db.Column(db.Date, nullable=False, index=True)
    items_json = db.Column(db.Text, nullable=False, default='[]')
    scanned_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), default=func.now(), onupdate=func.now())

    __table_args__ = (
        db.UniqueConstraint('store_id', 'report_date', name='uq_pos_sold_draft_store_date'),
    )


class RsoDelivery(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    store_id = db.Column(db.Integer, db.ForeignKey('store.id'), nullable=False, index=True)
    report_date = db.Column(db.Date, nullable=False, index=True)
    rso_no = db.Column(db.String(255), nullable=True)
    product_name = db.Column(db.String(255), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=0)
    received_quantity = db.Column(db.Integer, nullable=True)
    uploaded_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    uploaded_at = db.Column(db.DateTime(timezone=True), default=func.now())
    delivery_reviewed_date = db.Column(db.Date, nullable=True, index=True)
    upload_source = db.Column(db.String(20), nullable=False, default='delivery', index=True)
    manual_note = db.Column(db.String(500), nullable=True)

    store = db.relationship('Store', backref='rso_deliveries')
    uploader = db.relationship('User', foreign_keys=[uploaded_by])

    __table_args__ = (
        db.Index('ix_rso_delivery_store_date', 'store_id', 'report_date'),
        db.Index('ix_rso_delivery_store_source', 'store_id', 'upload_source'),
        db.Index('ix_rso_delivery_uploaded_at', 'uploaded_at'),
    )


class RsoDeliveryDraft(db.Model):
    __tablename__ = 'rso_delivery_draft'

    id = db.Column(db.Integer, primary_key=True)
    store_id = db.Column(db.Integer, db.ForeignKey('store.id'), nullable=False, index=True)
    report_date = db.Column(db.Date, nullable=False, index=True)
    items_json = db.Column(db.Text, nullable=False, default='[]')
    upload_source = db.Column(db.String(20), nullable=True)
    upload_filename = db.Column(db.String(255), nullable=True)
    updated_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), default=func.now(), onupdate=func.now())

    store = db.relationship('Store')
    updater = db.relationship('User', foreign_keys=[updated_by])

    __table_args__ = (
        db.UniqueConstraint('store_id', 'report_date', name='uq_rso_delivery_draft_store_date'),
    )


class DeliveryReconciliation(db.Model):
    __tablename__ = 'delivery_reconciliation'

    id = db.Column(db.Integer, primary_key=True)
    store_id = db.Column(db.Integer, db.ForeignKey('store.id'), nullable=False, index=True)
    reconciliation_date = db.Column(db.Date, nullable=False, index=True)
    receipt_filename = db.Column(db.String(255), nullable=True)
    total_items = db.Column(db.Integer, nullable=False, default=0)
    matched_count = db.Column(db.Integer, nullable=False, default=0)
    short_count = db.Column(db.Integer, nullable=False, default=0)
    over_count = db.Column(db.Integer, nullable=False, default=0)
    status = db.Column(db.String(50), nullable=False, default='Reconciled')
    items_json = db.Column(db.Text, nullable=False, default='[]')
    reconciled_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    reconciled_at = db.Column(db.DateTime(timezone=True), default=func.now(), onupdate=func.now())

    store = db.relationship('Store')
    reconciler = db.relationship('User', foreign_keys=[reconciled_by])

    __table_args__ = (
        db.UniqueConstraint('store_id', 'reconciliation_date', name='uq_delivery_reconciliation_store_date'),
    )


class TafTransfer(db.Model):
    __tablename__ = 'taf_transfer'
    id = db.Column(db.Integer, primary_key=True)
    store_id = db.Column(db.Integer, db.ForeignKey('store.id'), nullable=False, index=True)
    transaction_date = db.Column(db.Date, nullable=False, index=True)
    control_no = db.Column(db.String(50), nullable=False, unique=True, index=True)
    transaction_type = db.Column(db.String(50), nullable=False, default='Product Transfer')
    transfer_from = db.Column(db.String(255), nullable=False)
    transfer_to = db.Column(db.String(255), nullable=False)
    prepared_by_name = db.Column(db.String(255), nullable=False)
    approved_by_name = db.Column(db.String(255), nullable=True)
    received_by_name = db.Column(db.String(255), nullable=True)
    customer_name = db.Column(db.String(255), nullable=True)
    charge_type = db.Column(db.String(50), nullable=True, default='Charge')
    discount_percent = db.Column(db.Float(53), nullable=False, default=0.0)
    net_total = db.Column(db.Float(53), nullable=False, default=0.0)
    received_date = db.Column(db.Date, nullable=True)
    status = db.Column(db.String(20), nullable=False, default='Pending')
    grand_total = db.Column(db.Float(53), nullable=False, default=0.0)
    submitted_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    validated_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    validated_at = db.Column(db.DateTime(timezone=True), nullable=True)
    receiver_live_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    receiver_live_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=func.now())

    store = db.relationship('Store', backref='taf_transfers')
    submitter = db.relationship('User', foreign_keys=[submitted_by])
    validator = db.relationship('User', foreign_keys=[validated_by])
    items = db.relationship(
        'TafTransferItem',
        backref='transfer',
        lazy=True,
        cascade='all, delete-orphan',
    )


class TafTransferItem(db.Model):
    __tablename__ = 'taf_transfer_item'
    id = db.Column(db.Integer, primary_key=True)
    transfer_id = db.Column(db.Integer, db.ForeignKey('taf_transfer.id'), nullable=False, index=True)
    item_name = db.Column(db.String(255), nullable=False)
    unit_cost = db.Column(db.Float(53), nullable=False, default=0.0)
    quantity = db.Column(db.Integer, nullable=False, default=0)
    received_quantity = db.Column(db.Integer, nullable=True)
    short_over_qty = db.Column(db.Integer, nullable=False, default=0)
    line_total = db.Column(db.Float(53), nullable=False, default=0.0)
    remarks = db.Column(db.String(255), nullable=True)


# Backward-compatible aliases for older imports/usages.
TafProductTransfer = TafTransfer
TafProductTransferItem = TafTransferItem


class ProductMaster(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.Integer, nullable=True, index=True)
    description = db.Column(db.String(255), nullable=False)
    category = db.Column(db.String(100), nullable=False, index=True)
    sub_category = db.Column(db.String(100), nullable=True, index=True)
    tp = db.Column(db.Float(53), nullable=True)
    sp_p = db.Column(db.Float(53), nullable=True)
    sp_np = db.Column(db.Float(53), nullable=True)
    shelf_life = db.Column(db.String(100), nullable=True)
    min_order = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.DateTime(timezone=True), default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), default=func.now(), onupdate=func.now())
    aliases = db.relationship('ProductAlias', backref='master_product', lazy=True, cascade='all, delete-orphan')

    __table_args__ = (
        db.CheckConstraint('min_order >= 1', name='ck_min_order_positive'),
    )


class ProductAlias(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    alias_name = db.Column(db.String(255), nullable=False)
    normalized_alias = db.Column(db.String(255), nullable=False, unique=True, index=True)
    product_master_id = db.Column(db.Integer, db.ForeignKey('product_master.id'), nullable=False, index=True)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=func.now())

    creator = db.relationship('User', foreign_keys=[created_by])


class MenuInventoryItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_name = db.Column(db.String(255), nullable=False)
    normalized_product_name = db.Column(db.String(255), nullable=False, unique=True, index=True)
    category = db.Column(db.String(100), nullable=False, default='Uncategorized', index=True)
    aliases_text = db.Column(db.Text, nullable=True)
    source = db.Column(db.String(30), nullable=False, default='master')
    created_at = db.Column(db.DateTime(timezone=True), default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), default=func.now(), onupdate=func.now())
    last_synced_at = db.Column(db.DateTime(timezone=True), default=func.now())

class StoreTarget(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    store_id = db.Column(db.Integer, db.ForeignKey('store.id'), nullable=False)
    target_date = db.Column(db.Date, nullable=False)
    target_net = db.Column(db.Float(53), default=0.0)
    gbi_target = db.Column(db.Float(53), default=0.0)
    last_year_net = db.Column(db.Float(53), default=0.0)
    uploaded_at = db.Column(db.DateTime(timezone=True), default=func.now())
    uploaded_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    
    # Relationships
    store = db.relationship('Store', backref='targets')
    uploader = db.relationship('User', foreign_keys=[uploaded_by])


class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    event_time = db.Column(db.DateTime(timezone=True), nullable=False, default=func.now(), index=True)
    actor_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True, index=True)
    actor_username = db.Column(db.String(100))
    action = db.Column(db.String(120), nullable=False, index=True)
    entity_type = db.Column(db.String(80), index=True)
    entity_id = db.Column(db.String(120))
    reason = db.Column(db.String(255))
    ip_address = db.Column(db.String(64))
    endpoint = db.Column(db.String(255))
    http_method = db.Column(db.String(10))
    details = db.Column(db.Text)
    previous_hash = db.Column(db.String(64))
    current_hash = db.Column(db.String(64), nullable=False, unique=True, index=True)

    actor = db.relationship('User', foreign_keys=[actor_user_id])


class AuditChainHead(db.Model):
    __tablename__ = 'audit_chain_head'
    id = db.Column(db.Integer, primary_key=True)
    version = db.Column(db.Integer, nullable=False, default=0)
    last_hash = db.Column(db.String(64))



class GlobalInvenSyncConfig(db.Model):
    __tablename__ = 'global_invensync_config'

    id = db.Column(db.Integer, primary_key=True)
    config_data = db.Column(db.Text, nullable=False, default='{}')
    created_at = db.Column(db.DateTime(timezone=True), default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), default=func.now(), onupdate=func.now())


class GlobalOracleConfig(db.Model):
    """Global Oracle calculation settings."""
    __tablename__ = 'global_oracle_config'

    id = db.Column(db.Integer, primary_key=True)
    lead_time = db.Column(db.Integer, nullable=False, default=1)
    default_buffer_pct = db.Column(db.Float(53), nullable=False, default=20.0)
    min_order_override = db.Column(db.Integer, nullable=True)  # Null = use product default
    created_at = db.Column(db.DateTime(timezone=True), default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), default=func.now(), onupdate=func.now())
    updated_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)

    updater = db.relationship('User', foreign_keys=[updated_by])

    __table_args__ = (
        db.CheckConstraint('lead_time >= 0 AND lead_time <= 30', name='ck_oracle_lead_time_range'),
        db.CheckConstraint('default_buffer_pct >= 0 AND default_buffer_pct <= 200', name='ck_oracle_buffer_pct_range'),
    )


class SystemSecret(db.Model):
    __tablename__ = 'system_secret'

    id = db.Column(db.Integer, primary_key=True)
    secret_value = db.Column(db.String(128), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=func.now())


class DailyEndingInventory(db.Model):
    """Daily Ending Inventory - Tracks inventory by product"""
    __tablename__ = 'daily_ending_inventory'
    id = db.Column(db.Integer, primary_key=True)
    store_id = db.Column(db.Integer, db.ForeignKey('store.id'), nullable=False, index=True)
    inventory_date = db.Column(db.Date, nullable=False, index=True)
    created_at = db.Column(db.DateTime(timezone=True), default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), default=func.now(), onupdate=func.now())


    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    is_finalized = db.Column(db.Boolean, nullable=False, default=False)
    finalized_at = db.Column(db.DateTime(timezone=True), nullable=True)
    finalized_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    is_beginning_finalized = db.Column(db.Boolean, nullable=False, default=False)
    beginning_finalized_at = db.Column(db.DateTime(timezone=True), nullable=True)
    beginning_finalized_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    
    # Relationships
    store = db.relationship('Store', backref='daily_ending_inventories')
    creator = db.relationship('User', foreign_keys=[created_by])
    finalizer = db.relationship('User', foreign_keys=[finalized_by])
    beginning_finalizer = db.relationship('User', foreign_keys=[beginning_finalized_by])
    items = db.relationship('DailyEndingInventoryItem', backref='inventory', lazy=True, cascade='all, delete-orphan')

    __table_args__ = (
        db.Index('ix_daily_ending_inv_store_date', 'store_id', 'inventory_date'),
    )


class MaintenanceMode(db.Model):
    __tablename__ = 'maintenance_mode'
    id = db.Column(db.Integer, primary_key=True)
    is_enabled = db.Column(db.Boolean, nullable=False, default=False)
    message = db.Column(db.String(500), nullable=True)
    updated_at = db.Column(db.DateTime(timezone=True), default=func.now(), onupdate=func.now())
    updated_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)

    updater = db.relationship('User', foreign_keys=[updated_by])


class DailyEndingInventoryItem(db.Model):
    """Individual product items in daily ending inventory"""
    __tablename__ = 'daily_ending_inventory_item'
    id = db.Column(db.Integer, primary_key=True)
    inventory_id = db.Column(db.Integer, db.ForeignKey('daily_ending_inventory.id'), nullable=False, index=True)
    product_master_id = db.Column(db.Integer, db.ForeignKey('product_master.id'), nullable=True)
    
    # Product info (snapshot)
    product_code = db.Column(db.String(50), nullable=True)
    product_description = db.Column(db.String(255), nullable=False)
    srp_price = db.Column(db.Float(53), default=0.0)
    
    # Beginning inventory (from previous day's final ending)
    beginning_qty = db.Column(db.Integer, default=0)
    
    # User inputs - Incoming
    delivery_qty = db.Column(db.Integer, default=0)
    trans_in_qty = db.Column(db.Integer, default=0)
    bo_qty = db.Column(db.Integer, default=0)
    adv_del_qty = db.Column(db.Integer, default=0)
    starlink_sold_qty = db.Column(db.Integer, default=0)
    
    # User inputs - Outgoing
    trans_out_qty = db.Column(db.Integer, default=0)
    wastage_qty = db.Column(db.Integer, default=0)
    wastage_amount = db.Column(db.Float(53), default=0.0)
    csi_qty = db.Column(db.Integer, default=0)
    quantity_sold = db.Column(db.Integer, default=0)
    
    # Ending inventory inputs (3 days forecast)
    ending_d5_qty = db.Column(db.Integer, default=0)
    ending_d4_qty = db.Column(db.Integer, default=0)
    ending_d3_qty = db.Column(db.Integer, default=0)

    # Daily Forecasting Tool inputs
    pre_end_qty = db.Column(db.Integer, default=0)
    adq_qty = db.Column(db.Integer, default=0)
    final_order_qty = db.Column(db.Integer, default=0)
    
    # Calculated fields
    total_ending_qty = db.Column(db.Integer, default=0)
    total_peso_srp = db.Column(db.Float(53), default=0.0)
    theo_ending_qty = db.Column(db.Integer, default=0)
    variance_qty = db.Column(db.Integer, default=0)
    variance_peso = db.Column(db.Float(53), default=0.0)
    delivery_reviewed_date = db.Column(db.Date, nullable=True)

    remarks = db.Column(db.String(255), nullable=True)

    # Inventory Adjustments (recorded by Inventory Staff, no math impact)
    # Values: '' , 'Swapping', 'OFFSET', 'Variance'
    adjustment_type = db.Column(db.String(30), default='')
    adjustment_product_master_id = db.Column(db.Integer, nullable=True)
    adjustment_qty = db.Column(db.Integer, default=0)
    # Free-text list of the employees who take the charge (multiple names).
    adjustment_charges = db.Column(db.String(1000), default='')


class StoreProductBuffer(db.Model):
    __tablename__ = 'store_product_buffer'
    id = db.Column(db.Integer, primary_key=True)
    store_id = db.Column(db.Integer, db.ForeignKey('store.id'), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product_master.id'), nullable=False, index=True)
    buffer_pct = db.Column(db.Float(53), nullable=False, default=20.0)
    updated_at = db.Column(db.DateTime(timezone=True), default=func.now(), onupdate=func.now())
    updated_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)

    __table_args__ = (
        db.UniqueConstraint('store_id', 'product_id', name='uq_store_product_buffer'),
        db.CheckConstraint('buffer_pct >= 0 AND buffer_pct <= 200', name='ck_buffer_pct_range'),
    )


class OracleOrder(db.Model):
    """Submitted Oracle quantities used as future incoming delivery stock."""
    __tablename__ = 'oracle_order'

    id = db.Column(db.Integer, primary_key=True)
    store_id = db.Column(db.Integer, db.ForeignKey('store.id'), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product_master.id'), nullable=False, index=True)
    order_date = db.Column(db.Date, nullable=False, index=True)
    delivery_date = db.Column(db.Date, nullable=False, index=True)
    quantity = db.Column(db.Integer, nullable=False)
    suggested_qty = db.Column(db.Integer, nullable=False, default=0)
    min_suggested_qty = db.Column(db.Integer, nullable=False, default=0)
    max_suggested_qty = db.Column(db.Integer, nullable=False, default=0)
    status = db.Column(db.String(20), nullable=False, default='approved', index=True)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=func.now(), nullable=False)
    approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    reviewed_by = db.Column(db.Integer, nullable=True)
    reviewed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    approved_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    rejection_reason = db.Column(db.Text, nullable=True)
    approval_comment = db.Column(db.Text, nullable=True)

    store = db.relationship('Store', backref='oracle_orders')
    product = db.relationship('ProductMaster')
    creator = db.relationship('User', foreign_keys=[created_by])
    approver = db.relationship('User', foreign_keys=[approved_by])

    __table_args__ = (
        db.Index('ix_oracle_order_store_delivery', 'store_id', 'delivery_date'),
        db.Index('ix_oracle_order_store_status', 'store_id', 'status'),
        db.Index('ix_oracle_order_store_order_date', 'store_id', 'order_date'),
        db.Index('ix_oracle_order_store_product_order', 'store_id', 'product_id', 'order_date'),
        db.CheckConstraint('quantity >= 0', name='ck_oracle_order_quantity_nonneg'),
        db.CheckConstraint('suggested_qty >= 0', name='ck_oracle_order_suggested_nonneg'),
        db.CheckConstraint('min_suggested_qty >= 0', name='ck_oracle_order_min_suggested_nonneg'),
        db.CheckConstraint('max_suggested_qty >= 0', name='ck_oracle_order_max_suggested_nonneg'),
    )
    
    
class ProductChangesEventsLog(db.Model):
    #To Be removed - Outdated of ProductPriceChangeLog
    __tablename__ = 'product_changes_events_log'
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product_master.id'), nullable=False, index=True)
    product_json = db.Column(db.String(10000))
    current_tp = db.Column(db.Float(53), default=0.0)
    current_sp_p = db.Column(db.Float(53), default=0.0)
    current_sp_t = db.Column(db.Float(53), default=0.0)
    updated_at = db.Column(db.DateTime(timezone=True), default=func.now())
    misc = db.Column(db.String(10000))


class ProductPriceChangeLog(db.Model):
    # Price change history for the TP / SP_P / SP_NP price columns.
    
    __tablename__ = 'product_price_change_log'
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product_master.id'), nullable=False, index=True)
    change_type = db.Column(db.String(20), nullable=False, default='UPDATE')
    product_code = db.Column(db.String(50), nullable=True)
    product_description = db.Column(db.String(255), nullable=True)
    old_tp = db.Column(db.Float(53), nullable=True)
    new_tp = db.Column(db.Float(53), nullable=True)
    old_sp_p = db.Column(db.Float(53), nullable=True)
    new_sp_p = db.Column(db.Float(53), nullable=True)
    old_sp_np = db.Column(db.Float(53), nullable=True)
    new_sp_np = db.Column(db.Float(53), nullable=True)
    changed_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    changed_by_username = db.Column(db.String(100), nullable=True)
    changed_at = db.Column(db.DateTime(timezone=True), default=func.now(), index=True)


class SupplyItem(db.Model):
    """Masterlist of office/supply items with available stock."""
    __tablename__ = 'supply_item'
    id = db.Column(db.Integer, primary_key=True)
    category = db.Column(db.String(100), nullable=False, index=True)
    item_name = db.Column(db.String(255), nullable=False)
    available_stock = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime(timezone=True), default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), default=func.now(), onupdate=func.now())


class SupplyRequest(db.Model):
    """Supply request submitted by a store, approved/rejected by an admin."""
    __tablename__ = 'supply_request'
    id = db.Column(db.Integer, primary_key=True)
    request_no = db.Column(db.String(50), nullable=False, unique=True, index=True)
    store_id = db.Column(db.Integer, db.ForeignKey('store.id'), nullable=False, index=True)
    store_name = db.Column(db.String(100), nullable=True)
    requested_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    request_type = db.Column(db.String(20), nullable=False, default='menu')
    remarks = db.Column(db.String(500), nullable=True)
    status = db.Column(db.String(20), nullable=False, default='Pending', index=True)
    approved_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    rejected_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    rejected_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=func.now(), index=True)
    store = db.relationship('Store', backref='supply_requests')
    requester = db.relationship('User', foreign_keys=[requested_by], lazy=True)
    approver = db.relationship('User', foreign_keys=[approved_by], lazy=True)
    rejecter = db.relationship('User', foreign_keys=[rejected_by], lazy=True)
    items = db.relationship('SupplyRequestItem', backref='request', lazy=True, cascade='all, delete-orphan')


class SupplyRequestItem(db.Model):
    """Line items of a supply request (snapshots of the supply masterlist)."""
    __tablename__ = 'supply_request_item'
    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey('supply_request.id'), nullable=False, index=True)
    supply_item_id = db.Column(db.Integer, db.ForeignKey('supply_item.id'), nullable=True)
    item_name = db.Column(db.String(255), nullable=False)
    category = db.Column(db.String(100), nullable=True)
    quantity = db.Column(db.Integer, nullable=False, default=0)
    

class ApiUsage(db.Model):
    __tablename__ = 'api_usage'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    type = db.Column(db.String(100),default='api')
    date_of_use = db.Column(db.DateTime(timezone=True), default=func.now())
    messages_count = db.Column(db.Integer, default=0)
    request_count = db.Column(db.Integer, default=0)
    token_count = db.Column(db.Integer, default=0)
    is_limited = db.Column(db.Boolean, default=True)
    changed_at = db.Column(db.DateTime(timezone=True), default=func.now(), onupdate=func.now())


class WowDeliveryTomorrow(db.Model):
    """Manual Delivery Tomorrow quantity inputs entered in Cluster Manager WOW."""
    __tablename__ = 'wow_delivery_tomorrow'
    id = db.Column(db.Integer, primary_key=True)
    cluster_id = db.Column(db.Integer, db.ForeignKey('cluster.id'), nullable=False, index=True)
    store_id = db.Column(db.Integer, db.ForeignKey('store.id'), nullable=True, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product_master.id'), nullable=False, index=True)
    delivery_date = db.Column(db.Date, nullable=False, index=True)
    quantity = db.Column(db.Integer, nullable=False, default=0)
    updated_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    updated_at = db.Column(db.DateTime(timezone=True), default=func.now(), onupdate=func.now())

    __table_args__ = (
        db.Index('ix_wow_del_tom_lookup', 'cluster_id', 'delivery_date', 'store_id', 'product_id'),
    )

    
    
