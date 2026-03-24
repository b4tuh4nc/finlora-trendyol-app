from flask import render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_required, current_user
from sqlalchemy import func
from . import main
from app import db
from app.models import Product, Expense, CargoPrice, CargoCompanyMapping
from app.auth.forms import SettingsForm
from app.trendyol.services import fetch_all_orders, convert_to_epoch_millis
from datetime import datetime, date, time, timedelta
from dateutil.relativedelta import relativedelta
import pytz
import pandas as pd
from collections import defaultdict
import json
from math import ceil

class Pagination:
    def __init__(self, page, per_page, total_count):
        self.page = page
        self.per_page = per_page
        self.total_count = total_count

    @property
    def pages(self):
        return int(ceil(self.total_count / float(self.per_page)))

    @property
    def has_prev(self):
        return self.page > 1

    @property
    def has_next(self):
        return self.page < self.pages

    def iter_pages(self, left_edge=2, left_current=2, right_current=5, right_edge=2):
        last = 0
        for num in range(1, self.pages + 1):
            if num <= left_edge or \
               (num > self.page - left_current - 1 and \
                num < self.page + right_current) or \
               num > self.pages - right_edge:
                if last + 1 != num:
                    yield None
                yield num
                last = num

def _get_dashboard_data(start_date_str, end_date_str, period, user):
    turkey_tz = pytz.timezone('Europe/Istanbul')
    today = datetime.now(turkey_tz).date()
    start_date, end_date = None, None

    if period == 'today' or not (period or start_date_str):
        start_date = end_date = today
    elif period == 'yesterday':
        start_date = end_date = today - timedelta(days=1)
    elif period == 'last7':
        start_date = today - timedelta(days=6)
        end_date = today
    elif period == 'last30':
        start_date = today - timedelta(days=29)
        end_date = today
    elif period == 'this_month':
        end_date = today
        start_date = today.replace(day=1)
    elif period == 'last_month':
        last_month_end = today.replace(day=1) - relativedelta(days=1)
        start_date = last_month_end.replace(day=1)
        end_date = last_month_end
    elif start_date_str and end_date_str:
        start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
    else:
        start_date = end_date = today

    api_start_date = start_date
    api_end_date = end_date

    all_orders_from_api = []
    current_chunk_start = api_start_date
    while current_chunk_start <= api_end_date:
        chunk_end_date = current_chunk_start + timedelta(days=13)
        if chunk_end_date > api_end_date:
            chunk_end_date = api_end_date

        start_dt_local = turkey_tz.localize(datetime.combine(current_chunk_start, time.min))
        end_dt_local = turkey_tz.localize(datetime.combine(chunk_end_date + timedelta(days=1), time.min))
        start_ms = convert_to_epoch_millis(start_dt_local)
        end_ms = convert_to_epoch_millis(end_dt_local)

        chunk_orders = fetch_all_orders(
            api_key=user.trendyol_api_key,
            api_secret=user.trendyol_api_secret,
            supplier_id=user.trendyol_supplier_id,
            start_date_epoch=start_ms,
            end_date_epoch=end_ms,
            status="Created,Picking,Invoiced,Shipped,Delivered,ReadyToShip,UnDelivered,Returned,Cancelled,UnSupplied"
        )

        if chunk_orders is not None:
            all_orders_from_api.extend(chunk_orders)
        
        current_chunk_start = chunk_end_date + timedelta(days=1)

    try:
        with open('api_response.json', 'w', encoding='utf-8') as f:
            json.dump(all_orders_from_api, f, ensure_ascii=False, indent=4)
    except Exception as e:
        print(f"API yanıtını JSON dosyasına yazarken hata oluştu: {e}")

    if all_orders_from_api:
        all_orders_from_api.sort(key=lambda o: o.get('orderDate', 0), reverse=True)

    mappings = {m.tracking_code_prefix: m.company_name_in_db for m in CargoCompanyMapping.query.all()}
    prices_query = CargoPrice.query.all()
    prices = {}
    for p in prices_query:
        prices.setdefault(p.company_name, {})[p.desi] = float(p.price)

    total_ciro = 0
    total_orders = 0
    total_cancelled_amount = 0
    total_cancelled_count = 0
    total_kargo_cost = 0
    total_commission = 0
    total_vat = 0
    total_product_cost = 0
    total_profit = 0

    all_barcodes = {line['barcode'] for order in all_orders_from_api for line in order.get('lines', [])}
    if all_barcodes:
        products_in_db = Product.query.filter(Product.barcode.in_(all_barcodes), Product.user_id == user.id).all()
        product_map = {p.barcode: p for p in products_in_db}
    else:
        product_map = {}

    for order in all_orders_from_api:
        status = order.get('status')
        is_cancelled = status == 'Cancelled'
        is_returned = status == 'Returned'

        order_total_desi = 0.0
        try:
            order_total_desi = float(order.get('cargoDeci') or 0)
        except (ValueError, TypeError):
            order_total_desi = 0.0

        if not order_total_desi or order_total_desi == 0:
            current_order_desi = 0.0
            for line in order.get('lines', []):
                product = product_map.get(line.get('barcode'))
                if product:
                    product_desi = float(product.desi or 0)
                    current_order_desi += product_desi * line.get('quantity', 1)
            order_total_desi = current_order_desi
        
        if order_total_desi == 0 and order.get('lines'):
            order_total_desi = 1

        order_cargo_cost = 0
        tracking_number = str(order.get('cargoTrackingNumber', ''))
        if tracking_number and order_total_desi > 0:
            cargo_prefix = tracking_number[:3]
            company_name = mappings.get(cargo_prefix)
            
            if company_name:
                price_tiers = prices.get(company_name, {})
                if price_tiers:
                    sorted_desis = sorted(price_tiers.keys())
                    chosen_desi_tier = next((d for d in sorted_desis if d >= order_total_desi), sorted_desis[-1] if sorted_desis else None)
                    
                    if chosen_desi_tier:
                        order_cargo_cost = price_tiers[chosen_desi_tier]

        if is_cancelled or is_returned:
            total_cancelled_amount += order.get('totalPrice', 0)
            total_cancelled_count += 1
            if is_returned:
                total_kargo_cost += order_cargo_cost * 2
        else:
            ciro = order.get('totalPrice', 0)
            total_ciro += ciro
            total_orders += 1
            total_kargo_cost += order_cargo_cost

            for line in order.get('lines', []):
                barcode = line.get('barcode')
                product = product_map.get(barcode)

                if product:
                    quantity = line.get('quantity', 0)
                    line_sale_price = line.get('price', 0) * quantity
                    
                    commission_rate = product.commission_rate or 0
                    line_commission = line_sale_price * (float(commission_rate) / 100.0)
                    total_commission += line_commission
                    
                    cost = product.cost or 0
                    line_cost = cost * quantity
                    total_product_cost += line_cost
                    
                    vat_rate = product.vat_rate or 0
                    if vat_rate > 0:
                        price_after_commission = line_sale_price - line_commission
                        line_vat = price_after_commission - (price_after_commission / (1 + (float(vat_rate) / 100.0)))
                        total_vat += line_vat

    total_profit = total_ciro - (total_vat + total_commission + total_kargo_cost + total_product_cost)
    avg_basket_size = total_ciro / total_orders if total_orders > 0 else 0

    return {
        'stats': {
            'total_ciro': total_ciro,
            'total_orders': total_orders,
            'avg_basket_size': avg_basket_size,
            'total_kargo_cost': total_kargo_cost,
            'total_cancelled_amount': total_cancelled_amount,
            'total_cancelled_count': total_cancelled_count,
            'total_profit': total_profit,
            'total_commission': total_commission,
            'total_vat': total_vat,
            'total_product_cost': total_product_cost,
        },
        'orders': all_orders_from_api,
        'start_date': start_date.strftime('%d %B %Y') if start_date else 'N/A',
        'end_date': end_date.strftime('%d %B %Y') if end_date else 'N/A',
        'form_start_date': start_date.strftime('%Y-%m-%d') if start_date else '',
        'form_end_date': end_date.strftime('%Y-%m-%d') if end_date else ''
    }

