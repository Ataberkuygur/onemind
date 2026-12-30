"""Local note search for dictated Turkish and English questions. Standard library only.

    ix = Index("index.sqlite3")
    ix.sync((id, title, body, meta) for ...)      # incremental; notes missing from the iterable are dropped
    ix.search("kombi basıncı kaç olmalı")         # [(id, score, heading, passage)], always the best notes
    ix.context(prompt, previous=last_prompt)      # the same, but [] when no note fits the prompt

meta: stamp (mtime), private, updated (ISO day), superseded, supersedes (id or ids), project, names (other titles), asked. All of
it reaches filter(meta) -> bool. The file is a cache of the notes: delete it at any time and sync again.
"""
import collections
import contextlib
import difflib
import functools
import hashlib
import json
import math
import os
import re
import sqlite3
import threading
import unicodedata

VERSION = 5
MARKS = "çğıöşü"
PLAIN = str.maketrans(MARKS + "âîûé", "cgiosuaiue")


def asked_words(asked):
    """The search words for a note that an AI gives, each once. One that does not fit is left out: it must not cost the user the note."""
    found = {}
    for item in asked if isinstance(asked, list) else []:
        if isinstance(item, str) and 0 < len(item := " ".join(item.split())) <= 60:
            found.setdefault(item.casefold(), item)
    return list(found.values())[:12]


def lower(text):
    """Turkish lower case, unless the text is English or typed without Turkish letters: then I is i."""
    text = unicodedata.normalize("NFC", text)
    return text.replace("İ", "i").replace("I", "ı" if re.search("[çğışöüİŞĞ]", text) else "i").lower()


def words(text):
    """Words with their Turkish letters. An ending after an apostrophe is dropped: Ankara'daki -> ankara."""
    return re.findall(r"[^\W_]+(?:[.,:/-]\d+)*", re.sub(rf"(?<=\w)['’`´][a-z{MARKS}]{{1,8}}\b", "", lower(text)))


STOP = set("""
ve veya ya yahut ile de da ki mi mı mu mü ama fakat ancak lakin çünkü yani hani işte şey şeyi şeyler şeyin gibi kadar için göre doğru karşı diye bir biri birisi iki
ikisi bu şu o bunu şunu onu bunun şunun onun buna şuna ona bunda şunda onda bundan şundan ondan bunlar şunlar onlar bunları şunları onları onlara bunlara onların
bunların böyle şöyle öyle ben sen biz siz bana sana bize size beni seni bizi sizi benim senin bizim sizin bende sende bizde sizde benden senden bizden sizden kendi
kendim kendisi ne neyi neye neydi neymiş neler neleri nedir neden niye niçin nasıl nasıldı nerede neresi nereden nereye nereyi neresiydi nerde kim kimi kime kimin kimdi
kimler hangi hangisi hangisini hangisiydi kaç kaça kaçta kaçtı kaçı kaçıncı kaçar kaçtan kaçına kadara kadardı var vardı varmış yok yoktu yokmuş değil değildi evet
hayır tamam tamamdır peki sahi galiba herhalde belki sanki acaba bence sence zaten artık hala hâlâ henüz şimdi sonra önce önceki sonraki daha en çok az biraz hep her
hiç hiçbir bazı bazen bütün tüm hepsi hepsini aynı başka diğer ayrı sadece yalnız bile hatta hem hemen falan filan iyi kötü güzel lütfen canım valla vallahi yaa of ah
haa hadi bari meğer aslında bugün yarın dün geçen gelen gelecek zaman zamandı an sıra defa kere olan olarak olsun oldu olur olması olacak olmaz olmuş oluyor olabilir
olduğu et eder etti eden etmek yap yaptı yapıyor yapacak yapsın yapar yapmak dedi diyor demiş der desem deyip istiyor istedi lazım lazımdı gerek gerekiyor gereken bak
bakar bakarak ver veriyor verdi verir ettiğim ettiğimiz al aldı gel geldi geliyor git gitti gidiyor kal kaldı söyle söyledi söyler yaz yazar ekle bul koy sor soruyor
sorsana biliyor hatırla hatırlat yine gene tekrar birden tane adet falanca içeri dışarı üst alt üstüne altına içinde üzerine arada orada burada şurada oraya buraya
şuraya orası the a is are was were be been am do does did done have has had i you he she it we they me him us them my your his its our their this that these those there
here what which who whom whose when where why how and or but if then than so to in on at by for from with about into as not no yes ok okay please can could should would
will shall may might must just also only very really some any all each more most other another same hey thing one now again still
""".split())
STOP_PLAIN = {w.translate(PLAIN) for w in STOP}

