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
- **Sözün kontrol edilir.** Claude Code ve Codex'te senin sözün diye kaydedilen alıntı, gerçekten yazdıklarında ve Claude Code sana soru sorunca verdiğin cevaplarda aranır. Orada yoksa bilgi işaretlenir ve tahmin sayılır.
- **Bütün programlarına tek hafıza.** Claude Code, Codex, Claude Desktop, Cursor ve MCP kullanan her program.
- **Kaldığın yerden devam eder.** Yeni bir konuşmada, başka bir programda ya da başka bir bilgisayarda "devam et" de. Ne bitti, ne işe yaramadı, sırada ne var, bilir. Birden çok yarım iş varsa hangisi diye sorar.
- **Devir metni yazdırmaz.** Fazla uzayan pencereyi kapat, yenisini aç, "logoya devam et" de. O konuşmayı bulur, yarıda kesilmiş olsa bile; kaybolan ayrıntıyı da konuşmanın aslında arar.
- **Açık konuşmalar güncel kalır.** Codex'te bir fiyatı değiştir; sabahtan beri açık duran Claude penceresi bir sonraki mesajında bunu bilir.
- **"Öyle yapma"dan ders çıkarır.** Önce düzeltir, sonra bundan böyle hep böyle mi olsun diye sorar. Evet dersen bütün programların bilir.
- **Kararlarını hatırlatır.** Daha önce olmaz dediğin bir şeyi istersen, başlamadan önce söyler.
- **Bütün bilgisayarlarında tek hafıza.** Bir kez `onemind sync öbür-bilgisayar`. Sonra birbirlerini doğrudan, bulutsuz güncel tutarlar.
- **Sohbete öbür bilgisayarda devam.** Claude Code ile laptopta başla, masaüstünde kaldığın yerden sürdür; konuşulan her şey orada. Bir kez `onemind sync öbür-bilgisayar --conversations`.
- **Kendiliğinden konuşur, gerekmedikçe susar.** Claude Code ve Codex'te bir projenin adını an, yapay zekâ onun güncel durumunu görür, önce mesajının konusuyla ilgili olanı; konuşma başına bir kez. Diğer mesajlara ancak gerçekten uyan bir not varsa eklenir.
- **Başka kelimelerle de bulur.** Bir şeyi kaydeden yapay zekâ, onu sonra hangi kelimelerle sorabileceğini de yazar: günlük karşılığı, ne işe yaradığı, öbür dildeki adı. Eldeki notların için aynısını `onemind enrich` yapar.
- **Gününü bilir.** Claude Code ya da Codex'te "yarın ne var?" ya da "bu hafta ne yapmam lazım?" de; bütün projelerdeki tarihli işlerin gelir.
- **Nerede kaldığınızı bilir.** "Durumlar ne?" de; son uzun aradan beri bütün sohbetlerinde ve bilgisayarlarında ne kararlaştırıldı, ne bitti, ne yarım kaldı, gelir. "Dün akşam 8'den beri ne değişti?" ve "geçen hafta ne karar verdik?" de olur.
- **Nasıl istediğini bilir.** "Maillerimi kısa yaz, Selam ile başla" dediysen bu, Claude Code ve Codex'te her konuşmanın başında durur; diğer programlar OneMind'a sorunca alır.
- **Son söz senin.** `onemind web` bugün ne kaydedildiğini gösterir. Değiştir, geri al ya da kendin ekle. Tahmin, sen onaylayana kadar bulanık durur.
- **Telefonuna da gelir.** Bir projeyi yazı olarak kopyala; ChatGPT, Gemini ya da bağlanamayan başka bir uygulamaya yapıştır. İçinde özel bilgi olmaz.
- **Özel notlar kilitli.** OneMind'ın araçlarında yapay zekânın onları açabileceği bir yol yok. Kilidi sen, terminalden, birkaç dakikalığına açarsın.
- **Dosyalar senin, düz metin.** Notlar Markdown, bilgiler satır satır yazı. Klasörü Obsidian'da ya da istediğin düzenleyicide aç.
- **İlk gün boş değil.** `onemind import`, Claude Code ve Codex'in senin işlerin hakkında kendi tuttuğu notları onayınla içeri alır. Bunlar senin sözün değil, yapay zekânın notu sayılır.
- **Hafızada anahtar durmaz.** İçinde bilinen biçimde bir API anahtarı, erişim jetonu ya da özel anahtar olan metin kaydedilmez.
- **Küçük.** Hesap yok, kendi bulutu yok, indirilecek model yok, arkada çalışan servis yok (yalnız sohbetlerin öbür bilgisayara da gitmesini istersen Mac iki dakikada bir yenilere bakar). Tek bağımlılık.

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