@main.route('/')
@main.route('/index')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))
    return render_template('main/index.html')

@main.route('/dashboard')
@login_required
def dashboard():
    if not all([current_user.trendyol_api_key, current_user.trendyol_api_secret, current_user.trendyol_supplier_id]):
        flash('Lütfen devam etmek için Trendyol API bilgilerinizi Ayarlar sayfasından girin.', 'danger')
        return redirect(url_for('main.settings'))

    page = request.args.get('page', 1, type=int)
    period = request.args.get('period')
    start_date_str = request.args.get('startDate')
    end_date_str = request.args.get('endDate')

    data = _get_dashboard_data(start_date_str, end_date_str, period, current_user)
    
    # Sayfalama uygula
    total_orders_count = len(data['orders'])
    per_page = 10
    pagination = Pagination(page=page, per_page=per_page, total_count=total_orders_count)
    
    start_index = (page - 1) * per_page
    end_index = start_index + per_page
    paginated_orders = data['orders'][start_index:end_index]

    return render_template(
        'main/dashboard.html',
        stats=data['stats'],
        orders=paginated_orders,
        pagination=pagination,
        start_date=data['start_date'],
        end_date=data['end_date'],
        form_start_date=data['form_start_date'],
        form_end_date=data['form_end_date']
    )