# 'lab 4', '4. hafta', 'week 4': one digit that tells two notes apart. In '4 hafta sürdü' it only counts.
NUMBERED = re.compile(r"([^\W\d_]{2,}) (?:no )?(\d)(?![\w.,:/-]*\d)|(?<![\d.,:/-])(\d)\. ?([^\W\d_]{2,})")
CHOICE = re.compile(r"(tamam|ok|evet|hayir|yes|secenek|option|madde|adim|step|item|point|sik|numara|ilk|son|saat|first|last|at)")  # it answers the AI, or counts

# Finite verbs of a dictated question ('yazacagim', 'konusmustuk') say little about its subject.
ACTION = re.compile(r"(?:yor|[ea]c[ea][gk]|m[iu]s[dt]?|[dt][iu]|[ea]l[iu]|[ea]y[iu])(?:[iu]?m|[iu]?z|k|n|[dt][iu][mkn]?|l[ea]r|s[iu]n|s[ea]n[ae]?|[dt][iu]r)$")
# Endings of Turkish (and a few English) words without marks. A form belongs to a stem when what is left is a chain of these.
_NOUN = ("ler|lar|(?:s|y|n)?[iu]|[iu]?m|[iu]?n|[iu]?m[iu]z|[iu]?n[iu]z|(?:y|n)?[ea]|n?[dt][ea]n?|n?[iu]n|y?l[ea]|ki|l[iu]|s[iu]z|l[iu][kg]|"
         "c[iu]|c[ea]|[dt][iu]r|y?[dt][iu]|y?m[iu]s|y?s[ea]")
_VERB = ("m[ea][kg]?|[iu]?yor|y?[ea]c[ea][kg]|[iuea]?r|y?[iu]p|y?[ea]n|[dt][iu][kg]|m[ea]l[iu]|(?:y|i)?ken|y?[iu]nc[ea]|[iu]?l|[iu]?t|[iu]z|"
         "s[iu]n|k|y?[ea]y?[iu]m|y?[ea]l[iu]m|m[ea]z|m[iu]yor")
NOUN, CHAIN = re.compile(rf"(?:{_NOUN})*\Z"), re.compile(rf"(?:{_NOUN}|{_VERB})*\Z")
ENGLISH = {"", "s", "es", "ed", "d", "ing", "ly", "er"}
HARD = str.maketrans("bdg", "ptk")


@functools.lru_cache(200000)
def related(a, b):
    """How sure it is that two words without marks are forms of one word: 0..1."""
    if a == b:
        return 1.0
    if a[0].isdigit() or b[0].isdigit():
        return 0.0
    n = len(os.path.commonprefix((a, b)))
    ra, rb = a[n:], b[n:]
    if n >= 3 and ra and rb and ra[0] != rb[0] and ra[0].translate(HARD) == rb[0].translate(HARD) and (len(ra) == 1 or len(rb) == 1):
        ra, rb, n = ra[1:], rb[1:], n + 1  # kitap / kitabi, renk / rengi
    if n < 2:
        return 0.0
    if n >= 4 and ra in ENGLISH and rb in ENGLISH:
        return 0.95
    noun = NOUN.match(ra) and NOUN.match(rb)
    if n <= 3 and not noun or not (CHAIN.match(ra) and CHAIN.match(rb)):
        return 0.0
    if ra and rb:
        return (0.5, 0.6, 0.8 if noun else 0.6, 0.9)[min(n, 5) - 2]
    return (0.6, 0.8, 0.9, 0.95)[min(n, 5) - 2]


# Sounds: 'kloudfler', 'vorsel' and 'hatsner' share a skeleton of consonants with Cloudflare, Vercel and Hetzner.
_ENGLISH_SOUND = ((r"tch|sch|ch|sh", "s"), (r"ck|qu?", "k"), (r"ph", "f"), (r"x", "ks"), (r"c(?=[eiy])", "s"), (r"c", "k"), (r"gh|th(?=t)", ""),
                  (r"g(?=[ey])", "s"), (r"w", "v"))
_CLASS = str.maketrans("bdgqzcjw", "ptkksssv", "aeiouyh")


@functools.lru_cache(100000)  # a word stands in many notes
def sounds(word):
    """Consonant skeletons of a word without marks, read the Turkish way and the English way."""
    english = functools.reduce(lambda w, rule: re.sub(*rule, w), _ENGLISH_SOUND, word)
    return {re.sub(r"(.)\1+", r"\1", ("h" if w[:1] == "h" else "") + w.translate(_CLASS)) for w in (word, english)}


