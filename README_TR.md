# TCDD Bilet Bulucu

TCDD (Türkiye Cumhuriyeti Devlet Demiryolları) trenlerinde yer bulmak bazen zor olabilir. Bu araç, belirlediğiniz güzergah ve tarihte sürekli olarak TCDD sistemini kontrol eder ve boş koltuk bulunduğunda size anında **Telegram** üzerinden bildirim gönderir.

## Özellikler

- **Otomatik Bilet Kontrolü:** Sizin yerinize TCDD web sitesini tarayıcı otomasyonu (Selenium) kullanarak düzenli aralıklarla kontrol eder.
- **Telegram Bildirimleri:** Aradığınız kriterlere uygun bir bilet bulunduğunda anında telefonunuza veya bilgisayarınıza detaylı bir Telegram mesajı gönderir.
- **Detaylı Filtreleme:** Kalkış ve varış istasyonlarını, seyahat tarihini, belirli bir sefer saatini ve hatta istediğiniz vagon türünü (örneğin sadece "ekonomi" veya "business" vagonu) seçebilirsiniz.

## Kurulum

1. **Gereksinimler:** Bilgisayarınızda Python 3.x ve Google Chrome tarayıcısı yüklü olmalıdır.
2. **Projeyi İndirin:**
   ```sh
   git clone https://github.com/rburaksaritas/tcdd-bilet-bulucu
   cd tcdd-bilet-bulucu
   ```
3. **Gerekli Kütüphaneleri Yükleyin:**
   ```sh
   pip install -r requirements.txt
   ```

## Telegram Botu Oluşturma

Bildirimleri alabilmek için bir Telegram botuna ihtiyacınız var:
1. Telegram uygulamasında **BotFather**'ı bulun ve `/newbot` komutuyla yeni bir bot oluşturup size verilen **Bot Token** bilginizi kopyalayın.
2. Kendi oluşturduğunuz bu bota girip ilk mesajınızı ("Merhaba" gibi) gönderin.
3. Tarayıcınızda `https://api.telegram.org/bot<TOKEN>/getUpdates` adresine gidin (`<TOKEN>` yazan yere kopyaladığınız kodu yapıştırın). Açılan sayfada `chat` başlığı altındaki `id` değerini kopyalayın. Bu sizin **Chat ID**'nizdir.

## Ayarlar (config.py)

Programı çalıştırmadan önce ana dizindeki `config.py` dosyasını kendi bilgilerinize göre düzenlemelisiniz:

- `binis_istasyon_adi`, `inis_istasyon_adi`: Yolculuk yapacağınız kalkış ve varış istasyonları. (Geçerli tam istasyon isimlerini `stations.json` dosyasında bulabilirsiniz).
- `date`: Yolculuk tarihi (Yıl-Ay-Gün formatında, örn: `"2026-07-16"`).
- `check_specific_hour`, `hour`: Sadece belirli bir saati kontrol etmek istiyorsanız `check_specific_hour = True` yapıp `hour` kısmına saati girin. Tüm günkü trenleri kontrol etmek için `False` yapın.
- `telegram_bot_token`, `telegram_chat_id`: Telegram'dan aldığınız bilgiler.
- `target_wagons`: Sadece belirli vagonlarda boş yer arıyorsanız bu listeye ekleyin (örn: `["ekonomi", "business"]`). Aramayı tüm vagonlarda yapmak için listeyi boş bırakın (`[]`).
- `headless_browser`: İşlem sırasında ekranda tarayıcı penceresinin açılıp açılmayacağını belirler. Arka planda sessizce çalışması için `True` olması önerilir.
- `sleep_time`: Kontroller arasındaki bekleme süresi (Saniye cinsinden). TCDD sistemini yormamak adına çok düşük tutmamaya özen gösterin (varsayılan: 60).

## Kullanım

Tüm ayarlarınızı yaptıktan sonra proje dosyasının içinde cmd açıp aşağıdaki komutu girerek programı başlatın:

```sh
python main.py
```

Program açık kaldığı sürece sizin yerinize bilet arayacak ve bulduğu an Telegram'dan size haber verecektir!

## Sorumluluk Reddi

Bu araç tamamen eğitim amaçlıdır ve TCDD ile resmi hiçbir bağlantısı yoktur. Lütfen TCDD sistemlerine zarar verebilecek, aşırı yük yaratacak çok kısa bekleme sürelerinden (`sleep_time`) kaçınarak sorumlu bir şekilde kullanın.