@main.route('/_get_orders_partial')
@login_required
def _get_orders_partial():
    page = request.args.get('page', 1, type=int)
    period = request.args.get('period')
    start_date_str = request.args.get('startDate')
    end_date_str = request.args.get('endDate')

    data = _get_dashboard_data(start_date_str, end_date_str, period, current_user)
    
    # Sayfalama uygula
    total_orders_count = len(data['orders'])
    per_page = 10
    pagination = Pagination(page=page, per_page=per_page, total_count=total_orders_count)
    
    start_index = (page - 1) * per_page
    end_index = start_index + per_page
    paginated_orders = data['orders'][start_index:end_index]

    return render_template(
        'main/_orders_partial.html',
        orders=paginated_orders,
        pagination=pagination
    )

@main.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    form = SettingsForm()
    if form.validate_on_submit():
        current_user.trendyol_api_key = form.trendyol_api_key.data
        current_user.trendyol_api_secret = form.trendyol_api_secret.data
        current_user.trendyol_supplier_id = form.trendyol_supplier_id.data
        db.session.commit()
        flash('Ayarlarınız güncellendi.', 'success')
        return redirect(url_for('main.settings'))
    elif request.method == 'GET':
        form.trendyol_api_key.data = current_user.trendyol_api_key
        form.trendyol_api_secret.data = current_user.trendyol_api_secret
        form.trendyol_supplier_id.data = current_user.trendyol_supplier_id
    return render_template('main/settings.html', title='Ayarlar', form=form)