# Everyday words with the same meaning, Turkish and English: general language only, no names and no topics.
ALIKE = [g.split() for g in """
baba peder father dad|anne valide mother mom|eş karı hanım wife|eş koca husband|çocuk evlat kid child|kız kızım daughter|oğul oğlan son|kardeş abi abla sibling
yeğen kuzen nephew cousin|komşu neighbour neighbor|arkadaş dost friend ahbap|yaşlı ihtiyar old elderly|genç delikanlı young|patron sahip owner boss işveren
müşteri alıcı client customer|çalışan personel eleman employee staff|usta tamirci zanaatkar craftsman|şirket firma company business marka|ekip takım team
doktor hekim doctor|ilaç hap tablet medicine pill|reçete prescription|hastane klinik hospital clinic|ağrı sızı acı pain|ameliyat operasyon surgery
alerji allergy|egzersiz fizyoterapi antrenman exercise|ev konut daire home house|apartman bina building|çatı dam roof|zemin yer döşeme floor|duvar wall
oda room|pencere cam window|kapı door|bahçe avlu garden yard|tamir onarım tadilat repair fix|damlamak sızmak leak|ısıtma kombi kalorifer heating
soba ocak fırın oven stove|araba otomobil araç oto car vehicle|şarj dolum charge charging|akü batarya pil battery
elektrik akım electricity|yakıt benzin fuel|lastik teker tyre tire|yol rota güzergah route road|uçak uçuş flight plane|bilet ticket
seyahat gezi yolculuk tatil trip travel holiday|otel konaklama pansiyon hotel|ülke yurt memleket country|yabancı yurtdışı ihracat foreign abroad export
para ücret bedel tutar fiyat rakam maliyet price cost fee amount money|ödeme tahsilat payment pay havale transfer|fatura invoice bill|vergi kdv vat tax
maaş aylık ücret salary wage|indirim iskonto discount|zam artış increase raise|iade geri refund return|kapora avans peşinat deposit advance|bütçe budget
birikim rezerv savings reserve|borç kredi debt loan|kasa nakit cash|gider masraf harcama expense|gelir kazanç income revenue
abonelik üyelik subscription membership|limit sınır tavan eşik threshold|sözleşme anlaşma kontrat contract agreement|teklif öneri offer proposal quote
sipariş order|teslim teslimat delivery|kargo paket koli gönderi parcel package shipment shipping|gümrük customs|depo ambar warehouse storage
stok envanter stock inventory|ürün mal eşya product item goods|kırık ezik hasarlı bozuk broken damaged|garanti güvence warranty guarantee
belge evrak doküman document paperwork|imza sign signature|başvuru müracaat application apply|izin müsaade ruhsat permit permission|kural ilke şart rule policy
onay kabul approval|toplantı görüşme buluşma meeting call|randevu appointment|etkinlik organizasyon event|düğün nikah nişan wedding|davetiye davet invitation
hediye armağan gift favor|misafir konuk davetli guest|ders kurs eğitim lesson class course training|öğrenci kursiyer katılımcı student participant
sınav test imtihan exam|okul school|öğretmen hoca eğitmen teacher instructor|tarih gün date day|vade termin bitiş deadline due
ertelemek ötelemek gecikme postpone delay|başlangıç açılış start opening|saat vakit hour time|hafta week|ay month|yıl sene yıllık year annual|sabah morning
akşam gece evening night|yaz summer|kış winter|adres konum yer address location place|telefon numara cep phone number
posta mail mektup email eposta letter|mesaj sms message|cevap yanıt answer reply response|soru question|site web sayfa website page|sunucu server host
yedek yedekleme backup|veritabanı database db|hata arıza sorun bug error issue problem|uyarı alarm bildirim alert notification|sürüm versiyon version release
yayın deploy canlı release publish yayınlamak|kod yazılım code software|dal branch|birleştirmek merge rebase|bakım maintenance|şifre parola password|hesap account
ayar yapılandırma setting config|anahtar key|dosya file|klasör dizin folder|tablo çizelge table|liste list|rapor report|otomasyon otomatik akış workflow automation
ekran screen|yazıcı printer|kayıt video film|kamera camera|yüz surat face
fotoğraf resim foto görsel photo picture image|ses audio sound|müzik music|ışık light|yemek öğün meal food|ekmek somun bread|su water|çay tea|kahve coffee
fincan bardak kupa cup mug|kap kase tabak tas çanak bowl plate|yemek tarif recipe|oran karışım ölçü ratio|kedi köpek hayvan pet cat dog|mama yem food feed
deri cilt tüy skin fur|renk color colour|büyük kocaman large big|küçük minik ufak small|ucuz cheap|pahalı expensive
hızlı çabuk fast quick|yeni new|eski old previous|değişiklik değişmek change|karar decision|plan plans|hedef amaç goal|iptal cancel|sipariş ısmarlamak order
satmak satış sale sell|durmak kalmak stop|taşımak nakliye transport move|ayrılmak bırakmak çıkmak leave quit
sorumlu yetkili muhatap responsible contact|yasak forbidden|gerekli zorunlu required
""".replace("\n", "|").split("|") if g.strip()]
_ALIKE = collections.defaultdict(list)
for _group in ALIKE:
    for _w in _group:
        _ALIKE[_w.translate(PLAIN)[:3]].append((_w.translate(PLAIN), _group))