Güncellemek için `onemind update` yaz. Yapay zekâ programların açık kalabilir; her biri yeni sürümü bir sonraki açılışında kullanır. 1.3.0 ve öncesi bu komutu bilmez: bir kereliğine yapay zekâ programlarını kapat ve ilk komutu `--force` ekleyerek yeniden çalıştır.

## Komutlar

| | |
|---|---|
| `onemind web` | bilgileri ve işleri tarayıcıda gör, düzelt, ekle; notları oku, gelen kutusunu boşalt. Sen kapatana kadar, yalnız bu bilgisayarda çalışır |
| `onemind brief papatya` | bir projeyi, bağlı olmayan bir yapay zekâya yapıştırılacak yazı olarak ver |
| `onemind add "bir düşünce ya da link"` | gelen kutusuna at |
| `onemind search kombi` | notlarda ve bilgilerde ara |
| `onemind facts papatya --history` | bütün değerler, kim ne zaman söyledi |
| `onemind due` | günü gelen ve geçen işler |
| `onemind enrich` | elindeki notlara arama kelimelerini Claude ya da Codex yazsın. Önce sorar; özel notlara dokunmaz |
| `onemind import` | Claude Code ve Codex'in bu bilgisayarda kendi tuttuğu notları al; önce sorar |
| `onemind import export.zip` | ChatGPT ya da Claude'dan indirdiğin sohbetleri al; `onemind search --history` onları bulur |
| `onemind unlock 15` / `onemind lock` | özel notları 15 dakika aç / kapat |
| `onemind sync ayse@192.168.1.20` | iki bilgisayarda tek hafıza, aşağıda anlatılıyor |
| `onemind backup` | not ve bilgilerin denetlenmiş yedeğini al (ekler hariç); bir yapay zekâ programının OneMind'ı kullandığı her gün bir tane kendiliğinden alınır |
| `onemind restore yedek.zip yeni-klasör` | yedeği boş bir klasöre aç |
| `onemind doctor` | her şeyi kontrol et |
| `onemind update` | en yeni sürümü kur |
| `onemind remove` | programlardan ayır; notların kalır |

Başka bir klasör, örneğin Obsidian kasan için: `onemind --home /klasörün/yolu setup`. Yapay zekâ programların artık orayı kullanır; terminalde de aynı `--home`u yaz ya da `ONEMIND_HOME`u ayarla. Notlar içindeki `notes` klasöründe durur, ya da `onemind.toml` ile seçtiğin yerde:

```toml
notes = "."               # bütün klasörü oku
unlabelled = "private"    # `scope` yazmayan her notu gizle
```

## Doğru anda yardım

Claude Code ve Codex'te OneMind şu anları kollar ve yapay zekâya ne yapacağını söyler. "Bunu kaydet" demen gerekmez.

| Ne zaman | Ne olur |
|---|---|
| "devam et" ya da "nerede kalmıştık" diye başlayınca | adını söylediğin işi ya da bu klasörün tek işini sürdürür; emin değilse adlarıyla sorar, tahmin etmez |
| program uzun konuşmayı kısaltınca | yapay zekâya, kaybolan ayrıntıyı tahmin etmeden önce konuşmanın aslına bakması söylenir |
| bırakınca ya da birkaç mesajda bir | yapay zekâ işin nerede kaldığını yazar |
| çalışma biçimini düzeltince ya da alışkanlık olabilecek bir şey isteyince | sorar: bundan sonra hep böyle mi, yalnız burada mı, her yerde mi? "Her zaman", "bundan sonra" ya da evet demedikçe genel tercih kaydedilmez |
| karşı olduğunu söylediğin bir şeyi isteyince | önce bunu söyler, tarihiyle |
| bir konuşma açıkken başka yerde bir şey değişince | o konuşma, bir sonraki mesajında yeni değeri bir kez öğrenir |
| teşekkür ettiğinde, eskimiş bir iş varsa | günde en çok bir soru: bu hâlâ açık mı? |
| aynı işi üçüncü kez anlatınca | tarif olarak saklamayı önerir. Sonra adını söylemen yeter |
| "bu klasör yalnız Papatya için" deyince | o klasörde ve içindeki klasörlerde başka müşterinin ya da projenin bilgisi gelmez, sen onu sormadıkça aramada da çıkmaz. Aynı adlı klasörün olduğu öbür bilgisayarlarında da geçerlidir |
| "OneMind ile ne yapabilirim?" diye sorunca | kendi işlerinden örneklerle, hemen deneyebileceğin cümleler söyler |

