import requests
import time

BASE_URL = "https://api.trendyol.com/sapigw"

def fetch_all_orders(api_key, api_secret, supplier_id, start_date_epoch, end_date_epoch, status=None):
    """
    Trendyol API'den belirtilen kriterlere uyan TÜM siparişleri,
    tüm sayfaları gezerek çeker.
    """
    all_orders = []
    current_page = 0
    total_pages = 1 # Döngüyü başlatmak için varsayılan

    print(f"Fetching orders from {start_date_epoch} to {end_date_epoch}...")

    while current_page < total_pages:
        endpoint = f"/suppliers/{supplier_id}/orders"
        headers = {'User-Agent': 'Finlora - Integration'}
        params = {
            "startDate": start_date_epoch,
            "endDate": end_date_epoch,
            "page": current_page,
            "size": 200,
            "orderByField": "PackageLastModifiedDate",
            "orderByDirection": "DESC"
        }
        if status:
            params['status'] = status

        try:
            response = requests.get(
                BASE_URL + endpoint,
                headers=headers,
                params=params,
                auth=(api_key, api_secret)
            )
            response.raise_for_status()
            data = response.json()
            
            # Gelen siparişleri ana listeye ekle
            if "content" in data and data["content"]:
                all_orders.extend(data["content"])

            # Toplam sayfa sayısını ilk istekte al ve güncelle
            total_pages = data.get("totalPages", 1)
            
            print(f"Page {current_page + 1}/{total_pages} fetched. Orders on this page: {len(data.get('content', []))}. Total orders fetched so far: {len(all_orders)}")

            current_page += 1

        except requests.exceptions.HTTPError as err:
            print(f"HTTP Hatası: {err}")
            if err.response is not None:
                print(f"Response içeriği: {err.response.text}")
            return None # Hata durumunda işlemi sonlandır
        except requests.exceptions.RequestException as err:
            print(f"Bir Hata Oluştu: {err}")
            return None
    
    print(f"API'den filtreleme öncesi çekilen toplam sipariş sayısı: {len(all_orders)}")

    # Sunucu tarafında orderDate'e göre ek filtreleme
    # Trendyol, orderDate'i GMT+3 zamanını temsil eden bir timestamp olarak gönderir.
    # Karşılaştırmayı UTC'ye göre yapmak için gelen değerden 3 saat çıkarıyoruz.
    gmt3_offset_ms = 3 * 60 * 60 * 1000
    filtered_orders = [
        order for order in all_orders
        if 'orderDate' in order and start_date_epoch <= (order['orderDate'] - gmt3_offset_ms) < end_date_epoch
    ]
    
    print(f"Nihai filtrelenmiş sipariş sayısı: {len(filtered_orders)}")

    return filtered_orders


def convert_to_epoch_millis(dt_object):
    """Verilen datetime nesnesini milisaniye cinsinden epoch timestamp'e çevirir."""
    return int(dt_object.timestamp() * 1000) 