# OneMind

**Bir yapay zekâya söyle, hepsi bilsin. Senin kararınla onların tahmini birbirine karışmasın.**

[English](README.md)

Salı günü Claude'a Papatya'nın cuma çıkacağını söyledin. Claude pazartesiyi önerdi, cevap vermedin. Perşembe günü Codex'e soruyorsun:

> **Sen:** Papatya ne zaman çıkıyor, nereden biliyorsun?
>
> **Codex:** Cuma. 22 Aralık'ta sen karar verdin ("cuma çıkıyoruz"). Pazartesi diyen daha yeni bir kayıt var, ama o yalnız bir asistanın önerisiydi, sen onaylamadın.

Sıradan bir hafıza son yazılanı tutar. OneMind kanıtı tutar. Yapay zekânın tahmini senin sözünün yerine geçemez.

![Bir projenin tarayıcıdaki ekranı: üstü çizili eski fiyatla şimdiki fiyat, kimin ne zaman söylediği ve bulanık duran, onaylanmamış bir öneri](docs/web-tr.png)

## Ne yapar

- **Her bilginin kaynağı var.** Sen söyledin, sen karar verdin, bir dosyada görüldü ya da yapay zekâ tahmin etti. Eski değer geçmişte durur.
- **Sözün kontrol edilir.** Claude Code ve Codex'te senin sözün diye kaydedilen alıntı, gerçekten yazdıklarında aranır. Orada yoksa bilgi işaretlenir ve tahmin sayılır.
- **Bütün programlarına tek hafıza.** Claude Code, Codex, Claude Desktop, Cursor ve MCP kullanan her program.
- **Kendiliğinden konuşur, gerekmedikçe susar.** Claude Code ve Codex'te bir projenin adını an, yapay zekâ onun güncel durumunu görür; konuşma başına bir kez. Diğer mesajlara ancak gerçekten uyan bir not varsa eklenir.
- **Nasıl istediğini bilir.** "Maillerimi kısa yaz, Selam ile başla" dediysen bu, Claude Code ve Codex'te her konuşmanın başında durur; diğer programlar OneMind'a sorunca alır.
- **Son söz senin.** `onemind web` bugün ne kaydedildiğini gösterir. Değiştir, geri al ya da kendin ekle. Tahmin, sen onaylayana kadar bulanık durur.
- **Telefonuna da gelir.** Bir projeyi yazı olarak kopyala; ChatGPT, Gemini ya da bağlanamayan başka bir uygulamaya yapıştır. İçinde özel bilgi olmaz.
- **Özel notlar kilitli.** OneMind'ın araçlarında yapay zekânın onları açabileceği bir yol yok. Kilidi sen, terminalden, birkaç dakikalığına açarsın.
- **Dosyalar senin, düz metin.** Notlar Markdown, bilgiler satır satır yazı. Klasörü Obsidian'da ya da istediğin düzenleyicide aç.
- **Küçük.** Hesap yok, kendi bulutu yok, indirilecek model yok, arkada çalışan servis yok. Doğrudan iki bağımlılık.

## Kurulum