Bu anlarda, işin nerede kaldığı dışında hiçbir şey sen evet demeden kalıcı olmaz. Üçüncü anlatışı görebilmek için OneMind son 300 uzun mesajındaki kelimelerin kısa parmak izlerini bu bilgisayarda, hafıza klasörünün dışında tutar.

## Birden çok bilgisayar

OneMind'ı ikisine de kur, ikisinde de `onemind setup` çalıştır. Sonra birinde, öbürünü `ssh`e yazdığın gibi yaz:

```bash
onemind sync ayse@192.168.1.20
```

Bu, iki hafızayı aynı yapar ve öbür bilgisayarı hatırlar. Bundan sonrası arka planda olur: yapay zekân bir şey kaydettikten birkaç saniye sonra ve ona yazdığında. Bir bilgisayardan diğerlerinin her biri için bir kez yap, hepsi tek hafızayı paylaşır. En son ne zaman çalıştığını `onemind doctor` gösterir, `onemind sync --stop` bitirir.

- O bilgisayara şifre sormadan (anahtarla) `ssh` gerekir. Mac'te *Uzaktan Oturum Açma*yı aç, Windows'ta *OpenSSH Sunucusu*nu kur. Dosyalar bir bilgisayardan öbürüne şifreli gider, başka hiçbir yere gitmez. Biri kapalıysa sonra yetişir.
- Eşitlemeyi hep komutu çalıştırdığın bilgisayar başlatır. Öbüründe kaydedilen, burada bir yapay zekâya bir sonraki yazışında gelir.
- Bağladığın bilgisayar güvendiğin bir bilgisayar olmalı: `ssh`, komutu çalıştırdığın bilgisayara öbüründe her şeyi yapma izni verir.
- `--conversations` ile son üç günün arşivlenmemiş Claude Code sohbetleri de iki yöne gider; Mac'te iki dakikada bir. Masaüstü uygulaması yenileri açılışta ya da hesap değişince gösterir; terminalde `claude --resume` hemen bulur. Üzerinde çalıştığın dosyalar ve Codex sohbetleri gitmez. Bir sohbet iki bilgisayarda da ilerlediyse her biri kendininkini tutar. Sen orada sürdürürken penceresi burada açık kaldıysa, yapay zekâ orada söylenenleri bir sonraki mesajında öğrenir; pencerenin kendisi göstermez. Sohbette geçen her şey gider, özel notlardan okunanlar da.
- İki tarafın bilgileri birleşir. Bir not iki tarafta da değiştiyse iki hali de kalır. Birinde silinen not, öbüründe yedek klasöründeki `deleted` içine taşınır.
- Özel notlar da gider ve orada da kilitli kalır. Ekler ve `onemind.toml` gitmez.

## Doğruya nasıl karar veriyor

1. Bilgi üç parçadır: konu, başlık, değer. `Papatya / fiyat: 120 euro`.
2. Hiçbir şeyin üstüne yazılmaz. Her yeni değer, kaynağı ve tarihiyle yeni bir satırdır.
3. En ağırı senin sözün ve kararın, sonra bir kaynakta görülen, en son yapay zekânın tahmini ve önerisi.
4. Yeni değer ancak kaynağı en az eskisi kadar güçlüyse geçerli olur. Değilse "onaylanmadı" diye görünür.

Sonuç satırların geliş sırasına bağlı değildir; bütün bilgisayarların aynı doğruya varır.

## Gizlilik ve sınırlar