@main.route('/products')
@login_required
def products():
    page = request.args.get('page', 1, type=int)
    per_page = 10  # Sayfa başına gösterilecek ürün GRUBU sayısı

    # Adım 1: Sayfalanmış model kodu ve renk kombinasyonlarını al
    product_groups_pagination = db.session.query(Product.model_code, Product.color)\
        .filter(Product.user_id == current_user.id)\
        .distinct()\
        .order_by(Product.model_code, Product.color)\
        .paginate(page=page, per_page=per_page, error_out=False)

    # Adım 2: Mevcut sayfadaki grupların listesini çıkar
    current_page_groups = [(item.model_code, item.color) for item in product_groups_pagination.items]

    group_map = {}
    if current_page_groups:
        # Adım 3: Yalnızca bu gruplara ait tüm ürünleri (varyantları) tek bir sorguda çek
        from sqlalchemy import or_, and_
        conditions = [
            and_(Product.model_code == mc, Product.color == c, Product.user_id == current_user.id)
            for mc, c in current_page_groups
        ]
        products_for_page = Product.query.filter(or_(*conditions))\
            .order_by(Product.model_code, Product.color, Product.name, Product.size).all()

        # Adım 4: Ürünleri Python'da (model_kodu, renk) kombinasyonuna göre grupla
        for product in products_for_page:
            key = (product.model_code, product.color)
            if key not in group_map:
                group_map[key] = {
                    'model_code': product.model_code,
                    'color': product.color,
                    'name': product.name,
                    'image_url': product.image_url,
                    'category_name': product.category_name,
                    'variants': []
                }
            group_map[key]['variants'].append(product.to_dict())

    # Grup geneli için ortak değerleri hesapla
    for key, group in group_map.items():
        variants = group['variants']
        if not variants:
            group['group_cost'] = None
            group['group_cost_vat_rate'] = None
            group['group_desi'] = None
            group['group_sale_price'] = None
            group['group_stock'] = None
            continue

        costs = {v['cost'] for v in variants}
        group['group_cost'] = costs.pop() if len(costs) == 1 else None

        cost_vat_rates = {v['cost_vat_rate'] for v in variants}
        group['group_cost_vat_rate'] = cost_vat_rates.pop() if len(cost_vat_rates) == 1 else None
        
        desis = {v['desi'] for v in variants}
        group['group_desi'] = desis.pop() if len(desis) == 1 else None

        sale_prices = {v['sale_price'] for v in variants if v['sale_price'] is not None}
        group['group_sale_price'] = sale_prices.pop() if len(sale_prices) == 1 else None

        total_stock = sum(v['stock'] for v in variants if v['stock'] is not None)
        group['group_stock'] = total_stock

    products_grouped = list(group_map.values())

    return render_template('main/products.html', title='Ürünler', 
                           products_grouped=products_grouped, pagination=product_groups_pagination)

def process_excel_file(file, user, delete_existing=False):
    """Yardımcı fonksiyon: Yeni yapıya göre Excel dosyasını işler."""
    if not file or not file.filename.endswith('.xlsx'):
        flash('Lütfen geçerli bir .xlsx dosyası seçin.', 'danger')
        return False, 0, 0

    try:
        if delete_existing:
            Product.query.filter_by(user_id=user.id).delete()
            db.session.commit()

        df = pd.read_excel(file, header=0)
        
        required_columns = [
            "Barkod", "Ürün Adı", "Model Kodu", "Beden", "Ürün Rengi", "Kategori İsmi",
            "Görsel 1", "Komisyon Oranı", "Trendyol'da Satılacak Fiyat (KDV Dahil)",
            "KDV Oranı", "Desi"
        ]

        # Sütun isimlerindeki olası boşlukları temizle
        df.columns = [col.strip() for col in df.columns]

        if not all(col in df.columns for col in required_columns):
            missing_cols = [col for col in required_columns if col not in df.columns]
            flash(f"Excel'de gerekli sütunlar yok: {', '.join(missing_cols)}", 'danger')
            return False, 0, 0
            
        new_variants, updated_variants = 0, 0

        # Model kodu ve Renge göre satırları grupla
        for (model_code, color), group in df.groupby(["Model Kodu", "Ürün Rengi"]):
            
            # Bu model kodu ve renge ait ürünleri (varyantları) bul
            existing_products = {
                p.barcode: p for p in Product.query.filter_by(user_id=user.id, model_code=model_code, color=color)
            }

            for _, row in group.iterrows():
                barcode = str(row.get("Barkod")).strip()
                if not barcode or pd.isna(barcode):
                    continue

                product = existing_products.get(barcode)

                if product: # Ürün (varyant) zaten varsa güncelle
                    product.name = row["Ürün Adı"]
                    product.image_url = row["Görsel 1"]
                    product.category_name = row["Kategori İsmi"]
                    product.size = row["Beden"]
                    product.color = row["Ürün Rengi"]
                    product.commission_rate = float(str(row["Komisyon Oranı"]).replace('%', '').replace(',', '.'))
                    product.sale_price = float(str(row["Trendyol'da Satılacak Fiyat (KDV Dahil)"]).replace(',', '.'))
                    product.vat_rate = float(str(row["KDV Oranı"]).replace('%', '').replace(',', '.'))
                    product.desi = float(str(row["Desi"]).replace(',', '.'))
                    # Maliyet alanları boş bırakılır
                    updated_variants += 1
                else: # Yoksa yeni varyant olarak ekle
                    new_product = Product(
                        owner=user,
                        model_code=model_code,
                        color=color,
                        name=row["Ürün Adı"],
                        image_url=row["Görsel 1"],
                        category_name=row["Kategori İsmi"],
                        barcode=barcode,
                        size=row["Beden"],
                        commission_rate=float(str(row["Komisyon Oranı"]).replace('%', '').replace(',', '.')) if pd.notna(row["Komisyon Oranı"]) else None,
                        sale_price=float(str(row["Trendyol'da Satılacak Fiyat (KDV Dahil)"]).replace(',', '.')) if pd.notna(row["Trendyol'da Satılacak Fiyat (KDV Dahil)"]) else None,
                        vat_rate=float(str(row["KDV Oranı"]).replace('%', '').replace(',', '.')) if pd.notna(row["KDV Oranı"]) else None,
                        desi=float(str(row["Desi"]).replace(',', '.')) if pd.notna(row["Desi"]) else None
                        # Maliyet alanları boş bırakılır (cost, cost_vat_rate)
                    )
                    db.session.add(new_product)
                    new_variants += 1
        
        db.session.commit()
        return True, new_variants, updated_variants
    except Exception as e:
        db.session.rollback()
        flash(f'Dosya işlenirken bir hata oluştu: {e}', 'danger')
        return False, 0, 0

