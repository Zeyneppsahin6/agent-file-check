# Agent File Check · Türkçe kullanım

Bu araç Codex, Claude Code, Cursor ve GitHub Copilot için yazılan talimatları
aynı proje içinde karşılaştırır. Örneğin bir dosya .NET 8, diğeri .NET 9
istiyorsa çelişkinin iki konumunu da gösterir.

Python 3.11 veya üstü gerekir. Tarama sırasında internet bağlantısı, yapay zekâ
modeli veya API anahtarı gerekmez. Uygulama kontrol ettiği projedeki hiçbir komutu
çalıştırmaz. Raporlar İngilizcedir.

## Mac'te ilk deneme

İndirdiğin ZIP dosyasını aç. Terminal'de `cd ` yazdıktan sonra açılan klasörü
Terminal'e sürükle ve Enter'a bas. Ardından şu komutları ayrı ayrı çalıştır.

```sh
python3 -I dist/agent-file-check.pyz examples/conflict --fail-on never
python3 -I dist/agent-file-check.pyz examples/clean
```

İlk örnekte 5 hata ve 2 uyarı görmelisin. İkinci örnekte aynı sorunlar düzeltilmiş
durumda. İki örnekteki tüm veriler bu proje için oluşturuldu.

Kaynak kodu Git'ten aldıysan önce `python3 scripts/build_zipapp.py` çalıştır.

## Bir projeyi yerel olarak kontrol et

```sh
python3 -I dist/agent-file-check.pyz "/projenin/klasörü" -f html -o inceleme.html --fail-on never
open inceleme.html
```

Örnekteki klasör yolunu kendi proje yolunla değiştir. Aracın bulunduğu
klasörde çalış. Proje dizini sadece okunur. Rapor için daha önce kullanmadığın
bir dosya adı ver. İstersen ZIP'in içindeki `Check_on_Mac.command` dosyası da
aynı işlemi bir klasör seçerek yapmana yardım eder.

## Yeni sorunları ayırma

Önce projenin mevcut durumunu JSON olarak kaydet. Talimatları değiştirdikten sonra
aynı klasörde ikinci komutu çalıştır. Böylece önceden var olan sorunlar ayrıca
sayılır ve yalnızca yeni bulgular listelenir.

```sh
python3 -I dist/agent-file-check.pyz . -f json -o once.json --fail-on never
python3 -I dist/agent-file-check.pyz . --baseline once.json
```

Örnekte `.` yerine taramak istediğin proje klasörünü yazabilirsin. İki taramada
da aynı klasörü kullan. Bir kuralın satır numarası değişirse araç onu eski
bulguyla eşleştirir. Birden fazla aynı bulgu varsa her birini yalnızca bir kez
eşleştirir.

Yeni sürüm basit `make test` komutlarının hedefini de kontrol eder. GitHub
Actions ile dosya ve satır bazında uyarı vermek veya commit öncesi denetim eklemek
için [entegrasyon örneklerine](README.md#github-actions) bakabilirsin.

## Raporu nasıl yorumlamalı?

- **Error** satırlarında önce belirtilen iki talimatı veya eksik dosya yolunu kontrol et.
- **Warning** satırları proje ayarıyla uyumsuzluk veya doğrulanamayan bir hedef gösterebilir.
- **Info** satırları özel kapsam ve öncelik gibi davranışları açıklar.
- **Related** kısmında aynı bulgunun diğer dosyadaki yeri gösterilir.

Uygulama açık sürüm ve paket yöneticisi ifadelerini tanır. Serbest metinlerde
yanılabilir. İncelemeyi yalnızca seçtiğin projenin kökünde ve kural klasörlerinde
yapar. Dosya adlarını, komut adlarını ve sürümleri içerebileceği için raporu
paylaşmadan önce gözden geçir.

[İngilizce açıklama ve tüm kural kodları](README.md) · [MIT lisansı](LICENSE)