- OneMind, `onemind sync` ile bağladığın kendi bilgisayarların ve `onemind enrich` ile notlarını okumasına izin verdiğin yapay zekâ programı dışında hiçbir yere bir şey göndermez. Yapay zekânın ondan okuduğu, sohbetin geri kalanı gibi o yapay zekânın şirketine gider.
- Bir not `private` ya da `özel` klasöründeyse, `#private` ya da `#özel` etiketi varsa ya da başında, metinden önce `private: true` satırı varsa özeldir. Notun başı okunamıyorsa da özel sayılır.
- Not klasörünün içindeki disk bağlantıları (symlink) izlenmez.
- **Kilit, OneMind'ın kendi araçlarını kapsar.** Dosyaların şifreli değildir. Bilgisayarında her dosyayı okuyabilen ya da her komutu çalıştırabilen bir yapay zekâ programı, senin yapabildiğini yapar; klasörü de açabilir. Senin için önemliyse disk şifrelemesi kullan ve o programın bu klasöre erişimini kapat.
- Kimin söylediğini yapay zekâ işaretler. Claude Code ve Codex'te OneMind alıntıyı son 100 mesajında arar. Bu mesajlar ve son 200 konuşmanın her birindeki son mesajının başı (devam soruları için; konuşmanın adı, klasörü ve dosyasının yeriyle) bilgisayarında, hafıza klasörünün dışında tutulur. Claude Code seçenekli bir soru gösterdiğinde verdiğin cevap da sayılır; Claude Code'un konuşma için tuttuğu dosyadan okunur. ✓ işareti o sözleri senin yazdığını ya da seçtiğini gösterir, yapay zekânın doğru anladığını değil. Diğer programlarda bu kontrol yok, yanlış işaret gözden kaçabilir. Kaynak her zaman yazar.
- OneMind eski bir konuşmaya bakmak için Claude Code ya da Codex'in zaten bu bilgisayarda tuttuğu dosyayı okur. Onu kopyalamaz, `onemind sync --conversations` ile sen istemedikçe öbür bilgisayara göndermez ve bir programa yalnız kendi konuşmalarını gösterir. Program dosyayı silmişse geriye yalnız kaydedilmiş bilgiler ve notlar kalır. "Devam et" son 14 günün konuşmalarını önerir; Claude Code'da OneMind kurulmadan önceki ya da bu bilgisayarda başka hesapla açılmış olanları da.
- Klasör taşınır ya da diski çıkarılırsa OneMind bunu söyler ve hiçbir şey kaydetmez; boş bir hafıza açmaz.
- Anahtarlar biçiminden tanınır (OpenAI, Anthropic, GitHub, GitLab, AWS, Google, Slack, Stripe, Hugging Face, npm, JWT, PEM). Düz yazıyla yazılmış bir parolanın biçimi yoktur, tanınmaz. `onemind import` bulduğu anahtarın yerine `[key removed]` yazar. Kendi elinle dosyaya yazdığın anahtar orada kalır.
- Arama; kelimeleri, ekleri, yazım hatalarını ve duyulduğu gibi yazılanları Türkçe ve İngilizce bulur; notu kaydeden yapay zekânın eklediği kelimeleri de. Bunların hiçbiriyle ortak kelimesi olmayan soruyu hâlâ çoğu zaman kaçırır.

## Ölçüm

En çok 760 uydurma Türkçe not ve aramayı ayarlarken kullanılmamış 303 soru (`closed` ve `last` setleri), 29 Aralık 2026'da gerçek bir mesajın geçtiği kancadan geçirilerek soruldu.

| Mesaja kendiliğinden eklenen | OneMind 1.6 |
|---|---|
| doğru not ilk sırada | %63 |
| doğru not ilk üçte | %72 |
| not gerekmeyince susuyor | %90 |
| eklenen yazı, karakter | 573 |

Yapay zekâ kendisi iki ayrı sözle aradığında, doğru not 149 sorunun %95'inde ilk üçte; kaydederken eklenen kelimeler olmadan %87'sinde. Bu sorular aramayı ayarlarken de kullanıldı.

Yaklaşık 1.000 not ve 600 bilgiyle, meşgul bir Windows dizüstünde bir mesaj OneMind'ı 0,1 saniyeden az bekliyor; çünkü Claude Code (2.1.328 ve sonrası) ve Codex (0.177 ve sonrası) zaten açık duran OneMind'a soruyor. 1.6 sürümünde 0,4, 1.5'te 1,4 saniyeydi. Eski bir sürümle mi kurmuştun? İkisini de kapat, bir kez `onemind setup` çalıştır, yeniden aç.

Soru setinin cevap ya da faydalı dediği not doğru sayılır. [`bench/turkish_search.py`](bench/turkish_search.py) ölçümü tekrarlar ve soruların nereden geldiğini söyler.

Söylenmeden kaydediyor mu? Her biri 26 mesajlık üç uydurma konuşmada (Claude Code, iki kez Opus, bir kez Sonnet, küçük bir site üzerinde çalışırken) on karar, tarih, iş ve ucu açık fikir lafın arasında geçti, hiçbirinde "kaydet" denmedi. Üçünde de onu birden kaydedildi. Codex önce onda birini kaydetmişti; OneMind bunu başta daha açık söylediğinden beri aynı konuşmanın kısa halinde (14 mesaj) üç denemede de onunu kaydetti. Bu, yazarın yaptığı küçük bir deneme ve metin tam bu konuşma üzerinde düzeltildi: neyin kaydedileceğine yapay zekâ karar verir, yani kaçırabilir. `onemind web` bugün kaydedilenleri gösterir.

## Geliştirme

```bash
uv sync
```

```bash
uv run pytest
```

MIT lisansı. Tarayıcı ekranındaki yazı tipi [Geist](https://github.com/vercel/geist-font) (SIL Open Font License, [metni](src/onemind/geist-OFL.txt)).