@main.route('/upload_products', methods=['POST'])
@login_required
def upload_products():
    file = request.files.get('file')
    delete_existing = 'replace_all' in request.form
    
    success, new, updated = process_excel_file(file, current_user, delete_existing)

    if success:
        if delete_existing:
            flash(f'Tüm ürünler silindi ve Excel\'den {new} yeni ürün eklendi.', 'success')
        else:
            flash(f'{new} yeni ürün eklendi, {updated} ürün güncellendi.', 'success')

    return redirect(url_for('main.products'))

@main.route('/update_product_group', methods=['POST'])
@login_required
def update_product_group():
    data = request.get_json()
    model_code = data.get('model_code')
    color = data.get('color') # Bu None olabilir
    field = data.get('field')
    value = data.get('value')

    if not all([model_code, field]):
        return jsonify({'success': False, 'message': 'Eksik parametre.'}), 400

    if field not in ['cost', 'cost_vat_rate', 'desi']:
        return jsonify({'success': False, 'message': 'Geçersiz alan adı.'}), 400

    try:
        processed_value = float(str(value).replace(',', '.')) if value and str(value).strip() != '' else None
    except (ValueError, TypeError):
        return jsonify({'success': False, 'message': 'Geçersiz değer. Lütfen bir sayı girin.'}), 400

    try:
        query = Product.query.filter_by(user_id=current_user.id, model_code=model_code)
        
        if color is not None:
            query = query.filter_by(color=color)
        else:
            query = query.filter(Product.color.is_(None))
        
        # .update() bulk işlem için daha verimlidir
        updated_count = query.update({field: processed_value})
        
        db.session.commit()

        if updated_count == 0:
            return jsonify({'success': False, 'message': 'Güncellenecek ürün bulunamadı.'}), 404

        return jsonify({
            'success': True, 
            'message': f'{updated_count} varyant güncellendi.'
        })

    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Bir sunucu hatası oluştu: {str(e)}'}), 500

