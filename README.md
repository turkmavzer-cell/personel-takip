# Personel Giriş Çıkış & Maaş Takip Uygulaması

Parmak izi / devam takip cihazlarından alınan `.xls` ve `.xlsx` (`Att.log report`) Excel raporlarını okuyarak personel devamlılığını, fazla mesaiyi, kesintileri, avansları ve net maaşı hesaplayan masaüstü Python (PySide6) uygulaması.

## Özellikler

- **Esnek Mesai ve Çarpan Ayarları:** İşe başlama / mesai bitiş saati, fazla mesai çarpanı (ör. `2.0x`), geç kalma / erken çıkma / izinsiz devamsızlık kesinti çarpanı (ör. `1.5x`).
- **Ülkeye Göre Resmi Tatil Günleri:** Tek tıkla **Mısır (Sadece Cuma)**, **Türkiye / Avrupa (Cumartesi - Pazar)** veya özel gün seçimi. Tatilde çalışılan süreler fazla mesai olarak hesaplanır.
- **Akıllı Parmak İzi Analizi:**
  - Ardışık yanlış basımları (ör. 5 dk içinde tekrar basılan parmak izlerini) filtreler.
  - Gece mesaisini (ör. sabah 05:00/06:00 çıkışını önceki günün mesaisine bağlar; 2 saat sonra 08:00'de basılan parmağı yeni günün girişi sayar).
  - Tek parmak izi olan günlerde çıkış unutulduysa uyarı gösterir ve çıkışı otomatik standart mesai bitişine tamamlar.
- **Günlük Bilgi Kartları ve Tek Tıkla İzin:** Her gün için renkli kartlarda çalışma süresi, erken/geç gelme, erken çıkış, mesai ve kesinti tutarı görünür; izinli günlerde kesinti tek tıkla kaldırılıp geri getirilebilir.
- **Maaş, Avans ve Tek Sayfa A4 Çıktı:** Günlük/saatlik ücret hesaplar, avansı düşer; **Maaş Dağıtım Çıktısı** ile tüm aktif personeli tek bir A4 yatay sayfada yazdırır veya PDF olarak kaydeder.

## Kurulum ve Çalıştırma

```bash
pip install -r requirements.txt
python main.py
```

Windows'ta konsol penceresi açmadan başlatmak için `Baslat.bat` dosyasını kullanabilirsiniz.

## Yerel Veri

Ayarlar, personel maaşları, avanslar ve günlük izin kayıtları güvenlik ve gizlilik gereği yalnızca yerel bilgisayarda `data/app_data.json` dosyasında tutulur (repoya gönderilmez).