def alike(plain):
    """Other words with the meaning of this one."""
    return {o for w, group in _ALIKE[plain[:3]] if related(plain, w) >= 0.8 for o in group if o.translate(PLAIN) != w}


# Signs in the prompt (without marks) and their weight in Index.fits(). Fitted by logistic regression on 937 open questions.
SIGNS = {name: re.compile(sign) for name, sign in dict(
    past=r"\b(neydi|nedi|kimdi|kacti|kactaydi|hangisiydi|nasildi|neresiydi|nereydi|neresindeydi|zamandi|m[iu]yd[iu]\w*|vardi|hani|kadardi|lazimdi)\b|"
         r"\w\w(m[iu]st[iu][kmn]?|yord[iu][kmn]?|[a-z][dt][iu]k|[ea]c[ea]kt[iu][kmn]?|m[ea]l[iu]yd[iu][kmn]?)\b|\b(did we|did i|was|were|had)\b",
    we=r"\b(biz|bizim\w*|bize|bizde\w*|bizi|benim|our|we|us|my)\b",
    code=r"\b(fonksiyon\w*|metod\w*|script\w*|regex|sql|sorgu\w*|css|html|json|yaml|csv|react\w*|hook\w*|component\w*|komponent\w*|bilesen\w*|test\w*|commit\w*|"
         r"branch\w*|merge|push\w*|rebase|deploy|python|javascript|typescript\w*|php\w*|bash|kod\w*|code|function|class|sinif\w*|interface|import|refactor|docker\w*|"
         r"npm|pip|satir\w*|dosya\w*|file|parametre\w*|degisken\w*|async|null|array|dizi\w*|dongu\w*|loop|exception|lint|endpoint\w*|query|bug)\b",
    this=r"^(bunu|sunu|bir|(su|bu)(?! (ay|yil|sene|hafta|gun|aksam|gece|sabah|yaz|kis|sefer|donem)\b))\b|\b(bunu|sunu)\b",
    thanks=r"\b(tesekkur\w*|sag ?ol\w*|eyvallah|iyi (geceler|aksamlar|gunler)|kolay gelsin|hosca ?kal|gorusuruz|gunaydin|bravo|aferin|eline saglik|thanks|thank you|thx|"
           r"cheers|bye|good night|mukemmel|super|harika|sahane|perfect|great|awesome|tamamdir|bosver\w*|neyse)\b",
    go=r"\b(uygula|devam|continue|go ahead|geri al|undo|kaydet|kapat|baslat|durdur|restart|run|calistir|sil|secenek\w*|son yaptig\w*|dur|bekle|onayla|ilerle|"
       r"gonder|stop|start)\b",
    ask=r"\b(ne|neydi|nedi|nere\w*|kim|kimdi|kime|kimin|kac\w{0,3}|hangi\w*|nekadar|when|where|who|which|how much|how many|m[iu]y?d?[iu]?)\b",
    general=r"\b(nedir|ne demek|neden|niye|nicin|why|what is|how do|how to|nasil (yapil|kurul|hesaplan|calis|ol)\w*|farki ne|hangi ulke\w*|baskent\w*|dunya\w*)\b"
    ).items()}