[uv](https://docs.astral.sh/uv/) gerekir.

```bash
uv tool install git+https://github.com/Ataberkuygur/onemind
```

```bash
onemind setup
```

`setup`, `~/OneMind` klasörünü kurar ve bulduğu yapay zekâ programlarını bağlar. Kendi düzenlediği ayar dosyalarını önce kopyalar; Claude Code ve Codex'e sunucuyu onların kendi komutuyla ekler. Programları yeniden başlat. Codex'te bir kez `/hooks` yaz ve iki OneMind kancasına güven; Codex yeni bir şeyi senin onayın olmadan çalıştırmaz. Sonra bir programa şunu de:

> Papatya 100 euro, bugün karar verdim.

ve başka birine sor: "Papatya kaç euro?" Hangi programın hafızaya gerçekten geldiğini ve ne zaman geldiğini `onemind doctor` gösterir.

Güncellemek için ilk komutu `--force` ekleyerek yeniden çalıştır. Windows'ta önce yapay zekâ programlarını kapat: açık olan eski dosyaları tutar ve kurulum yarıda kalır.

## Komutlar

| | |
|---|---|
| `onemind web` | bilgileri ve işleri tarayıcıda gör, düzelt, ekle; notları oku, gelen kutusunu boşalt. Sen kapatana kadar, yalnız bu bilgisayarda çalışır |
| `onemind brief papatya` | bir projeyi, bağlı olmayan bir yapay zekâya yapıştırılacak yazı olarak ver |
| `onemind add "bir düşünce ya da link"` | gelen kutusuna at |
| `onemind search kombi` | notlarda ve bilgilerde ara |
| `onemind facts papatya --history` | bütün değerler, kim ne zaman söyledi |
| `onemind due` | günü gelen ve geçen işler |
| `onemind import export.zip` | ChatGPT ya da Claude'dan indirdiğin sohbetleri al; `onemind search --history` onları bulur |
| `onemind unlock 15` / `onemind lock` | özel notları 15 dakika aç / kapat |
| `onemind backup` | not ve bilgilerin denetlenmiş yedeğini al (ekler hariç); bir yapay zekâ programının OneMind'ı kullandığı her gün bir tane kendiliğinden alınır |
| `onemind restore yedek.zip yeni-klasör` | yedeği boş bir klasöre aç |
| `onemind doctor` | her şeyi kontrol et |
| `onemind remove` | programlardan ayır; notların kalır |

Başka bir klasör, örneğin Obsidian kasan için: `onemind --home /klasörün/yolu setup`. Yapay zekâ programların artık orayı kullanır; terminalde de aynı `--home`u yaz ya da `ONEMIND_HOME`u ayarla. Notlar içindeki `notes` klasöründe durur, ya da `onemind.toml` ile seçtiğin yerde:

```toml
notes = "."               # bütün klasörü oku
unlabelled = "private"    # `scope` yazmayan her notu gizle
```

## Doğruya nasıl karar veriyor

1. Bilgi üç parçadır: konu, başlık, değer. `Papatya / fiyat: 120 euro`.
2. Hiçbir şeyin üstüne yazılmaz. Her yeni değer, kaynağı ve tarihiyle yeni bir satırdır.
3. En ağırı senin sözün ve kararın, sonra bir kaynakta görülen, en son yapay zekânın tahmini ve önerisi.
4. Yeni değer ancak kaynağı en az eskisi kadar güçlüyse geçerli olur. Değilse "onaylanmadı" diye görünür.

Sonuç satırların geliş sırasına bağlı değildir; klasörü paylaşan iki bilgisayar aynı doğruya varır. Notlar düz dosyadır: iki bilgisayar aynı notu aynı anda değiştirirse kararı eşitleme programın verir.

## Gizlilik ve sınırlar

- OneMind hiçbir yere bir şey göndermez. Yapay zekânın ondan okuduğu, sohbetin geri kalanı gibi o yapay zekânın şirketine gider.
- Bir not `private` ya da `özel` klasöründeyse, `#private` ya da `#özel` etiketi varsa ya da başında, metinden önce `private: true` satırı varsa özeldir. Notun başı okunamıyorsa da özel sayılır.
- Not klasörünün içindeki disk bağlantıları (symlink) izlenmez.
- **Kilit, OneMind'ın kendi araçlarını kapsar.** Dosyaların şifreli değildir. Bilgisayarında her dosyayı okuyabilen ya da her komutu çalıştırabilen bir yapay zekâ programı, senin yapabildiğini yapar; klasörü de açabilir. Senin için önemliyse disk şifrelemesi kullan ve o programın bu klasöre erişimini kapat.
- Kimin söylediğini yapay zekâ işaretler. Claude Code ve Codex'te OneMind alıntıyı son 100 mesajında arar. Bu mesajlar ve son 20 konuşmanın her birindeki son mesajının başı (devam soruları için) bilgisayarında, hafıza klasörünün dışında tutulur. ✓ işareti o sözleri senin yazdığını gösterir, yapay zekânın doğru anladığını değil. Diğer programlarda bu kontrol yok, yanlış işaret gözden kaçabilir. Kaynak her zaman yazar.
- Klasör taşınır ya da diski çıkarılırsa OneMind bunu söyler ve hiçbir şey kaydetmez; boş bir hafıza açmaz.
- Arama; kelimeleri, ekleri, yazım hatalarını ve duyulduğu gibi yazılanları Türkçe ve İngilizce bulur. Notla hiç ortak kelimesi olmayan soruyu çoğu zaman kaçırır.

## Ölçüm

700 uydurma Türkçe not ve arama yazılırken kullanılmamış 143 soru. Notlar, sorular ve puanlama, benzer amaçlı daha büyük bir proje olan [AvenoxBeyin](https://github.com/avenoxai/avenoxbeyin)'den geliyor. OneMind'ın araması aynı setin diğer 257 sorusuyla ayarlandı. İki taraf da 27 Aralık 2026'da, gerçek bir mesajın geçtiği kancadan geçirilerek ölçüldü.

| Mesaja kendiliğinden eklenen | OneMind 1.0 | AvenoxBeyin 3.39 |
|---|---|---|
| doğru not ilk sırada | **%66** | %49 |
| doğru not ilk üçte | %72 | %66 |
| not gerekmeyince susuyor | **%69** | %30 |
| eklenen yazı, karakter | **1.047** | 2.688 |

İkinci satırdaki fark beş sorudur, rastlantı olabilir. Soru setinin cevap ya da işe yarar diye gösterdiği not doğru sayılır. [`bench/turkish_search.py`](bench/turkish_search.py) OneMind tarafını tekrarlar ve onların tarafının kendi betikleriyle nasıl çalıştırılacağını söyler (`VERSION` 3.39.0). Kapalı sorulara bakarak ayar yapma.

Söylenmeden kaydediyor mu? Her biri 26 mesajlık üç uydurma konuşmada (Claude Code, iki kez Opus, bir kez Sonnet, küçük bir site üzerinde çalışırken) on karar, tarih, iş ve ucu açık fikir lafın arasında geçti, hiçbirinde "kaydet" denmedi. Üçünde de onu birden kaydedildi. Codex önce onda birini kaydetmişti; OneMind bunu başta daha açık söylediğinden beri aynı konuşmanın kısa halinde (14 mesaj) üç denemede de onunu kaydetti. Bu, yazarın yaptığı küçük bir deneme ve metin tam bu konuşma üzerinde düzeltildi: neyin kaydedileceğine yapay zekâ karar verir, yani kaçırabilir. `onemind web` bugün kaydedilenleri gösterir.

## Geliştirme

```bash
uv sync
```

```bash
uv run pytest
```

MIT lisansı. Tarayıcı ekranındaki yazı tipi [Geist](https://github.com/vercel/geist-font) (SIL Open Font License, [metni](src/onemind/geist-OFL.txt)).