@main.route('/update_products_batch', methods=['POST'])
@login_required
def update_products_batch():
    data = request.get_json()
    if not data:
        return jsonify({'success': False, 'message': 'Geçersiz istek.'}), 400

    updated_count = 0
    error_fields = []

    try:
        # Toplu güncelleme için ilgili tüm ürünleri tek seferde çek
        product_ids = [int(pid) for pid in data.keys()]
        products = Product.query.filter(Product.id.in_(product_ids), Product.user_id==current_user.id).all()
        product_map = {p.id: p for p in products}

        for product_id_str, fields in data.items():
            product = product_map.get(int(product_id_str))
            if not product:
                continue

            product_updated_flag = False
            for field, value in fields.items():
                if field in ['cost', 'cost_vat_rate', 'desi']:
                    # Değeri sadece doluysa işlem yap
                    if value is not None and str(value).strip() != '':
                        try:
                            processed_value = float(str(value).replace(',', '.'))
                            setattr(product, field, processed_value)
                            product_updated_flag = True
                        except (ValueError, TypeError):
                            # Geçersiz değeri atla ve hatayı kaydet
                            error_fields.append(f"Ürün ID {product.id} - {field}")
                            continue
                    else: # Değer boşsa, veritabanında NULL yap
                        setattr(product, field, None)
                        product_updated_flag = True
            
            if product_updated_flag:
                updated_count += 1
        
        db.session.commit()
        
        if error_fields:
            message = f"{updated_count} ürün güncellendi. Ancak şu alanlardaki geçersiz değerler atlandı: {', '.join(error_fields)}."
            return jsonify({'success': True, 'message': message})

        return jsonify({'success': True, 'message': f'{updated_count} ürün başarıyla güncellendi.'})

    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Bir sunucu hatası oluştu: {str(e)}'}), 500

# Giderler Sayfası
@main.route('/expenses', methods=['GET'])
@login_required
def expenses():
    user_expenses = Expense.query.filter_by(user_id=current_user.id).order_by(Expense.date.desc()).all()
    total_expenses = db.session.query(func.sum(Expense.amount)).filter_by(user_id=current_user.id).scalar() or 0.0
    
    return render_template(
        'main/expenses.html', 
        title='Giderler', 
        expenses=user_expenses, 
        total_expenses=total_expenses,
        today=date.today().strftime('%Y-%m-%d')
    )

@main.route('/add_expense', methods=['POST'])
@login_required
def add_expense():
    expense_type = request.form.get('expense_type')
    amount = request.form.get('amount')

    if not expense_type or not amount:
        flash('Gider adı ve tutar alanları zorunludur.', 'danger')
        return redirect(url_for('main.expenses'))

    try:
        amount_float = float(amount)
        new_expense = Expense(expense_type=expense_type, amount=amount_float, owner=current_user)
        db.session.add(new_expense)
        db.session.commit()
        flash('Yeni gider başarıyla eklendi.', 'success')
    except ValueError:
        flash('Tutar alanına geçerli bir sayı girin.', 'danger')
    except Exception as e:
        db.session.rollback()
        flash(f'Bir hata oluştu: {e}', 'danger')
    
    return redirect(url_for('main.expenses'))

@main.route('/delete_expense/<int:expense_id>', methods=['DELETE'])
@login_required
def delete_expense(expense_id):
    expense = Expense.query.get_or_404(expense_id)
    if expense.user_id != current_user.id:
        return jsonify({'success': False, 'message': 'Yetkisiz erişim.'}), 403

    try:
        db.session.delete(expense)
        db.session.commit()
        return jsonify({'success': True, 'message': 'Gider silindi.'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Hata: {e}'}), 500 

# Statik Sayfalar
@main.route('/hakkimizda')
def hakkimizda():
    return render_template('main/hakkimizda.html', title="Hakkımızda")

@main.route('/sss')
def sss():
    return render_template('main/sss.html', title="Sıkça Sorulan Sorular")

@main.route('/terms')
def terms():
    return render_template('main/terms.html', title="Kullanım Koşulları")

@main.route('/pricing-calculator')
@login_required
def pricing_calculator():
    return render_template('main/pricing_calculator.html', title="Fiyat Hesaplayıcı")

def get_cargo_price(cargo_tracking_number, gross_amount):
    # ... existing code ...
    pass 