# Facts of record: a note answers these only when it holds the word or the shape of the answer.
RECORDS = [(re.compile(asked), re.compile(held)) for asked, held in (
    (r"\bsoy(ad|isim)|surname|last name", r"soyad|surname"), (r"\bdogum (gun|tarih|yil)|birthday", r"dogum|birthday"),
    (r"\b(telefon|cep|gsm) ?(no|numara)|phone number", r"\b0?5\d\d|\+\d\d|\b\d{3} \d\d"), (r"\b(e-?)?(mail|posta) adres|email address", r"@\w"),
    (r"\bplaka|license plate", r"plaka|\b\d\d [a-z]{1,3} \d\d"), (r"\b(sifre|parola|password|pin kod)", r"sifre|parola|password|\bpin\b"),
    (r"\biban", r"\biban|\btr\d\d"), (r"\b(vergi|kimlik|tc|cip|pasaport|sicil|uye|musteri|police|seri) (no|numara)", r"\d{6}"),
    (r"\bkac yas|\byasi (kac|ne)|how old", r"\d+ yas|years old|\byas"), (r"\b(sokak|acik|tam) adres|street address", r"\b(sok|sokak|cad|cadde|mah|street|no)\b"))]
WEIGHTS = dict(past=0.5, we=0.6, code=-1.3, this=-1.25, thanks=-2.4, go=-1.25, ask=1, general=-2.5, score=4, length=-1.6, second=0.25, cover=0.55, alone=-1,
               main=-0.7, record=-2.5)  # main < 0: the score counts the rarest word in full already, and one rare word alone proves little


def parts(body, size=700):
    """(heading, text) pieces of a note, cut at headings and at the size, long paragraphs at sentences."""
    heading, buffer, out = "", [], []

    def flush():
        if any(b.strip() for b in buffer):
            out.append((heading, "\n".join(buffer).strip()))
        buffer.clear()
    for line in body.strip().split("\n"):
        if re.match(r"#{1,6}\s", line):
            flush()
            heading = line.lstrip("# ").strip()
            continue
        for piece in re.findall(rf"(?s).{{1,{size}}}(?:(?<=[.!?…;])\s+|\Z)|.{{1,{size}}}", line) if len(line) > size else [line]:
            if sum(map(len, buffer)) + len(piece) > size:
                flush()
            buffer.append(piece)
    flush()
    return out or [("", "")]


class Index:
    K, B, TITLE, HEAD, PROJECT = 1.6, 0.75, 2.0, 1.5, 1.2  # BM25, and what a word in the title, heading or project name counts
    ASKED, STRICTER = 0.85, 0.3  # what a word counts that only stands in `asked`, and what context() needs more when it goes by these
    POWER, COVER, VERB, SYNONYM, OTHER_MARKS = 1.2, 2.0, 0.35, 0.5, 0.3
    PREVIOUS, OLD, NEW, UNDATED = 0.6, 0.5, 0.15, 0.4
    SURE, TAIL = -0.7, 0.6  # context(): what the best note needs, and what the others need of the best score
    CHANGED, SUBJECT = 0.15, 0.3  # what a newer note needs of the best score, and of the words that the best one matched

    def __init__(self, path):
        self.db, self.seen, self.lock = sqlite3.connect(path, check_same_thread=False), None, threading.RLock()
        try:
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
        except sqlite3.DatabaseError:
            self.db.close()  # Windows does not delete a file that is still open
            raise
        self.db.execute("PRAGMA cache_size=-65536")  # 64 MB: with less, a first index of a thousand notes takes twice as long
        if version != VERSION:
            self.db.executescript(f"""{"".join(f"DROP TABLE IF EXISTS {t};" for t in ("note", "part", "post", "word"))}
                CREATE TABLE note(n INTEGER PRIMARY KEY, id TEXT UNIQUE, title TEXT, stamp TEXT, meta TEXT);
                CREATE TABLE part(p INTEGER PRIMARY KEY, n INTEGER, heading TEXT, text TEXT, size INTEGER);
                CREATE TABLE post(term TEXT, p INTEGER, tf REAL, n INTEGER, size INTEGER, hint INTEGER, PRIMARY KEY(term, p)) WITHOUT ROWID;
                CREATE TABLE word(term TEXT PRIMARY KEY, plain TEXT, sound TEXT, sound2 TEXT) WITHOUT ROWID;
                CREATE INDEX part_n ON part(n); CREATE INDEX post_p ON post(p); CREATE INDEX word_p ON word(plain);
                CREATE INDEX word_1 ON word(sound); CREATE INDEX word_2 ON word(sound2); PRAGMA user_version={VERSION};""")
            if os.path.isfile(path):
                os.chmod(path, 0o600)  # it holds the text of private notes too

    def sync(self, notes):
        """Bring the index to exactly these notes; returns how many changed. A note whose meta['stamp'] is known is not read:
        body may be a function. Without a stamp the content is hashed."""
        with self.lock, self.db:
            known, changed = dict(self.db.execute("SELECT id, stamp FROM note")), 0
            self.spelt = set()  # words that the table has got from us
            for id, title, body, meta in notes:
                stamp = str(meta.get("stamp") or "")
                if not stamp or known.get(id) != stamp:
                    body, head = body() if callable(body) else body, json.dumps(meta, ensure_ascii=False, sort_keys=True, default=str)
                    stamp = stamp or hashlib.sha256(f"{title}\0{head}\0{body}".encode()).hexdigest()
                    if known.get(id) != stamp:
                        self._drop(id)
                        self._add(id, title, body, meta, stamp, head)
                        changed += 1
                        if changed % 200 == 0:
                            self.db.commit()  # a hook has seconds only: the next one goes on from here
                known.pop(id, None)
            for id in known:
                self._drop(id)
        return changed + len(known)

    def _drop(self, id):
        for (n,) in self.db.execute("SELECT n FROM note WHERE id=?", (id,)).fetchall():
            self.db.execute("DELETE FROM post WHERE p IN (SELECT p FROM part WHERE n=?)", (n,))
            self.db.execute("DELETE FROM part WHERE n=?", (n,))
            self.db.execute("DELETE FROM note WHERE n=?", (n,))

    def _add(self, id, title, body, meta, stamp, head):
        n = self.db.execute("INSERT INTO note(id, title, stamp, meta) VALUES(?,?,?,?)", (id, title, stamp, head)).lastrowid
        shared = {w: self.PROJECT for w in words(meta.get("project") or "")}
        shared.update((w, self.TITLE) for w in words(f"{title} {meta.get('names') or ''}"))
        hints = {w for phrase in meta.get("asked", []) if isinstance(phrase, str) for w in words(phrase)}
        for heading, text in parts(body):
            tf = collections.Counter(words(text))
            size = sum(tf.values())
            tf.update({w: self.HEAD for w in words(heading)})
            tf.update(shared)
            for w in hints:
                tf.setdefault(w, 0)
            p = self.db.execute("INSERT INTO part(n, heading, text, size) VALUES(?,?,?,?)", (n, heading, text, size)).lastrowid
            self.db.executemany("INSERT INTO post VALUES(?,?,?,?,?,?)", ((w, p, f, n, size, w in hints) for w, f in tf.items()))
            plain = [(w, w.translate(PLAIN)) for w in tf if w not in self.spelt]
            self.spelt.update(tf)
            self.db.executemany("INSERT OR IGNORE INTO word VALUES(?,?,?,?)", ((w, q, min(k), max(k)) for w, q in plain for k in [sounds(q)]))

    @contextlib.contextmanager
    def _snapshot(self):
        """Ranking and reading see the same notes, even when another process is updating the file."""
        with self.lock:
            self.db.execute("BEGIN")
            try:
                self.db.execute("SELECT 1 FROM note LIMIT 1").fetchone()
                yield
            finally:
                self.db.rollback()

    def _load(self):
        """Note heads in memory; read again when any process changed the file."""
        state = (self.db.execute("PRAGMA data_version").fetchone()[0], self.db.total_changes)
        if state == self.seen:
            return
        self.seen, self.forms = state, functools.lru_cache(20000)(self._forms)
        self.notes = {n: (id, title, json.loads(meta)) for n, id, title, meta in self.db.execute("SELECT n, id, title, meta FROM note")}
        self.average = max(40, self.db.execute("SELECT avg(size) FROM part").fetchone()[0] or 0)  # among short facts a normal note is not a long one
        number = {note[0]: n for n, note in self.notes.items()}
        self.newer = {}
        for n, (id, title, meta) in self.notes.items():
            old = meta.get("supersedes") or []
            self.newer.update((number[o], n) for o in ([old] if isinstance(old, str) else old) if o in number)

    def _range(self, start, extra="", *args):
        return self.db.execute(f"SELECT term, plain FROM word WHERE plain >= ? AND plain < ? {extra}", (start, start + "\uffff", *args))

    def _forms(self, word, marked):
        """{word of the notes: 0..1} for one word of a question. marked: the question was written with Turkish letters."""
        plain, found = word.translate(PLAIN), {}
        for term, p in self._range(plain[:3] if len(plain) > 4 else plain[:2]):
            if r := related(plain, p):
                n = len(os.path.commonprefix((plain, p)))
                if marked and word[:n] != term[:n] and term != p:  # kışın is not kişi, but a note may be typed without marks: kisin
                    r *= self.OTHER_MARKS
                found[term] = r
        if m := re.fullmatch(r"(\w*[aeiou][^aeiou])[iu]([^aeiou])", plain):  # sehir / sehri
            found = {**{t: 0.8 for t, p in self._range(m[1] + m[2]) if CHAIN.match(p[len(m[1]) + 1:])}, **found}
        if max(found.values(), default=0) < 0.6 and len(word) >= 4 and word.isalpha():
            found.update(self._misspelt(plain))
        return found

    def _misspelt(self, word):
        out = {}
        for n in range(len(word), 3, -1):  # by sound, without its endings if need be
            keys = [k for k in sounds(word[:n]) if len(k) >= 3] if CHAIN.match(word[n:]) else []
            marks = ",".join("?" * len(keys))
            for term, p in self.db.execute(f"SELECT term, plain FROM word WHERE sound IN ({marks}) OR sound2 IN ({marks})", keys * 2):
                near = difflib.SequenceMatcher(None, word[:n], p).ratio()
                if near >= 0.5:
                    out[term] = 0.4 + near / 2
            if out:
                return out
        if len(word) >= 5:  # by letters
            near = {t: p for t, p in self._range(word[0], "AND length(plain) BETWEEN ? AND ?", len(word) - 2, len(word) + 2) if len(set(word) ^ set(p)) < 4}
            close = difflib.get_close_matches(word, set(near.values()), 5, 0.8)
            out = {t: 0.7 for t, p in near.items() if p in close}
        return out

    def _terms(self, query, previous):
        """[[word, weight, forms]] of the question: one entry per stem."""
        out = []
        for text, share in ((query, 1.0), (previous or "", self.PREVIOUS)):
            tokens = words(text)
            marked, numbers = any(c in MARKS for w in tokens for c in w), {
                b or c for a, b, c, d in NUMBERED.findall(lower(text)) if not CHOICE.match((a or d).translate(PLAIN)) and (a or d) not in STOP}
            for w in tokens:
                if len(w) < 2 and w not in numbers or w in (STOP if marked else STOP_PLAIN):
                    continue
                plain, forms = w.translate(PLAIN), dict(self.forms(w, marked))
                for o in alike(plain):
                    for t, r in self.forms(o, True).items():
                        if r >= 0.6:
                            forms[t] = max(forms.get(t, 0), self.SYNONYM * r)
                weight = share * (self.VERB if ACTION.search(plain) else 1)
                same = next((g for g in out if related(g[0], plain) >= 0.8), None)
                if same:
                    same[1] = max(same[1], weight)
                    same[2] = {t: max(forms.get(t, 0), same[2].get(t, 0)) for t in {**forms, **same[2]}}
                else:
                    out.append([plain, weight, forms])
        return out

    def rank(self, query, previous=None, project=None, asked=True):
        """([(score, note, passage)] best first, {passage: {term number: share of its weight}}, [weight of each term])."""
        self._load()
        N, terms, scores, hits, weights, owner = len(self.notes), self._terms(query, previous), collections.Counter(), collections.defaultdict(dict), [], {}
        for i, (word, weight, forms) in enumerate(terms):
            tf, df, sizes, hints = collections.Counter(), {}, {}, {}
            for t, p, c, n, size, hint in self.db.execute(f"SELECT * FROM post WHERE term IN ({','.join('?' * len(forms))})", list(forms)):
                if not c and not asked:
                    continue
                if hint and asked:
                    hints[p] = max(hints.get(p, 0), forms[t])
                tf[p] += c * forms[t]
                owner[p], sizes[p] = n, size
                df[n] = max(df.get(n, 0), forms[t])
                hits[p][i] = max(hits[p].get(i, 0), forms[t])
            d = sum(df.values())  # all forms of a word are one term, so a rare form of a common word is not rare
            weights.append(weight * math.log(1 + max(0, N - d + 0.5) / (d + 0.5)) ** self.POWER)
            for p, c in tf.items():
                real = c * (self.K + 1) / (c + self.K * (1 - self.B + self.B * sizes[p] / self.average))
                scores[p] += weights[i] * max(real, self.ASKED * hints.get(p, 0))
        best, whole = {}, sum(weights) or 1
        for p, s in scores.items():  # in a short question every word counts, a dictated one is mostly filler
            s *= (sum(weights[i] * r for i, r in hits[p].items()) / whole) ** (self.COVER / len(terms))
            if s > best.get(owner[p], (0, 0))[0]:
                best[owner[p]] = (s, p)
        for n, (s, p) in list(best.items()):  # a replaced note lends its score to the one that replaced it
            if n in self.newer or self.notes[n][2].get("superseded"):
                best[n] = (s * self.OLD, p)
            if n in self.newer and s * 0.95 > best.get(self.newer[n], (0, 0))[0]:
                new = self.newer[n]
                best[new] = (s * 0.95, best[new][1] if new in best else self.db.execute("SELECT min(p) FROM part WHERE n=?", (new,)).fetchone()[0])
        top = sorted(((s, n, p) for n, (s, p) in best.items()), reverse=True)
        meta = {n: self.notes[n][2] for s, n, p in top[:40]}
        days = sorted({m["updated"] for m in meta.values() if m.get("updated")})
        for i, (s, n, p) in enumerate(top[:40]):  # the newer of two notes that fit alike
            age = days.index(meta[n]["updated"]) / len(days) if meta[n].get("updated") else self.UNDATED
            top[i] = (s * (1 + self.NEW * age) * (1.3 if project and meta[n].get("project") == project else 1), n, p)
        return sorted(top, key=lambda t: -t[0]), hits, weights

    def search(self, query, limit=10, filter=None, private=False, previous=None, project=None):
        """The best notes, whatever they are worth: [(id, score, heading, passage)]."""
        with self._snapshot():
            return self._read(self._open(self.rank(query, previous, project)[0], filter, private)[:limit])

    def context(self, query, limit=5, filter=None, private=False, previous=None, project=None):
        """Notes to put before the model unasked: nothing when none fits, or when what fits best is private.
        A decision may have changed: newer notes about the same thing come right after the best one, even when they fit less well."""
        with self._snapshot():
            if SIGNS["thanks"].search(lower(query).translate(PLAIN)):
                previous = None
            for asked in (False, True):  # what stands in the notes comes first; the words that an AI added are for a question that finds nothing there
                ranked, hits, weights = self.rank(query, previous, project, asked)
                best = self._open(ranked, filter, private)
                if best and not private and self.notes[ranked[0][1]][2].get("private"):
                    return []
                if best and self.fits(query, best, hits, weights) >= self.SURE + asked * self.STRICTER:
                    top = best[0]
                    newer = [r for r in best[1:] if r[0] >= top[0] * self.CHANGED and self._changes(top, r, hits, weights)][:2]
                    rest = [r for r in best[1:limit] if r[0] >= top[0] * self.TAIL and r not in newer]
                    return self._read([top, *newer, *rest][:limit])
            return []

    def _changes(self, old, new, hits, weights):
        """Whether a later note is about the same thing, so that it may say what holds now."""
        day = [self.notes[r[1]][2].get("updated") or "" for r in (old, new)]
        told, tells = (hits.get(r[2], {}) for r in (old, new))
        return day[1] > day[0] and sum(min(r, tells.get(i, 0)) * weights[i] for i, r in told.items()) >= self.SUBJECT * sum(
            r * weights[i] for i, r in told.items())

    def _open(self, ranked, filter, private):
        meta = {n: self.notes[n][2] for s, n, p in ranked}
        return [r for r in ranked if (private or not meta[r[1]].get("private")) and (not filter or filter(meta[r[1]]))]

    def _read(self, ranked):
        return [(self.notes[n][0], s, *self.db.execute("SELECT heading, text FROM part WHERE p=?", (p,)).fetchone()) for s, n, p in ranked]

    def signals(self, query, best, hits, weights):
        """What speaks for and against the best note, as numbers. None of them grows with the number of notes."""
        text, (s, _n, p) = lower(query).translate(PLAIN), best[0]
        once = math.log(1 + (len(self.notes) - 0.5) / 1.5) ** self.POWER  # the weight of a word that one note has
        held = lower(" ".join(self._read(best[:1])[0][2:])).translate(PLAIN)
        records = [shape for asked, shape in RECORDS if asked.search(text)]
        out = {k: min(2 if k in ("code", "past") else 1, sum(1 for _ in sign.finditer(text))) for k, sign in SIGNS.items()}
        out["general"] *= not (out["we"] or out["past"])  # 'why did we choose it' is for the notes, 'why is the sky blue' is not
        strong = sorted((r * weights[i] / once for i, r in hits.get(p, {}).items()), reverse=True)
        return dict(out, score=math.log(0.2 + s / once), length=math.log(1 + len(words(query))), second=strong[1] if len(strong) > 1 else 0,
                    cover=sum(strong) * once / (sum(weights) or 1), alone=1 - (best[1][0] / s if len(best) > 1 else 0),
                    main=weights.index(max(weights)) in hits.get(p, {}),
                    record=bool(records) and not any(r.search(held) for r in records))

    def fits(self, query, best, hits, weights):
        return sum(WEIGHTS[k] * v for k, v in self.signals(query, best, hits, weights).items())
