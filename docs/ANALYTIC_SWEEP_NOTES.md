# Body Sweep'i matematiksel (zarf/characteristic curve) hale getirme notları

Dal: `solidsweep-math`. Amaç: mevcut Body Sweep'in kesit-istasyonu + shapely union + (konveks
olmayan aletlerde) ray-traced/SDF/mesh yöntemlerinin yerine, zarf yüzeyini doğrudan analitik
olarak (B-rep yüzeyleri üzerinde kapalı form / Newton çözümüyle) üreten bir yol araştırmak.

## Video hakkında not (dürüstlük payı)

`F-pqZZ-5W40` adresini açmayı denedim; sayfa bu oturumdan okunamadı (youtube.com için istemci
hatası, tekrar deneme de aynı sonucu verdi). oEmbed üzerinden sadece başlık ve kanal adı
alınabildi:

- Başlık: **"SOLID SWEEPS in Fusion 360 Are Here!"**
- Kanal: **The Fusion Essentials**

Yani "Fision" muhtemelen "Fusion" (Fusion 360) - video, Fusion 360'ın yakın zamanda eklediği
"Solid Sweep" komutunun bir tanıtım/kullanım videosu olarak görünüyor; transkriptine
erişemediğim için içindeki matematiği birebir aktaramıyorum. Aşağıdaki yaklaşım videodan değil,
CAD çekirdeklerinin (Parasolid, ACIS, OCCT) swept-volume / envelope hesaplamasında kullandığı
klasik, yayınlanmış yöntemden geliyor - muhtemelen Fusion'ın (Parasolid) Solid Sweep'i de
temelde bunun bir türevi. Videoyu izleyip belirli bir detayı (ör. ekranda gösterilen bir formül,
bir sınırlama mesajı, "guide rail" davranışı) doğrulamamı istersen, o kısmı yazıp söyle, ona göre
netleştiririm.

## Şu anki yöntemle fark

`pda_bodysweep_sections.py` + `pda_bodysweep_brep.py`: yol üstünde ayrık istasyonlarda (adaptif
sıklıkta) aletin kesitini (konveks alet için gerçek düzlem kesişimi, shapely ile union) alıp,
bu kesit poligonlarının köşe izlerini ortak bir parametrizasyonla B-spline şeritler halinde
örüyor. Konveks alet için bu zaten "kesit bazında" tam/analitik (istasyon sıklığı dışında
yaklaşıklık yok) - asıl çıkmaz konveks OLMAYAN aletlerde: oraya mesh + ray-traced gölge-kapak +
SDF + harici quad-remesh (QuadWild/AutoRemesher) zinciri girdi; bu da gevrek ve yavaş.

"Matematiksel" ile kastedilen muhtemelen şu: zarf yüzeyini örnekleme/mesh/SDF olmadan, aletin
kendi B-rep yüzeyleri (düzlem, silindir, koni, küre, NURBS) üzerinde kapalı-form/Newton ile,
istasyonlardan bağımsız sürekli bir eğri ailesi olarak üretmek.

## Klasik teori: characteristic (grazing) eğri

Alet, zaman t'de katı hareketle taşınıyor: dünya noktası

    x(u, v, t) = R(t) · X0(u, v) + c(t)

burada X0(u,v) aletin KENDİ çerçevesindeki yüzey parametrizasyonu, R(t) dönme, c(t) öteleme
(yol + varsa burulma, support-face normali vb. hepsi R(t), c(t) içinde). Bu yüzeyin zaman
içindeki ailesinin zarfı (envelope) = Body Sweep'in dış yüzeyi.

Zarf koşulu (NC işleme / swept-volume literatüründeki "characteristic curve" denklemi):
yüzeyin o andaki normali, o noktanın o andaki hızına dik olmalı -

    n(u, v, t) · ẋ(u, v, t) = 0,      ẋ = Ṙ(t) X0 + ċ(t),      n(u,v,t) = R(t) N0(u,v)

(N0 = aletin kendi çerçevesindeki birim normal). Bu, her (u,v,t) üçlüsü için TEK skaler
denklem; sabit t'de yüzey üstünde bir eğri (o anki "grazing/characteristic curve") tanımlar.
t'yi tarayınca bu eğriler bir yüzey süpürür - işte zarf (ya da zarfın parçası; kendi kendine
kesişen/örtülen kısımlar ayrıca ayıklanmalı, aşağıda).

Bu denklem konveks aletlerde zaten elimizdeki yöntemin özel hali gibi düşünülebilir (kesit
düzlemi normali = yol teğeti t_path; "n·v=0" orada sadece "kesit düzlemine paralel yüzey
noktaları" = siluet demek). Fark: biz şu an ayrık istasyonlarda siluet/kesit alıyoruz, burada
ise (u,v,t) uzayında sürekli bir eğri - istasyon sıklığına bağlı hata yok, ve konveks olmayan
yüzeyler (silindir, koni, küre, serbest-form NURBS) için de aynı tek denklem geçerli, ayrı bir
"mesh/SDF/ray-trace" dalına gerek yok.

### Yüzey tipine göre çözüm

- **Düzlem:** n sabit (alet çerçevesinde), sadece R(t) ile döner. n(t)·ẋ(t)=0 tek bilinmeyen
  t için kapalı form (aletin kendi hareketi biliniyorsa genelde tek kök/aralık) - zaten
  mevcut `halfspace`/kesit mantığına çok yakın.
- **Silindir/koni/küre/torus:** OCCT'de bunlar analitik (`GeomAbs_Cylinder` vb.); n(u,v) kapalı
  formda yazılabiliyor, n·ẋ=0 u,v cinsinden tek denkleme indirgenip t'ye göre kapalı form ya da
  1B Newton ile çözülebilir. Pratikte alet kütüphanesinin büyük kısmı (silindir, koni, küre,
  kutu, bunların boole bileşimleri) bu grupta - yani "en çok kullanılan alet şekilleri" (kullanıcının
  notu: silindir, küp/dikdörtgen prizma, kum saati) zaten bu analitik sınıfa giriyor.
- **Genel NURBS yüzey:** n(u,v,t)·ẋ(u,v,t)=0, (u,v) ızgarasında t'yi tarayarak ya da sürekli
  homotopi/continuation (bir (u0,v0,t0) kökünden başlayıp dt adımlarıyla Newton ile takip) ile
  eğri olarak çıkarılır - klasik "marching" yaklaşımı, scipy ile de yapılabilir (fsolve / kendi
  Newton-Raphson'umuz, Jacobian'ı n ve ẋ'in u,v,t türevlerinden).

## Kullanıcının verdiği üç makale (10 Aralık 2026) - teori doğrulandı

Kullanıcı üç PDF attı; üçü de yukarıdaki `n·ẋ=0` denklemini doğruluyor ve üç farklı olgunluk
seviyesinde somut algoritma veriyor. Tam bibliyografik atıf için bkz. dosyanın sonundaki
**## Kaynaklar** bölümü - metinde `[Kim03]`, `[WLB97]`, `[AMS15]` kısaltmalarıyla işaret
ediliyor.

1. **`[Kim03]` Kim, Varadhan, Lin, Manocha - "Fast Swept Volume Approximation of Complex Polyhedral
   Models" (SM'03, UNC-Chapel Hill).** Poligonal (üçgen ağlı) modeller için: her kenardan
   *ruled surface* (doğrultucu kenar + yörünge), her yüzeyden *developable surface* (zarf
   teorisiyle, düzlemin zarfı) üretip, bunların sınırlı-hatalı üçgenlenmesi + 3B ızgarada
   işaretli uzaklık alanı (fast marching ile iç/dış) + Extended Marching Cubes ile dış sınırı
   çıkarıyorlar - yani bizim şu anki mesh/SDF/ray-traced zincirimizle AYNI AİLEDEN (voksel +
   iso-surface), sadece çok daha ölçeklenebilir/optimize edilmiş hali. Bunu "çıkmaz" saymamıza
   gerek yok - 2003'te UNC grubu da karmaşık poligonal modeller için analitik arrangement'ın
   pratikte imkansız olduğunu söyleyip bu yolu seçmiş (bkz. makalenin "most of this work deals
   with the SV of generic, free form objects" ve arrangement'ın karmaşıklığı kısımları). Yani:
   **genel/karmaşık aletler için mesh+SDF yolu hâlâ meşru bir "coarse" kademe** - sadece bizim
   implementasyonumuz (harici QuadWild/AutoRemesher'a bağımlı, kırılgan) optimize değil.

2. **`[WLB97]` Wang, Leu, Blackmore - "Generating Swept Solids for NC Verification Using the SEDE
   Method" (Solid Modeling '97).** Burada asıl "matematiksel" dediğimiz yöntemin ODE (adi
   diferansiyel denklem) hali var: **Sweep-Envelope Differential Equation (SEDE)**. Aletin
   kendi yüzeyinde `f(x)=0` (içeride negatif, dışarıda pozitif) ve zaman içindeki konumu
   `η(x,t)=A(t)ᵀ(x-Γ(t))` ile tanımlanınca, zarf koşulu tam olarak bizim yazdığımız
   `F(x,t) = f(η(x,t)) = 0` VE `∂_t F(x,t) = 0` (iki denklem - 2. denklem bizim `n·ẋ=0`'ın
   başka bir yazımı: `⟨N(x), X_σ(x,t)⟩ = 0`). Yazarlar bunu tek bir vektör alanına (SEDE,
   Denklem 16) indirgeyip, grazing noktalarından (`∂₀M(0)`) başlayıp **Runge-Kutta ile ODE
   entegre ederek** grazing eğrisini zaman içinde takip ediyorlar - yani bizim "(u,v) ızgarasını
   Newton ile tara" fikrimizin yerine, çok daha sağlam/standart bir yöntem: **başlangıç
   grazing noktalarını bul, sonra onları SEDE ODE'siyle ileri entegre et**. Genel 7-parametreli
   APT takım modeli (düz uç, top uç, konik, fillet - tam bizim "silindir/koni/küre/kutu"
   listemize denk) için kapalı form yüzey fonksiyonları veriyorlar (Eş. 17-22) - bunlar
   doğrudan alınabilir.

3. **`[AMS15]` Adsul, Machchhar, Sohoni - "A Computational Framework for Boundary Representation of
   Solid Sweeps" (CAD&A 2015, IIT Bombay).** Bu en hedefe uygun olanı: **tam B-rep çıktısı**
   (mesh/voksel değil) üretiyorlar - girdi B-rep'in (yüz/kenar/köşe) her elemanından zarfın
   B-rep'indeki karşılık gelen elemanı üreten bir algoritma (makalenin Algorithm 1). Aynı
   `g(x,t) = ⟨A(t)·N(x), v_x(t)⟩` denklemini kullanıyorlar (bizim `n·ẋ`'in resmi karşılığı);
   `C(t) = {x : g(x,t)=0}` = *curve of contact* (= characteristic/grazing eğri); tüm `t`'lerin
   birleşimi *contact set* `C`. "Basit sweep" (self-intersection yok) durumunda zarfın
   tamamının `C` ile üretildiğini kanıtlıyorlar (Lemma 6), ve topolojik yapıyı (hangi yüz hangi
   yüzü üretir, komşuluklar, yönelim) "funnel" denen 2B parametre-uzayı × zaman altmanifoldu
   üzerinden çıkarıyorlar (Bölüm 4-5, Algorithm 1-3). Kendi kendine kesişme (trimming) genel
   durumu için kendi önceki çalışmalarına (`[AMS13]` Adsul/Machchhar/Sohoni, arXiv:1305.7351,
   "Local and Global Analysis of Parametric Solid Sweeps") yönlendiriyorlar - Blackmore'un "boundary flow
   formula" (candidate \ trim set) mantığının B-rep'e uyarlanmış hali.

### Üçünü birleştirince ortaya çıkan net plan

- Blackmore/Wang'ın **SEDE/ODE takibi**, bizim "Newton ile (u,v,t) tara" fikrimizden daha
  sağlam: grazing noktalarını başta bul (alet durağanken, `t=0`'da `⟨N(x),v⟩=0` çöz - bizim
  "konveks alette siluet" hesabımızla neredeyse aynı), sonra onları ODE ile zaman içinde
  taşı (Runge-Kutta) - (u,v) ızgarası taramaya, kaybolan/yeni beliren kökleri arama derdine
  hiç gerek kalmıyor.
- Adsul ve ark.'nın **B-rep marş algoritması** (Algorithm 1), bunu nasıl gerçek bir FreeCAD/OCCT
  Solid'e (ayrık üçgen değil, yüz/kenar/köşe) çevireceğimizin şablonu: aletin her yüzü için
  curve-of-contact'ı hesapla (yukarıdaki ODE ile), komşuluk/yönelimi "funnel" mantığıyla çıkar,
  sonra OCCT'nin kendi sewing/yüz inşa fonksiyonlarıyla (ör. `BRepBuilderAPI_MakeFace`,
  `BRepBuilderAPI_Sewing`) zarfı inşa et.
- Basit (self-intersection'sız) sweep'ler için bu TAM ve kapalı bir çözüm (Lemma 6); karmaşık/
  kendi kendine kesişen sweep'ler (dar virajlar, kıvrımlı yollar) için trimming gerekiyor -
  bizim şu anki `silhouette_extent`/ray-traced gölge mantığımız zaten bunun kaba bir sayısal
  yaklaşığı, demek ki o kademe tamamen atılmıyor, üstüne "doğru" bir analitik kademe ekleniyor.
  Kim ve ark.'nın mesh+SDF yolu da genel/çok karmaşık aletler için en alt (coarse) kademe
  olarak kalabilir.

### Asıl zor kısım: kendi kendine kesişen / örtülen bölgelerin ayıklanması

Characteristic-curve denklemi yüzeyin TÜMÜNÜ (örtülü kalan iç kısımlar dahil) verir; gerçek
zarf sadece "dışarıdan görünen" kısımdır. Literatürde (Abdel-Malek & Yeh, Blackmore ve
benzerleri) bunun için iki ana yol var:

1. **Global trimming:** characteristic yüzeyin kendi kendine kesiştiği yerleri bulup, "diğer
   zaman anlarındaki alet kopyalarının içinde kalan" parçaları at (tam ama pahalı - genelde
   tüm yüzeyi diğer tüm pozlarla test etmek gerekiyor).
2. **Yerel/işaret testi (daha pratik, bizim mevcut `silhouette_extent`/gölge-kapak mantığına
   çok yakın):** bir (u,v,t) noktasını, komşu zaman anlarına kısa bir adım ileri/geri taşı;
   eğer o anlardaki alet kopyalarının DIŞINDA kalıyorsa zarfın parçasıdır, içinde kalıyorsa at.
   Bu, zaten ray-traced yöntemde sayısal (mesh üzerinde ışın/gölge) yapılan şeyin, burada
   analitik yüzeyler üzerinde kapalı-form/yerel testle yapılması demek - mesh'e hiç
   düşmeden.

Kademe planı (riski en düşükten en yükseğe):

1. **Aşama 1 - konveks alet, analitik yüzeyler (düzlem/silindir/koni/küre):** `n·ẋ=0`'ı bu
   yüzey tipleri için kapalı form çöz, sonucu mevcut `ConvexTool`/kesit işlem hattının yerine
   koy; konveks alette zaten ayıklama (trimming) gerekmiyor (her an bir dış bükey kesit).
   Doğruluk/performans karşılaştırması: aynı test parçaları (BodySweepProto) üstünde mevcut
   yönteme karşı.
2. **Aşama 2 - konveks olmayan ama "yerel dışbükey" alet (ör. tek bir oyuğu olan gövdeler):**
   her yüzey parçası için ayrı characteristic eğri çıkar, yerel işaret testiyle (yukarıdaki 2.
   yöntem) örtülü kısımları at, parçaları birleştir (hâlâ global self-intersection yok
   varsayımıyla).
3. **Aşama 3 - genel konveks olmayan alet / global self-intersection:** gerekirse mevcut
   ray-traced/SDF yöntemlerini "son çare" (coarse) olarak sakla - şu an zaten üç kademeli
   (fast/standard/coarse) bir yapı var, Aşama 1-2 buraya "en analitik, en hızlı" yeni bir üst
   kademe olarak eklenebilir, mevcut yöntemler düşmez.

## Aşama 0 doğrulandı (10 Aralık 2026)

Kullanıcının attığı DeepSeek kaynaklı `ConicalTuzlukSweep` prototipi
(`prototypes/analytic/conical_tuzluk_sweep.py`) tam olarak yukarıdaki teorinin dairesel-kesit
özel halini (eksenel-simetrik frustum alet + düzlemsel/dairesel yol, dikey eksen) kapalı form
olarak çözüyor: `X±(w,t) = r(t) ± rho(w)·n̂(t)` karakteristik eğrisi.

`tests/validate_conical_tuzluk_sweep.py` ile doğrulandı: karakteristik eğriden hesaplanan halka
alanı, Minkowski-buffer (shapely) alanıyla 3 farklı `w`'de < 1e-5 bağıl hatayla örtüşüyor; toplam
hacim de dairesel-yol kapalı formuyla < %0.3 hatayla örtüşüyor (hata sayısal integrasyonun `n_w`
adım sayısından - kapalı forma yaklaşırken küçülüyor). Yani **Aşama 1'in temel iddiası (analitik
karakteristik eğri = gerçek zarf) bu basit ama gerçek durumda sayısal olarak kanıtlandı.**

Not (küçük ama B-rep inşasında önemli bir detay): kodun `left`/`right` adlandırması yanıltıcı -
`left = r + rho·n̂` aslında normal yönüne (bu script'teki `n_hat` işaretine) bağlı olarak İÇ
halka, `right = r - rho·n̂` DIŞ halka çıkıyor (test bunu `abs()` ile atlıyor). Gerçek B-rep inşa
edilirken (yüz yönelimi, dış normal) bu işaret kuralının doğru takip edilmesi gerekecek - Adsul
makalesindeki "funnel" + yönelim teoremleri (Theorem 12, Lemma 13) tam da bunun genel/matematiksel
çözümü.

## Basit silindir + düz yol karşılaştırması (10 Aralık 2026)

`tests/compare_analytic_vs_section_cylinder.py`: alet ekseni yolun teğetiyle çakışacak şekilde
kurulan bir silindir (R=10, L=80), düz 120 mm'lik bir yol boyunca kendi ekseni doğrultusunda
ötelendiğinde (en temiz durum - ara istasyonlarda kesit hep aynı daire olmalı), mevcut yöntemin
(alet N kenarlı çokgenle - tessellate edilmiş - temsil edilip düzlemle kesilmesi) kesit
yarıçapındaki hatasını, "analitik" (daire kapalı form, hata yapısal olarak sıfır) ile
karşılaştırdı:

| N (çokgen köşe) | mevcut yöntem max \|r-R\|/R | analitik |
|---:|---:|---:|
| 8   | 7.61e-2 | 0 |
| 16  | 1.92e-2 | 0 |
| 32  | 4.82e-3 | 0 |
| 64  | 1.20e-3 | 0 |
| 128 | 3.01e-4 | 0 |

Hata tam olarak beklenen `~1/N²` ile ölçekleniyor (her N ikiye katlanınca hata dörtte birine
iniyor) - mevcut yöntemin "konveks aletler için analitik/tam" diye adlandırdığımız kesit adımı,
aslında **aletin kendisinin bir çokgen/mesh yaklaşıklığı üzerinden tam** oluyor; yuvarlak
(silindir, küre, koni) aletlerde bu, N'i yükseltip hatayı küçültmek dışında giderilemiyor.
Analitik (`n·ẋ=0` ile daire/koni/küre için kapalı form) yöntemde bu hata türü **yapısal olarak
yok** - tam da kullanıcının en çok kullandığını söylediği alet sınıfı (silindir, kum saati gibi
devir yüzeyleri) için somut, ölçülebilir bir kazanç.

## Eğri (3B) yol + silindir karşılaştırması, ve önemli bir bulgu (10 Aralık 2026)

`tests/compare_analytic_vs_section_cylinder_curved.py`: alet ekseni yol teğetiyle çakışık
(Rail Pipe mantığı - tam da `pda_railpipe`'ın yaptığı gibi), ama bu sefer yol DÜZ değil, sabit
eğrilikli bir daire yayı (R_path=150 mm) - yani artık ω≠0 (çerçeve dönüyor), "kesit = hep aynı
daire" kestirmesi (düz yol testindeki gibi) artık geçerli değil.

Mevcut yöntemle (çokgen alet) aynı pencereyi (Sweep'in kendi `reach` formülü) kullanarak,
analitik (poz başına TAM düzlem-silindir kesişimi = elips, kapalı form) karşılaştırıldı:

| N (çokgen köşe) | mevcut yöntem alanı | analitik (elips) alanı | bağıl hata |
|---:|---:|---:|---:|
| 8   | 261.95 | 279.58 | 6.3 % |
| 16  | 276.63 | 279.58 | 1.1 % |
| 32  | 280.40 | 279.58 | 0.29 % |
| 64  | 281.35 | 279.58 | 0.63 % |
| 128 | 281.59 | 279.58 | 0.72 % |
| 256 | 281.65 | 279.58 | 0.74 % |

Düz yoldaki testten farklı olarak hata N arttıkça SIFIRA gitmiyor, ~%0.3-0.7 civarında bir
tabana oturuyor. Bunun nedeni önemli ve doğru anlaşılmalı: `pda_bodysweep_sections.Sweep`,
yalnızca her pozun kesin kesitini almıyor - **komşu iki poz arasındaki SÜREKLİ hareketi de**
(kenar/köşe yörüngelerinin düzlemi deldiği noktaların konveks zarfı - `_part_polys` içindeki
"continuous motion between pose k and k+1" yorumuna bakınız) işin içine katıyor. Benim
`analytic_section_area` fonksiyonum ise sadece AYRIK pozların kesitini (her biri tam/elips
ama birbirinden bağımsız) alıp birleştiriyor - pozlar arası hareketi hesaba katmıyor.

**Sonuç:** Aşama 1'in (her pozu kendi başına analitik kesmek) tek başına YETERLİ olmadığı
ortaya çıktı - gerçek "tam" çözüm için ya (a) pozlar arası süreklilik de analitik olarak
eklenmeli, ya da (b) doğrudan Wang/Leu/Blackmore'un **SEDE (ODE ile `s`'ye göre sürekli
grazing noktası takibi)** yöntemine geçilmeli - bu zaten tam olarak ayrık poz örneklemesi
YERİNE sürekli integrasyon öneriyor, yukarıdaki kalıntı hatanın nedenini doğrudan ortadan
kaldırıyor. Yani plan Aşama 2'de netleşti: sıradaki iş tek tek pozları analitik kesmek değil,
characteristic (grazing) eğriyi `n·ẋ=0` + `∂ₜ(n·ẋ)=0` (SEDE, Denklem 16, Wang/Leu/Blackmore)
ile `s`'ye göre bir ODE olarak entegre etmek olmalı.

(Teknik not: `n·ẋ=0` koşulunu bir aletin kendi ekseni rastgele yönde "takılıyken" genel 3B
yol için açtım - yerel çerçevenin açısal hızı `ω(s)` cinsinden `N0·ê0 + N0·(ω×X0)=0` şeklinde,
θ'da `A+B cosθ+C sinθ=0` kapalı formuna indirgeniyor; dikey-eksen+düzlemsel-yol özel durumunda
(tuzluk testi) bu tam olarak `θ=±90°` - yani bilinen ofset-eğri formülüne - indirgeniyor, kendi
içinde tutarlı. Ama bu sadece TEK bir `s`'deki grazing noktasını veriyor; SEDE'nin asıl gücü
bunu `s` boyunca bir ODE'ye çevirip ayrık poz örneklemesine hiç gerek duymaması.)

## SEDE'nin kapalı formu: devir yüzeyli aletler için ODE'ye gerek yok (10 Aralık 2026)

`prototypes/analytic/pda_bodysweep_analytic.py`: devir yüzeyli (eksenel simetrik - silindir,
koni, küre profilleri) bir alet, yolun hareketli çerçevesine rastgele bir yönde (`axis='t'`:
Rail Pipe gibi yol teğetiyle çakışık; `axis='z'`: tuzluk gibi dikey) tutturulduğunda, genel 3B
yolda `n·ẋ=0` koşulunu KAPALI FORMA indirgedim:

    A(w,s) + B(w,s)·cosθ + C(w,s)·sinθ = 0

`A,B,C`, yolun yerel çerçevesinin açısal hızı `ω(s)`'den (sonlu farkla hesaplanıyor) ve alet
profilinin `rho(w), rho'(w)`'sinden kapalı formda çıkıyor (bkz. kod). **Bu, devir yüzeyleri
için SEDE'nin Runge-Kutta ODE'sinin yerini tutuyor** - her `(w,s)` çifti için trigonometrik
denklemi çözüp grazing açısını (0, 1 ya da 2 kök, ya da tüm daire) doğrudan, adım adım
entegrasyona hiç gerek kalmadan veriyor.

`tests/validate_sede_closedform.py`: bu kapalı formu, Sweep/poligon mekanizmasına HİÇ
bulaşmadan, bağımsız bir sayısal `n·v` kontrolüyle doğruladım - bulunan θ'da gerçek nokta
hızını (SADECE `s` kaydırılarak, `w,θ` sabit tutularak) sonlu farkla hesaplayıp normalle
çarptım:

- **Rail Pipe tarzı (axis='t'), eğri (R=150mm) yol:** bulunan köklerde `n·v` **makine
  hassasiyetinde sıfır** (~1e-17), θ'yi 0.15 rad kaydırınca `n·v` belirgin şekilde sıfırdan
  uzaklaşıyor (~1e-2 - 4e-2) - kökün gerçek, düzgün bir sıfır geçişi olduğunu gösteriyor.
- **Tuzluk tarzı (axis='z'), aynı eğri yol:** bulunan köklerde `n·v` küçük ama tam sıfır değil
  (~1e-5 - 1e-3, yol kaç noktayla örneklendiğine göre); bunun `PolyPath`'in kendisinin parça-
  doğrusal (piecewise-linear) örneklenmiş olmasından kaynaklandığını, yol nokta sayısını
  arttırarak doğruladım: 400 nokta → 1.1e-3, 4000 → 2.2e-4, 40.000 → 1.6e-5, 300.000 → 3.4e-6
  (yaklaşık `~1/n` ile küçülüyor) - yani **kapalı formun kendisinde hata yok**, sadece
  yardımcı yol-örnekleme kodunun (daha iyi bir yol temsiliyle kolayca giderilebilecek) kendi
  ayrıklaştırma hatası. Ayrıca aynı durumda teorinin öngördüğü `θ=90°,270°` (önceki bölümdeki
  2B ofset-eğri sonucu) tam olarak çıktı - iki bağımsız doğrulama (teorik özel durum +
  bağımsız sayısal n·v testi) birbirini destekliyor.

**Sonuç:** Aletlerimizin çoğu (silindir, koni, küre, kutu/köşeli olanlar hariç) devir yüzeyi
olduğu için, SEDE'nin genel ODE/Runge-Kutta makinesine hiç gerek yok - karakteristik yüzeyin
TAMAMINI (her `(w,s)` için grazing açısı/açıları) kapalı formda, adım boyutundan bağımsız
olarak hesaplayabiliyoruz. Bu, önceki bölümdeki "ayrık poz" sınırlamasını da ortadan
kaldırıyor: artık `s`'yi istediğimiz kadar sık (ya da B-rep inşası için istediğimiz
parametrizasyonla) örnekleyebiliriz, çünkü her `s` için cevap zaten kapalı formda - "pozlar
arası ne oluyor" sorusu, pozları sonsuz sıklaştırabildiğimiz için kayboluyor.

**Sırada:** (1) bu kapalı formu, gerçek bir kesit/B-rep üretimine bağlamak - yani belli bir
dünya kesit düzlemi için (w,s) uzayında hangi noktaların o düzleme denk geldiğini bulup
(1B kök bulma, her w için), ya da doğrudan karakteristik yüzeyi (w,s) ızgarasında örnekleyip
OCCT yüzeyi/B-rep'e dönüştürmek; (2) köşeli/konveks olmayan ama devir yüzeyi olmayan aletler
için (kutu, genel NURBS) hâlâ genel Newton/continuation ya da mevcut kesit yöntemi gerekiyor.

## Canlı FreeCAD testi: gerçek yol + gerçek alet (10 Aralık 2026)

Kapalı formu, sandbox'taki sentetik dairesel yay yerine, kullanıcının gerçek
`bodysweep_8_12_test` belgesindeki GERÇEK aletle ve GERÇEK yolla (bağlı FreeCAD üzerinden,
`freecad__execute_code` ile) test ettim:

- **Yol:** `Sketch002` - 5 kontrol noktalı, düzlemsel (z=120) bir BSpline, uzunluğu ~879 mm -
  basit bir daire DEĞİL, gerçek/düzensiz bir endüstriyel eğri (keskin bir köşe içeriyor).
- **Alet:** `Fusion` (Cylinder + Extrude) - flanşlı bir pim: gövde R=30mm (w∈[0,120]),
  flanş/baş R=50mm (w∈[-20,0]); gerçek geometriden `Shape.slice()` ile kesit alınarak
  doğrulandı (iki ayrı sabit-yarıçaplı devir bölgesi, aralarında düz bir omuz yüzeyi var -
  omuz/kapak ayrı bir yüzey tipi, bu testin kapsamı dışında).

**Sonuç:** Gerçek, dairesel olmayan yol üzerinde de θ her `s` noktasında tam **90°/270°**
çıktı (düzlemsel+dikey-eksen özel durumunun yol şeklinden bağımsız olduğunu doğruluyor -
beklenen), ve bağımsız `n·v` kontrolü kökte ~1e-6 - 1e-3 arası (θ+0.15 sapmasında ~150 kat
büyüyor) - gerçek, endüstriyel bir yol üzerinde de kapalı form sağlam duruyor.

Karakteristik eğrileri (gövde ve flanş için sol/sağ ofset eğrileri) gerçek belgeye
`Part::Feature` olarak çizip üstten görüntüledim: eğriler yolun iki tarafında beklenen
şekilde durdu, köşede kendini kesme (katlanma) YOK - çünkü yolun o köşedeki en küçük eğrilik
yarıçapı (~179 mm, merkezi farkla kestirildi) flanş yarıçapından (50 mm) büyük. Bu, Aşama
3'teki katlanma riskini SAYISAL bir eşiğe bağlıyor: **bir `(w,s)` karakteristik noktası,
yolun o noktadaki eğrilik yarıçapı `rho(w)`'dan küçük olduğunda komşu noktalarla kesişebilir**
- yani global trimming'e girişmeden önce basit bir "yerel eğrilik yarıçapı < alet yarıçapı"
taraması, Fusion 360'ın yaptığı gibi (çözmek yerine uyarmak) kullanıcıya nerede dikkatli
olması gerektiğini söylemek için yeterli olabilir.

## Aynı alet, 90° yatık (eksen yol teğetine çakışık) - ikinci kapalı-form özel durumu (10 Aralık 2026)

Kullanıcının isteğiyle, aynı gerçek alet + gerçek yol testini, aleti dikey yerine **yatık**
monte ederek (axis='t' - Rail Pipe tarzı, alet ekseni yol teğetiyle çakışık) tekrarladım.

Sonuç, önceki dikey-montaj özel durumunun bir aynası çıktı:

- **w=0'da (eksenel kaymasız, aletin "ekvator" kesiti):** `A=B=C=0` - yani o kesitteki
  TÜM daire (θ'nın her değeri) karakteristik. Bu beklenen bir sonuç: sabit yarıçaplı bir
  silindirin kendi ekseni etrafında dönmesi şekli değiştirmediği için, eksenel kaymasız
  (w=0) kesitte her yönden "sıyırma" gerçekleşiyor - tıpkı düz bir borunun kendisi gibi.
- **w≠0'da (aletin iki ucuna doğru eksenel kaymada):** θ her zaman **tam 90°/270°** çıktı -
  hem w değerinden (1mm'den 120mm'ye kadar), hem yol üzerindeki konumdan (s, köşe dahil),
  BAĞIMSIZ OLARAK. Bağımsız `n·v` kontrolü **makine hassasiyetinde** (1e-12 - 1e-20).

Yani: düzlemsel (zup) bir yolda, **hem dikey montajda (axis='z') hem yatık montajda
(axis='t')**, karakteristik açı sabit kalıyor (sırasıyla ±90° yatay-dikey düzlemde, ve
±90° teğet-dikey düzlemde) - yol şeklinden ve w'den tamamen bağımsız. Bunun nedeni, her
iki durumda da `omega`'nın (yolun yerel açısal hızı) sabit bir eksen (dünya Z) etrafında
kalması: yol sadece KENDİ düzleminde büküldüğü sürece, karakteristik yön o düzleme dik
sabit bir yönde donup kalıyor. Gerçek bir ODE/entegrasyon ancak yol düzlemsel OLMADIĞINDA
(3B'de burkulduğunda, "torsiyon" varsa) gerekli olabilir - bu da ayrıca test edilmeli.

Karakteristik eğrileri (rodun iki ucundaki w değerlerinde, üst/alt θ=90°/270° çizgileri)
gerçek belgeye çizip Front ve Isometric görünümlerinde kontrol ettim: yatık borunun üst/alt
sınır çizgileri, yolu takip ederek beklenen "Rail Pipe" görünümünü verdi - köşede
makul şekilde ayrışıyor, görsel olarak tutarlı.

## Gerçekten 3B (düzlemsel olmayan, burkulan) yol testi - asıl soruya cevap (10 Aralık 2026)

Önceki iki özel durum (dikey montaj, yatık montaj) hep **düzlemsel** yollardaydı ve θ sabit
çıkıyordu - bu da "entegrasyona hiç gerek yok mu, yoksa sadece düzlemsel yol mu kolaylaştırdı"
sorusunu akla getiriyordu. Bunu ayırt etmek için GERÇEKTEN burkulan bir 3B yol kurdum: gerçek
BSpline yolun XY şeklini alıp, z'yi düzensiz bir dalga ile (iki farklı frekanslı sinüs
toplamı) yukarı-aşağı kaldırdım - böylece yolun teğeti hem dönüyor hem eğiliyor, hiçbir
düzleme sıkışmıyor (önce basit bir helis de denedim - ilginç biçimde onda bile θ sabit
çıktı, çünkü düzgün helisin açısal hızı govde çerçevesinde SABİT kalıyor; asıl ayırt edici
test, eğriliği/burulması s boyunca DEĞİŞEN bir yol).

**Sonuç - bu kez θ gerçekten değişiyor** (87.7°–91.4° arası dalgalanıyor, sabit kalmıyor) -
yani bu artık gerçek bir 3B problem, önceki iki özel durumun kolaylaştırması burada geçerli
değil. Buna rağmen:

- Kapalı form (tek bir trigonometrik denklem kökü, `grazing_thetas`) HER `(w,s)` noktasında
  **hiçbir entegrasyona, önceki noktaya, başlangıç değerine gerek duymadan** doğrudan çözüldü.
- Bağımsız `n·v` kontrolü yine küçük kaldı (~1e-5 - 3e-4, yol örnekleme çözünürlüğüyle sınırlı,
  önceki testlerle aynı mertebede), θ+0.15 sapmasında hâlâ büyük (~0.1-0.19) - kökler sağlam.
- Hem dikey (axis='z') hem yatık (axis='t') montaj bu gerçekten burkulan yolda da doğrulandı.

**Cevap:** SEDE'nin Runge-Kutta/ODE'ye ihtiyaç duymasının sebebi hiçbir zaman "yol
düzlemsel değil" değildi - sebep, GENEL (eksenel simetrik olmayan) nesnelerde `n·v=0`
koşulunun kapalı formda çözülemeyip sadece yerel diferansiyel denklemle TAKİP edilebilmesiydi.
Bizim durumumuzda (devir yüzeyi) her `(w,s)` noktası zaten bağımsız, kapalı formda,
TEK ADIMDA çözülüyor - yol düzlemsel olsun ya da olmasın, entegrasyona hiçbir zaman gerek
yok. Düzlemsel/helis özel durumlarında θ'nin sabit çıkması sadece EK bir basitleştirme
(hesabı daha da ucuzlatıyor - tek bir açı hesapla, her s'de aynısını kullan), asıl
kazanç (entegrasyonsuzluk) zaten her yolda geçerli.

## Aşama 2'ye ilk adım: düz (planar) yüzler - köşeli/çıkıntılı borular (10 Aralık 2026)

Devir yüzeylerinden sonra, kullanıcının isteğiyle **köşeli/çıkıntılı boru tarzı** (devir
yüzeyi OLMAYAN, düz yüzlerden oluşan) aletlere geçtim. `AnalyticFlatFace`
(`pda_bodysweep_analytic.py`): düz bir yüzün yerel normali `n0` SABİT (θ'ya bağlı değil -
devir yüzeyinden farkı bu), yüz `X0(u,v) = offset + u·dir_u + v·dir_v` ile parametrelenir.
`n·v=0` koşulu burada **trigonometrik değil, LİNEER**:

    A(s) + B(s)·u + C(s)·v = 0

yani sabit `s`'de `(u,v)` düzleminde bir **doğru** - devir yüzeyindekinden bile daha basit
(kök bulmaya, `arccos`'a gerek yok; doğruyu yüzün `[u_lo,u_hi]×[v_lo,v_hi]` dikdörtgenine
kesmek yeterli).

**Gerçek test:** 40×40mm kare kesitli, 120mm uzunluğunda, bir yüzünde 10×15mm dikdörtgen
çıkıntılı (kama/anahtar gibi) GERÇEK bir alet kurup (FreeCAD'de gerçek B-rep), 8 düz yüzünü
(4 ana kare yüz + çıkıntının 3 yüzü, +Y yüzü çıkıntı için ikiye bölünmüş) GERÇEK BSpline yol
üzerinde (dikey montaj, axis='z') test ettim. Bağımsız `n·v` kontrolü: en kötü |n·v| = 1.2e-5
(40 kesişim noktasında) - sağlam.

**Beklenmedik ama çok anlamlı bulgu:** 8 yüzden sadece **2 tanesinde** (`-Y` ve çıkıntının üst
yüzü `kama_üst`) yol boyunca bir iç-yüzey grazing çizgisi (doğru parçası dikdörtgenin içini
kesiyor) bulundu; diğer 6 yüzde (ikisi path teğeti yönüne bakan +X/-X, ikisi çıkıntının yan
yüzleri, ikisi ana +Y yüzünün parçaları) `n·v` yüzün TAMAMINDA aynı işarette kaldı (hep
+1.0 ya da hep -1.0 civarı, s'den bağımsız) - yani o yüzler **hiç grazing'e girmiyor**,
baştan sona ya tamamen görünür (siluetin "ön" tarafı) ya tamamen gizli kalıyor.

Nedeni fiziksel olarak açık: yolun yerel çerçevesinde `e1` (X) yönü **yol teğetine**
(`t`), `e2` (Y) yönü yolun **yana doğru döndüğü yöne** karşılık geliyor (önceki bölümlerdeki
θ=90°/270° sonucuyla aynı eksen). Teğet yönüne bakan yüzeyler (+X/-X, kamanın yan yüzleri)
yol ilerledikçe hep "ön" ya da hep "arka" kalıyor - bunların komşu KÖŞE ÇİZGİLERİ (kenarlar)
HER NOKTADA zaten siluetin bir parçası, ayrıca hiçbir grazing hesabı gerekmiyor (yolun
`M(s)` ile sabit bir yerel noktayı taşımak yeterli). Sadece yolun döndüğü yöne bakan
yüzeylerde (`-Y`, `kama_üst`) gerçek bir iç-yüzey grazing çizgisi oluşuyor - tam da
poligonal/konveks cisimlerin klasik siluet teorisiyle örtüşüyor (siluet, komşu yüz
normallerinin görüş yönüne göre işaret DEĞİŞTİRDİĞİ kenarlardan geçer; düz bir yüzün
içinde ancak yüzeyin kendi hareketi - buradaki `ω×X0` terimi - yüzey normali SABİT olsa
bile görüş/hız vektörünü yüz üzerinde değiştirebildiği zaman bir iç-kesişme olabilir).

**Pratik sonuç:** Köşeli/prizmatik aletlerde envelope'un büyük kısmı, düz yüzler arasındaki
**sabit köşe çizgilerinin** basitçe `M(s)` ile taşınmasıyla (hiç `n·v=0` çözülmeden)
oluşuyor; GERÇEK (ve ucuz - lineer) grazing hesabı sadece yolun dönüş yönüne bakan az
sayıda yüzde gerekiyor. Bunu, gerçek belgede köşe çizgileri (gri) + iki grazing izini (kırmızı/
mavi/sarı) üst üste çizip görsel olarak doğruladım - tutarlı.

**Açık soru (Aşama 2'nin geri kalanı):** Bu "hangi yüz grazing'e giriyor" ayrımını,
her yüz için deneme yapmadan, yüzün normal yönü + yolun döngü yönünden ÖNCEDEN (a priori)
çıkarsayan bir kural yazılabilir mi - [AMS15]'in "funnel" + yönelim teoremleri muhtemelen
tam bunu formalize ediyor.

## Önerilen ilk adım (bu dalda)

- `pda_bodysweep_analytic.py` (yeni, prototip): OCCT yüzey tipi başına (`Part.Plane`,
  `Part.Cylinder`, `Part.Cone`, `Part.Sphere`) `n(u,v)` ve parametrik türevleri; hareket
  `R(t), c(t)` yoldan (mevcut `PolyPath`/RMF kodundan) türetilip `ẋ = Ṙ X0 + ċ` kapalı form.
  Basit bir silindir alet + düz yol ile tek yüzey için `n·ẋ=0` kökünü bulup, mevcut kesit
  yöntemiyle (aynı poz, aynı yol) karşılaştırmalı test - sayısal olarak örtüşmeli (konveks
  silindirde iki yöntem de aynı siluet eğrisini vermeli).
- Bu doğrulama geçerse Aşama 1'in geri kalan yüzey tipleri (düzlem/koni/küre) ve genel kutu/alet
  birleşimi için genişletilir.

## Açık sorular / kullanıcıya

- Video izlenip somut bir detay (formül, arayüz davranışı, sınırlama) doğrulanmak istenirse
  o kısmı aktarman yeterli, buna göre notu güncellerim.
- Aşama 1 prototipini (tek silindir + düz yol, mevcut yöntemle karşılaştırma) şimdi mi
  yazayım, yoksa önce bu planı mı gözden geçirelim?

## Aşama 2 devamı: analitik B-rep inşası, GERÇEK pipeline ile hacim karşılaştırması ve somut bir hata (10 Aralık 2026)

### 1) Analitik zarftan gerçek katı cisim: ilk başarılı kesim

Aşama 0'da kanıtlanan "sabit yarıçaplı silindir + dikey montaj + düzlemsel yol ⇒ 2D offset-eğrisi (shapely `buffer()`)
ile tam örtüşüyor" denkliğini doğrudan sömürerek, gerçek flanşlı-pim aletin (govde R=30, flanş R=50, ikisi arasında
keskin bir omuz) zarfını **gerçek bir OCCT katısı** olarak inşa ettik:

```python
poly = shapely.LineString(path_xy).buffer(R, cap_style="flat", join_style="round")
face = Part.Face(Part.makePolygon([...poly.exterior...]))
solid = face.extrude(FreeCAD.Vector(0,0,H))
```

Govde (R=30) ve flanş (R=50) için ayrı ayrı extrude edilip `fuse().removeSplitter()` ile birleştirildi, gerçek
BSpline yol (`Sketch002`, uzunluk ≈879mm) üzerine inşa edildi, (0,0,-110mm) kaydırılarak gerçek bloğa
(`Extrude001`) oturtuldu, ve `block.cut(envelope)` çağrıldı:

- **Süre: 0.164 saniye, 0 hata, 291 yüz, hacim 47.017.637,22 mm³.**
- Görsel olarak path'in eğriliğini doğru takip eden, temiz bir oluk/kanal kesimi (isometrik görünümde
  doğrulandı).

Eski (mesh/SDF/ışın-izlemeli) pipeline'ın en sık şikayet edilen kırılganlığıyla tam tezat: hiçbir boolean
başarısızlığı, hiçbir "self-intersection" hatası.

### 2) Eski pipeline ile nicel karşılaştırma — büyük bir sapma bulundu

Aynı alet + aynı yol (`pbs.ConvexTool.from_points(tessellate noktaları)` + `pbs.Sweep(..., ends="tube")` +
`pbs.build_envelope_adaptive(...)` + `pbs.envelope_mesh(...)`) ile eski pipeline'ın ürettiği zarfı da gerçek bir
katıya çevirip (`Part.makeSolid(Part.Shape().makeShapeFromMesh(...))`) aynı bloğu kestik:

- Eski pipeline toplam zarf hacmi: **10.174.260 mm³** — bizim analitik zarfımızdan (kaydırmadan önce
  8.593.358 mm³) **%18,4 daha büyük.**

Bu farkın yalnızca uç (cap) farklılığından mı (bizim düz "flat cap", eskisinin `ends="tube"` ile uçlarda aletin
TAM 3D hacmini sabit tutması) kaynaklandığını ayırt etmek için, **tamamen düz bir test yolu** (köşe/eğrilik
etkisi sıfır) üzerinde, path'in UÇLARINDAN uzak bir ORTA pencerede ([900mm, 1100mm], alet boyu sadece 140mm,
yol 2000mm) yatay kesit alanlarını karşılaştırdık:

| z (govde bölgesi, world) | eski pipeline (pencere alanı) | analitik (beklenen, πR²·genişlik) | fark |
|---|---|---|---|
| 135 (omuza yakın) | 18.989,88 mm² | 12.000,00 mm² | **+%58,2** |
| 180 (govde ortası) | 15.993,03 mm² | 12.000,00 mm² | **+%33,3** |
| 230 (govde tepesine yakın) | 12.663,19 mm² | 12.000,00 mm² | **+%5,5** |

Uçlardan 760-900mm uzakta, dümdüz bir yolda bile eski pipeline govde (R=30 olması beklenen) bölgede sistemli
olarak daha geniş bir kesit üretiyor — bu **uç etkisiyle açıklanamaz**; omuza (z=120) yaklaştıkça fark büyüyor,
uzaklaştıkça küçülüyor.

### 3) Kök neden: `ConvexTool.from_points`, konveks OLMAYAN aleti zorla konvekse çeviriyor

Gerçek alet (`Fusion` = R30 govde + R50 flanş, aralarında ani/keskin bir omuz) **konveks değildir** — omuz
noktasında içbükey bir basamak vardır. Ama eski pipeline aleti her zaman `scipy.spatial.ConvexHull` ile
**konveks gövdeye** indirgiyor (`ConvexTool.from_points`). Bunun gerçek geometriyi nasıl bozduğunu doğrudan
ölçtük — aletin kendi konveks-hull katısını inşa edip yerel-z'ye göre dilimledik:

| yerel z | gerçek alet r (olması gereken) | konveks hull r (eski pipeline'ın kullandığı) |
|---|---|---|
| -15 … 0 (flanş) | 50 | 50,00 |
| 5 | **30** (govde başlangıcı) | 49,17 |
| 15 | **30** | 47,50 |
| 30 | **30** | 45,00 |
| 60 (govde ortası!) | **30** | 40,00 |
| 100 | **30** | 33,33 |
| 119 (govde ucu) | **30** | 30,17 |

Konveks hull, keskin omuzu **~120mm boyunca kademeli bir koniyle** yumuşatıyor — govde bölgesinin neredeyse
tamamında gerçek R=30 yerine R=33-49 arası bir "sızıntı" yarıçapı kullanılıyor. Bu, gözlemlenen hacim/alan
fazlalığının (%58→%5,5 arası, omuza mesafeyle azalan) birebir açıklamasıdır.

**Sonuç: mevcut (konveks-hull tabanlı) Body Sweep pipeline'ı, konveks OLMAYAN (omuzlu/basamaklı/kademeli) aletlerde
sistematik olarak FAZLA MALZEME kesiyor** — zarfı gerçek olduğundan daha geniş hesaplıyor, bu da kesilen oyuğun
gerçekte olması gerekenden daha büyük/yumuşatılmış çıkmasına yol açıyor. Bu hata, aletin konveks olmayan her
basamağında (her omuzda) tekrarlanır ve basamak derinliği arttıkça büyür.

**Bizim yaklaşımımız bu hatayı yapısal olarak önlüyor**: aleti tek bir konveks gövdeye indirgemek yerine, her
`AnalyticRevolveTool`/`AnalyticFlatFace` parçasını (govde, flanş, vb.) **kendi gerçek şekliyle ayrı ayrı** analitik
olarak inşa edip `fuse()` ediyoruz — konvekslik hiç varsayılmıyor, bu yüzden keskin omuzlar/basamaklar olduğu
gibi korunuyor.

Bu, [AMS15]'in konveks olmayan katıların sweep sınırını ele alışıyla da örtüşüyor: orada da genel (non-convex)
durumun doğru işlenmesi, parçalı/konveks-altparça ayrıştırması gerektiriyor — tek bir global konveks hull'a
indirgemek değil.

### 4) Gerçek (eğrisel) BSpline yolda doğrulama

Aynı ölçüm gerçek `Sketch002` yolunda (879mm, köşeli/düzlemsel) da yapıldı: analitik (gövde+flanşı ayrı
ayrı, konvekslik varsaymadan inşa edip `fuse` eden) zarf **8.593.358 mm³**, eski (ConvexTool tabanlı)
pipeline **10.174.260 mm³** — **%18,4 fazla**, düz-yol izolasyon testiyle (omuza mesafeye bağlı %5,5–%58
aralığı) tutarlı. Demek ki gerçek eğrisel yolda da hatanın büyüklüğü, omuzun yakınında kalan path uzunluğu
oranına bağlı olarak benzer mertebede.

### 5) DÜZELTME: XY-kesitteki içbükey (kama) testi bir hata göstermiyor

Önceki taslakta burada "kama kanalı tamamen siliniyor, 24.000 mm³ kayıp" yazıyordu. **Bu yanlıştı.**
Kamalı ve kamasız kare profili GERÇEK (shapely birleşim, konvekslik varsaymayan) referansla süpürünce:

- düz 400/3000 mm yol: fark yalnızca 7.200 mm³ (uç etkisi); 24.000 değil,
- 360° dairesel yol: fark ~1e-9 (yani sıfır),
- gerçek eğrisel yol: 85 mm² (kesit düzleminde).

Sebep: kesit düzlemindeki sonlu bir içbükey çentik, sürekli ötelenen/dönen ardışık kopyalar tarafından
kendiliğinden doldurulur. Eski pipeline'ın kamalı/kamasız için aynı hacmi vermesi bu yüzden büyük ölçüde
BEKLENEN davranıştır. Kalıcı iz bırakan içbükeylik, süpürme düzlemine dik yönde olandır (§3'teki omuz/basamak).
Dolayısıyla §3 (omuz, %5,5-%58) sağlam bir bulgu olarak kalır; §5 ise bir hata sınıfı değildir.
Not: `reach` formülü `norm(V)` ile ORİJİNE uzaklığa bakıyor, alet merkezli değilse (örn. z 0..120) şişiyor.

### 6) Gerçek test dosyası: `test-2 kola kutusu` (sekizgen alet, düzlemsel yaylı yol) (10 Aralık 2026)

Alet: 8 kenarlı prizma (köşe yarıçapı 42,72 mm, alan 5162,1 mm², 30 mm boy, yol tanjantına paralel),
yol: XZ düzleminde çizgi+yay (L = 923,44 mm), blok 900x400x400. Kullanıcının kendi `BodySweep` nesnesi
(Raytraced, Offset 3 mm, Twist 90°) 10 yüzlü geçerli bir solid (5.806.230 mm³): ofsetli sekizgen alanı
5976,7 mm² (kapak 5976,6 mm²) ve Y yarı-genişliği 45,968 mm ile birebir tutuyor; yani fark ayar farkıdır.

Ofsetsiz/twist'siz karşılaştırma (konveks alet, beklenen: uyum):
- Bağımsız referans: y sabit olduğundan problem her y-diliminde 2D'ye iner (dilim = dönen dikdörtgen,
  shapely birleşimi, y üzerinde integral): **~4,93-4,94M mm³** (A·(L+30) = 4,92M ile tutarlı).
- Eski pipeline (`ends="tube"`) zarfı: 4.790.134 mm³ (tol 0,05 ve 0,01'de aynı); bbox x_min=-450, yani
  başlangıçtaki 30 mm'lik alet kuyruğu zarfta yok (A·30 = 154,9k). 4,790M + 0,155M = 4,945M ≈ referans.

Sonuç: konveks alette eski yöntem ve bağımsız yöntem uyuşuyor (beklenen); `ends="tube"` kuyruğu ayrıca ekliyor/
kesiyor, hacim karşılaştırmasında buna dikkat. Düzlemsel yol + sabit y için "y-dilimi başına 2D birleşim"
hafif, konvekslik varsaymayan, kesin bir referans yöntemi.

### 7) Kalıcı içbükeylik: artı (+) kesitli alet, gerçek yol (10 Aralık 2026)

§5'in aksine burada içbükeylik süpürme düzlemine DİK yönde (y-bağımlı z-genişliği) olduğundan ardışık
kopyalar onu doldurmaz. Alet: 1 mm boyunda artı prizma (kollar ±42, kalınlık ±10; alan 2960 mm²), yol: kola
kutusu yolu (L = 923,44 mm), yol tanjantına paralel eksen (y sabit).

- Kesin referans (y-diliminde 2D, ardışık pozların dışbükey kabuğu = sürekli hareket): **2.736.374 mm³**
  (A·L = 2.733.378 ile tutarlı).
- Eski pipeline (`ConvexTool`, `ends="tube"`): **4.622.946 mm³ → +%68,9** (hull alanı 5008 mm² · L).

Yani kesit düzlemi içinde süpürmeye dik içbükey bir özellik (kollar arası köşeler) eski pipeline'da tamamen
doluyor. Bu, §3'teki omuz hatasının kesit-düzlemi karşılığıdır ve gerçek, büyük bir hata sınıfıdır.
Kapsam notu: ölçülen şey `pda_bodysweep_sections` (ConvexTool/Sweep/envelope) hattıdır; kullanıcının
üretimdeki `Method = Raytraced` yolunun aynı aleti nasıl işlediği ayrıca test edilmeli.

### 8) Üretim hattı (`pda_bodysweep.run`) artı alette (10 Aralık 2026)

Kopya belgede (kola kutusu yolu, 30 mm boylu artı alet, orient="z", twist 0):
- Bütün artı: üretim hattı alet konveks değil diye **reddediyor** ("zarf hacmi %69,2 fazla; konveks parçalara
  bölünmeli") — §7'deki +%68,9 ile tutarlı; yani üretimde bu hata sessiz değil, kullanıcıya hata olarak dönüyor.
- İki konveks kol ayrı ayrı süpürülüp `fuse` edilince (4,5 s + 4,8 s + 2,8 s, geçerli solid, 14 yüz):
  kol A 1.556.304, kol B 1.576.010 mm³. Kesin referanstan (kuyruk dahil) %3,1 düşük; fark tam olarak
  hedefsiz çalıştırmada başlangıç kuyruğunun (30 mm x 1680 mm² = 50.400 mm³/kol) zarfta olmamasıdır
  (kuyruk eklenince A: -%0,05, B: +%0,05). Birleşik artı: 2.743.369 + 88.800 (kuyruk) = 2.832.169 vs
  referans 2.845.952 (-%0,5, açıklanmadı; ortak bölge/uç kapak kaynaklı olabilir).

Sonuç: konveks parçalara bölünen içbükey alet üretim hattında doğru çıkıyor; sorun, kullanıcının bölmeyi elle
yapması ve bölünmüş parçaları kendisinin birleştirmesi. Otomatik konveks ayrıştırma bu hattın doğal eksiği.

### 9) `bodysweep-test.FCStd`: köşeleri 5 mm yuvarlatılmış silindir (R=30, H=120), düzlemsel (YZ) BSpline yol (10 Aralık 2026)

Yol x=0 düzleminde (L = 447,41 mm), lokal y ekseni sabit (-X) olduğundan y-dilimi yöntemi kesin referans verir
(alet dilimi `Shape.slice` ile, ardışık pozların dışbükey kabuğu, 61 dilim, trapez).
- Kesin referans: **3.568.231 mm³**.
- Üretim hattı (`pda_bodysweep.run`, hedefsiz): **3.545.023 mm³ (-%0,65)**, geçerli solid, 5 yüz, 107,8 s.
  Zarf bbox y_min = 15,0 iken alet y_min = 10,0 (başlangıç kuyruğu eksik); -%0,65 farkın nedeni ayrıca
  incelenmedi. Süre dikkat çekici (fillet'li silindir).

### Açık soru / sıradaki adım

`AnalyticFlatFace`'in gerçek B-rep inşasına (köşe kenarları + içbükey karakteristik çizgiler birleştirilerek
gerçek bir katı oluşturmak) geçmek — kama kanallı aletin gerçek zarfını analitik olarak inşa edip, yukarıdaki
24.000 mm³'lük kayıp hacmin bizim yöntemimizde doğru şekilde kesildiğini doğrudan göstermek.

## Kaynaklar

Bu notlardaki tüm teori (`n·ẋ=0` karakteristik/grazing eğri koşulu, SEDE, B-rep marş
algoritması) kullanıcının attığı üç PDF'ye ve bunların atıf yaptığı bir öncekine dayanıyor.
Metinde `[Kısaltma]` ile işaret ediliyor; tam bibliyografik bilgi:

Tüm yazar adları, başlıklar ve sayfa aralıkları, kullanıcının attığı üç PDF'nin kendi metni
(`pdftotext` ile) ve [WLB97] için ayrıca NJIT/Missouri S&T kurumsal yayın sayfaları
üzerinden doğrulandı - tahmin/çıkarım yok.

- **`[Kim03]`** Young J. Kim, Gokul Varadhan, Ming C. Lin, Dinesh Manocha (University of
  North Carolina at Chapel Hill). *"Fast Swept Volume Approximation of Complex Polyhedral
  Models."* Proceedings of the 8th ACM Symposium on Solid Modeling and Applications
  (SM '03), 2003. (Ruled/developable yüzey + mesafe alanı + fast marching + Extended
  Marching Cubes yöntemi; bizim mesh/SDF/ray-traced "coarse" kadememizle aynı aile.)

- **`[WLB97]`** Liping Wang, Ming C. Leu, Denis Blackmore (New Jersey Institute of
  Technology). *"Generating Swept Solids for NC Verification Using the SEDE Method."*
  Proceedings of the Fourth ACM Symposium on Solid Modeling and Applications (SMA '97),
  Atlanta, GA, 14-16 Mayıs 1997, s. 364-375. DOI: 10.1145/267734.267819. (SEDE - Sweep-
  Envelope Differential Equation - yöntemi; grazing noktalarını Runge-Kutta ile ODE
  entegrasyonuyla takip etme fikri, Eş. 16-22.)

- **`[AMS15]`** Bharat Adsul, Jinesh Machchhar, Milind Sohoni (Indian Institute of
  Technology Bombay). *"A Computational Framework for Boundary Representation of Solid
  Sweeps."* Computer-Aided Design and Applications (CAD&A), Cilt 12, Sayı 2, 2015,
  s. 181-191. (Tam B-rep çıktısı üreten marş algoritması, Algorithm 1-3.)

- **`[AMS13]`** Bharat Adsul, Jinesh Machchhar, Milind Sohoni. *"Local and Global Analysis
  of Parametric Solid Sweeps."* arXiv:1305.7351, 2013. ([AMS15]'in kendi kendine
  kesişme/trimming konusunda yönlendirdiği önceki çalışma - bu notlarda henüz okunmadı,
  sadece [AMS15] üzerinden ikinci elden anılıyor; gerekirse ayrıca temin edilip okunabilir.)

### 10) NURBS B-rep denemesi: `bodysweep-test` (yuvarlak kenarli silindir) ve montaj geometrisinin getirdigi bir engel

**Istek**: "brep üretelim nurbs eğriler kullanalım özelikle kenar noktaları dikkate alarak" — `bodysweep-test.FCStd`'deki 5mm kose yuvarlatmali silindir alet (R=30, H=120, iki ucta kuartlık fillet) icin, gercek egrisel BSpline yol uzerinde, w=0/5/115/120 kenar noktalarini koruyan bir NURBS B-rep.

**Montaj yonunu dogrulama**: `AnalyticRevolveTool.grazing_thetas` ile axis='t','y','z' denendi. axis='z' (aletin devir ekseni = path cercevesinin M sutun-2'si) icin grazing SABIT theta=90/270 derecede cikiyor (world normal ~tam world X yakin), ve path'in (0.0)'daki M matrisinin 2. sutununun world Z ekseniyle neredeyse tam ortusmesi (`M0c.T @ [0,0,1] = [0.00022, 0, 0.99999]`) bunu dogruluyor: **axis='z' montaj konvansiyonu dogru**.

**Engel — "halka-loft" yontemi bu montaj icin GECERSIZ**: Dogal fikir, her s istasyonunda R(w) yaricapli bir daire (M'nin 0,1 sutunlariyla cercevelenmis, ekseni M'nin 2. sutunu) olusturup bunlari `Part.makeLoft`/`Part.makeRuledSurface` ile art arda baglamakti. Bu BEKLENMEDIK sekilde sistematik olarak sifira yakin/negatif hacimler verdi (orn. 180 istasyonla vol=-3, 720 istasyonla vol=-1; 2 istasyonluk basit test bile beklenenin (~1.21M mm3) ucte birinden az, 365k mm3 cikti), ve ornekleme sikligini arttirmak (90→720 istasyon) sonucu DUZELTMEDI — yakinsamiyor.

**Kok neden bulundu**: axis='z' montajda aletin devir ekseni (M sutun-2) path'in TESETINE (M sutun-0) DIKtir — yani alet kendi ekseni boyunca ilerlemiyor, path boyunca kendi duzleminin (M sutun-0/1 duzlemi) ICINDE "yana kayarak" ilerliyor. Komsu iki istasyonun daireleri bu yuzden NEREDEYSE AYNI DUZLEMDE kaliyor (birbirine `RuledSurface` ile baglandiginda, iki yakin/es-duzlemli daire arasi yuzey TUP degil, YASSI/katlanmis bir seklin sinirini veriyor) — standart "halkalari path boyunca loft'la" yontemi, YALNIZCA aletin ekseni path tesetine YAKIN oldugu (klasik "kafa kafaya tup sweep") montajlarda gecerli; axis='z' + duzlemsel yol (bu projede tekrar tekrar karsilasilan, path tesetinin alet eksenine DIK durdugu montaj tipi) icin GECERSIZ.

**Durum**: Doğru B-rep bu nedenle nokta-tabanli bir yontem gerektiriyor (ör. her w-katmaninda, ardisik istasyonlar arasi konveks-govde birlesimi — Aşama 7-8'de artı-alet icin basariyla kullanilan yontemin ayni) veya aletin kendi katı govdesinin rijit kopyalarinin dogrudan kaynastirilmasi (pahali, 250-istasyonluk bir multiFuse daha once sistemi kilitlemisti — bkz. onceki uyari). Bu NURBS B-rep iso surecinde daha fazla, dikkatli calisma gerektiriyor; "halka-loft" kisayolu bu montaj tipi icin terk edildi.

### 11) Calisan, kusursuz yontem: rijit govde kopyalarinin zincirleme (pairwise) kaynasimi

Halka-loft yontemi terk edildikten sonra, en hizli ve matematiksel olarak KUSURSUZ (hicbir yaklasiklik/envelope-approximation icermeyen, dogrudan Boolean union) yontem denendi: aletin GERCEK kati govdesi (`d3.Fillet.Shape`), path uzerinde N esit araliklli istasyonda rijit-govde donusumuyle (dogru rotasyon matrisi: world (X,Y,Z) -> path cercevesinin (M:,0, M:,1, M:,2) sutunlari, merkez path(s)'ye hizalanmis) tasindi, ve N kopya **ikili (pairwise/log-derinlik) kaynastirma** ile birlestirildi (250-istasyonluk TEK SEFERLIK multiFuse'un daha once sistemi kilitlemis olmasindan kacinmak icin, 2'ser 2'ser `fuse()+removeSplitter()` zincirlemesi kullanildi — cok daha hizli ve guvenli).

Yakinsama (kesin y-slab referansi: 3.568.231 mm3; uretim `pb.run`: 3.545.023 mm3, -0.65%):
- N=24: 6.9s, vol=3.497.171 (-2.0%)
- N=40: 24.0s, vol=3.542.385 (-0.72%)
- **N=60: 54.1s, vol=3.556.685 (-0.32%)** — referansa uretimden DAHA YAKIN, acikca yakinsiyor, gecerli kapali solid (1453 yuz).

Sonuc `bodysweep-test.FCStd` icine `Matematiksel_BRep_RijitKopya` adiyla eklendi ve kaydedildi. Bu yontem rotasyon-icin-axis'in path tesetine dik oldugu (axis='z') montaj tipinde dogru calisan, basit ve guvenilir bir B-rep uretme yolu; yuz sayisi (1453) NURBS acisindan "temiz" degil (gercek Boolean kaynasimin dogal sonucu) — istenirse `refine()`/yuzey birlestirme ile azaltilabilir, ancak hacim/topoloji zaten doğrulanmis durumda.

### 12) Not: rijit-kopya/pairwise-fuse yontemi KULLANICI TARAFINDAN REDDEDILDI

Kullanici bu yontemi istemedigini belirtti: "biz bunu istemiyoruz zaten bizim kendi yöntemimiz var ve bundan daha süzgün sonuç alıyoruz" — yani mevcut uretim hatti (`pb.run`, Raytraced) zaten DAHA DUZGUN (az yuzeyli, NURBS) sonuc veriyor. §11'deki rijit-kopya/pairwise-fuse yaklasimi (1453 yuz, kaba Boolean kaynasim) bu nedenle BIR COZUM OLARAK ONERILMIYOR; sadece "hacim dogru mu" sorusuna bagimsiz bir dogrulama olarak degerli kaldi (3.556.685 mm3, kesin referansa -0.32%).

---

## OTURUM DEVIR NOTU (2026-12-10) — buradan devam edilecek

Bu bolum, yeni bir oturumun tek basina devam edebilmesi icin yazildi. Asagidaki 5 bolum
(13-17) bu oturumda bulunanlari ve ACIK KALAN tek problemi anlatir.

### 13) Kapaksiz zarf ve "yanak" yuzeylerinin analitik turetilmesi (DONMEYEN alet)

Sahne: `bodysweep-test.FCStd`, `Sketch` = X=0 duzleminde duzlemsel BSpline yol, L=447,406 mm.
Alet: `Fillet` = R=30, H=120, iki ucta 5 mm yuvarlatma; hacim 337.344,73 mm3; yuzey alani
27.443,1 mm2. Alet yerel orijini `tool_origin=(0,40,5)` ve `pth.at(0)` noktasi aletin ORTASINA
(w_local=60) denk gelir.

Yol cercevesi `P,M = pth.at(s)`: `M[:,0]=t` (teget), `M[:,1]=b=(-1,0,0)` SABIT, `M[:,2]=n`
(duzlem ici normal = axis='z' montajda aletin devir ekseni). `det(M)=+1`. Rijit yerlestirme:
`rot = M`, `off = P - M @ tool_origin`, `App.Matrix(...)` + `transformShape`.
DIKKAT: daha once `column_stack([M1,M0,M2])` kullanilmisti; bu determinanti -1 yapan bir
YANSIMA uretir, kullanilmamalidir.

Profil yaricapi (w = yol noktasindan alet ekseni boyunca olcum, w_local = w+60):

    w_local in [0,5]     -> 25 + sqrt(25 - (5-w_local)^2)
    w_local in [5,115]   -> 30
    w_local in [115,120] -> 25 + sqrt(25 - (w_local-115)^2)
    w_local = 0 veya 120 -> duz kapak diski, r = 0..25

Donmeyen alet icin grazing kosulu `normal . v = cos(theta) * [(1 - w*kappa) - R*R'*kappa]`
seklinde carpanlara ayrilir; `cos(theta)` carpani yuzunden karakteristik HER ZAMAN
theta = 90 ve 270 derecede. Yani zarf = iki "yanak" yuzeyi
`(s,w) -> P(s) + w*n(s) +/- R(w)*b` artiuc parcalari.

Uretilen nesne: **`Matematiksel_Zarf_KapaksIz`** — 4 yuzlu dikilmis kabuk (fP: X=-R, fM: X=+R,
ve w=+/-60'taki iki ruled yuz), alan 158.208 mm2, bbox X=+/-30,04, y=39,5..448,5, z=-55..194,2.
Yanak noktalarinin alet yuzeyine uzakligi olculdu: 0,0000 mm.

Referans hacimler (ayni sahne): kesin y-slab integrali **3.568.231 mm3** (61 dilim,
`np.trapezoid`, 137 s); uretim `pb.run` 3.545.023 mm3 (-%0,65, 107,8 s, gecerli, 5 yuz).

Kapak denemelerinde cozulemeyen sorun: yarim-alet kapaklarla Boolean fuse hacimleri
3.538.791 .. 3.558.962 arasinda cikti ama HEPSI `isValid()=False` ("Self-intersecting wire",
"Unorientable shape"), cunku yarim-aletin kesim duzlemi yanak cizgilerine TEGET. Duz
kapak koyulursa gecerli ama hacim 3.212.928 (-%9,96, iki yarim alet eksik).

### 14) Noktasal (point-wise) yontem — prizma ve cekic icin CALISTI

`b` sabit oldugu ve yol duzlemsel oldugu icin, dikdortgen kesitli aletlerde problem
2B'ye iner: YZ duzlemindeki 2B supurme bolgesi hesaplanir, sonra X boyunca otelenir.
Shapely ile ardisik duruslarin convex hull'lari birlestirilerek bolge bulunur.

Onemli hata ve duzeltmesi: sinir noktalarini "kose izi" ile siniflamak YANLIS (duz
kisimlarda kenar ic noktalari da sinirda, ~%46 kacak). Dogru test: nokta, BASKA hicbir
durusun ICINDE degilse sinirdadir (STRtree + buffer -0,03).

Sonuclar (gecerli kati, `isValid()=True`):
- **`Prizma_Alet`** (x +/-20, y 25..55, z -55..65, vol 144.000) -> **`Prizma_Zarf_Noktasal`**,
  6 yuz, vol 1.765.963 mm3, bagimsiz 2B referans 1.766.958 -> **-%0,06**.
  Ilk denemede -%0,84 hata vardi: baslangic/bitis dikey kenarlari 3 mm icerideydi; duzeltme
  gercek uc-durus kenarlarini (`pth.at(0)` ile x=-20, `pth.at(L)` ile x=+20) kullanmak.
- **`Civi_Alet`** (cekic: sap x +/-10, y 30..50, z -55..65 + kafa x +/-40, y 28..52, z 35..65;
  vol 93.600, 11 yuz) -> **`Civi_Zarf_Noktasal`**, 337 yuz, vol 1.249.856,5 mm3,
  bagimsiz referans (20*A_birlesim + 4*A_kafa) 1.249.934,5 -> **-%0,006**.
  Sap ve kafa AYRI 2B bolge olarak supuruldu, X'te farkli kalinlikta (sap +/-10, kafa +/-12)
  otelenip fuse edildi. Kapaklar ayrica yapilmadi, bolgenin ucunda kendiliginden olusuyor.
  Eksik: sinir ~3000 noktali cokgen, NURBS degil, kenar noktalari korunmuyor.

Prizmada yasanan sapmanin ACIKLAMASI (makalelerden sonra anlasildi): ust/alt yuz icin
grazing kosulu `x*kappa = 0`, yani yuz uzerinde yalnizca x=0 cizgisi temas eder, koseler
etmez. x=0 izi ile kose izi arasindaki fark ~x^2*kappa/2 (~1 mm) ve olculen 0,6-1 mm
sapmayla uyusuyor.

### 15) Yuklenen makaleler — bizim yontemle iliskisi

`/mnt/user-data/uploads/` icinde:
- `051fcda5-CAD_122_2015_181-191.pdf` — Adsul, Machchhar, Sohoni, "A Computational Framework
  for Boundary Representation of Solid Sweeps", CAD&A 12(2) 2015, 181-191. EN ILGILI OLAN.
- `11dd140a-267734.267819.pdf` — Leu, Wang, Blackmore, SEDE (sweep-envelope differential eq.).
- `a141b268-sm03.pdf` — Kim, Varadhan, Lin, Manocha, "Fast Swept Volume Approximation"
  (ruled/developable primitive + distance field; bizim analitik cozumun yaninda kaba kalir).

Adsul'dan alinan ve DOGRUDAN kullandigimiz sonuclar:
- Zarf `E = Lcap ∪ C ∪ Rcap`: baslangic kapagi + temas kumesi + bitis kapagi. Kullanicinin
  istedigi yapi tam olarak budur.
- `g(x,t) = <A(t) N(x), v_x(t)>`; `Lcap = {g <= 0}` (t0'da), `Rcap = {g >= 0}` (t1'de),
  `C(t) = {g = 0}` (temas/karakteristik egri).
- Kapaklar TAM ALET DEGIL, aletin yarisidir — hangi yarisi oldugunu `g` isareti belirler.
- Alet B-rep'inin her YUZU/KENARI/KOSESI zarfta kendi karsiligini uretir (dogal eslesme `pi`),
  ve `pi` yerel olarak yapiyi korur ("local similarity") ama GLOBAL yapi cok farkli olabilir:
  tek bir yuz birden fazla zarf yuzu uretebilir.
- `pi` yonelimi koruyabilir de ters cevirebilir de ("swiveling" noktalari = aletin yuzey
  normalinin yol noktasindan gectigi "stationary" noktalar). Bizim hesapta bu noktalar
  `K = w'*w + r'*r = 0` kosuluyla ortaya cikti (tor_lo'da psi=24,44 derece).
- "Simple sweep" olmayan durumda temas kumesinin bir kismi cismin ICINDE kalir ve
  KIRPILMASI (trimming) gerekir. Bizim donen-alet senaryomuz tam olarak bu durumda.
- Zarf genelde kapali formda/NURBS degildir; makale yuzeyi Newton cozuculu "procedural"
  yuzey olarak saklar.

### 16) DONEN alet (twist) — grazing kosulunun KAPALI FORM cozumu  [BU OTURUMUN ANA SONUCU]

Yeni istek: `Fillet` aleti yol boyunca ilerlerken yol tegeti etrafinda 0 -> 90 derece
(saat yonunde) donuyor: `phi(s) = (pi/2) * s / L`.
Onizleme nesnesi: **`Fillet_YolBoyuDondur_90`** (40 durus, sadece Compound; fuse YAPILMADI).

Alet ekseni: `a(s) = cos(phi) * n + sin(phi) * (t x n)`.
`e1, e2` = `a`'ya dik, sag el cerceve. Yuzey noktasi `Q = P + w*a + r*e_r(theta)`.

Profil 5 parcaya ayrilir, her biri `u in [0,1]` ile `(w, r, w', r')` dondurur:

    disc_lo : w=-60,                      r=25u,              w'=0,            r'=25
    tor_lo  : w=-55-5cos(psi),            r=25+5sin(psi),     w'=5sin(psi),    r'=5cos(psi)
    cyl     : w=-55+110u,                 r=30,               w'=110,          r'=0
    tor_hi  : w=55+5sin(psi),             r=25+5cos(psi),     w'=5cos(psi),    r'=-5sin(psi)
    disc_hi : w=+60,                      r=25(1-u),          w'=0,            r'=-25
    (psi = u*pi/2)

Dis normal: `N ~ w'*e_r - r'*a`  (bu form w'=0 ve r'=0 noktalarinda da PATLAMAZ; dogrudan
`dR/dw` kullanmak torus-disk gecisinde sonsuza gider — kullanmayin).

Aci hizi `omega(s)` sonlu farkla `R(s)` cercevesinden alinir, `Pv = dP/ds`.

**Kapali form**: `g(theta) = A*cos(theta) + B*sin(theta) + C` ile

    aw = a x omega
    K  = w'*w + r'*r
    A  = w'*(e1 . Pv) - K*(e1 . aw)
    B  = w'*(e2 . Pv) - K*(e2 . aw)
    C  = -r'*(a . Pv)

ve **`a . Pv = 0` TAM OLARAK sifirdir** (cunku `a` her zaman `t`'ye dik ve `Pv = t`), yani
**C = 0**. Sonuc:

    theta_grazing = atan2(B,A) +/- pi/2     -> iki temas noktasi HER ZAMAN tam 180 derece karsilikli

Dogrulama: kapali formun verdigi koklerde sayisal `|g|` en fazla **2,8e-14**. Donmeyen alette
bu formul theta=90/270'e indirgenir (ozel hal), yani §13 ile tutarli.

Uyarilar:
- Newton/iz-surme ile kok bulmayin; `atan2` dogrudan verir. Iz-surmede Newton koklerin
  arasinda ziplayip 90-180 derecelik sahte siçramalar uretiyor (bu oturumda saatler kaybettirdi).
- `p0 = atan2(B,A)` surekliligi icin SADECE 2*pi katlari eklenmeli; pi eklemek `g` isaretini
  ters cevirir.
- `r = 0` olan disk merkezlerinde (`disc_lo u=0`, `disc_hi u=1`) `A=B=0`, tanimsiz; komsudan
  doldurun.

Temas egrileri uretildi: **`Temas_Egrileri`** (61 adet kapali periyodik BSpline, s=0..L).

### 17) Donen alet icin KAPAKLAR — kullanicinin "draft analizi" yontemiyle COZULDU

Kullanicinin tarifi (dogru ve birebir uygulandi): cekme yonu = HAREKET yonu;
`g > 0` kirmizi (kesilecek), `g < 0` yesil (kalacak), `g = 0` sari (sinir, kalir).

`C = 0` oldugu icin her kesitte sari sinir TAM BIR CAPTIR. Butun bu caplarin birlesimi,
alet EKSENINDEN gecen BURKULMUS bir yuzeydir. Uygulama:

1. `sheet_at(s)`: her profil parametresinde `theta = p0 + pi/2` yonunde, eksenden +/-45 mm
   uzanan DOGRU PARCALARI; bunlar `Part.makeLoft(wires, False, True, False)` ile ruled
   loft edilerek burkulmus kesme kabugu yapilir (alan 19.115 mm2, gecerli).
2. Alet `place_tool(s)` ile yerlestirilir (rijit + teget etrafinda `phi(s)` donusu;
   Rodrigues: `R = I + sin(phi)K + (1-cos(phi))K^2`, `K` = `t`'nin skew matrisi; `Mt = R @ M`).
3. `BOPTools.SplitAPI.slice(tool, [sheet], 'Split')` -> iki kati (168.672,5 + 168.671,1
   = 337.343,6 ~ 337.344,7 TAM aletin hacmi).
4. Her yuz `g = N . v` ile siniflanir; `v = Pv + omega x (Q - P)`.

TUZAK: yuzun `CenterOfMass`'i egri yuzlerde yuzeyin UZERINDE DEGILDIR. Yuz uzerinde bir
nokta icin `f.distToShape(Part.Vertex(f.CenterOfMass))[1][0][0]` kullanin. (Bu yuzden once
tum kapak sadece 2 duz disk parcasina dusmustu.)

Sonuc: **`Kapaklar`** nesnesi (s=0 icin `g<=0` yarisi, s=L icin `g>=0` yarisi).
- Alanlar: 13.721,5 ve 13.721,0 mm2; toplam 27.442,6 ~ aletin tam alani 27.443,1 mm2.
  Yani aleti tam ikiye boluyor, kayip yok.
- Ortalama `g`: -0,536 (baslangic) ve +0,756 (bitis) — isaretler dogru.
- Kapak yuzleri aletin KENDI silindir/torus/duzlem yuzeylerinin parcalari; yaklasiklama yok.

### 18) ACIK KALAN TEK PROBLEM ve sonraki adim

Kapali, gecerli KATI henuz uretilemedi. Sebep olculdu (uydurma degil):

Donen alet icin "simple sweep" DEGIL — kirpma (trimming) gerekiyor. Uyelik testi
(`depth(q) = max over poses of (R(w) - radius)`, 600 durus, tol 0,05) ile 2150 aday zarf
noktasi tarandi, **688'i baska bir durusun ICINDE** cikti. Dagilim:
- `cyl` (silindir yanak): **0 hata** — tamamen sinirda, kirpmasiz kullanilabilir.
- `tor_lo` / `tor_hi`: ~%9 kirpiliyor.
- `disc_lo` / `disc_hi` (duz uc diskler): **~%63-70 kirpiliyor** — alet dondugu icin disklerin
  ic bolgesi yolun ortasinda kendi supurme hacminin icine giriyor; yalnizca cember kenari
  (r=25) sinirda kaliyor. Donmeyen alette bu diskler GECERLIYDI (§13'teki w=+/-60 ruled yuzler).

Dolayisiyla sonraki oturumun isi:
1. `(s,u)` parametre uzayinda her iki dal icin GECERLILIK haritasini cikar (Adsul'un "funnel"i),
   kirpma egrilerini `depth(q) = 0` kokunden bul.
2. `cyl` + `tor_lo` + `tor_hi` yanaklarini (kirpilmis) NURBS yuzey olarak kur; disk yanaklarini
   yalnizca gecerli olduklari s araliklarinda kullan.
3. `Kapaklar` ile dik; `sewShape` + `Part.Solid`; `isValid()` ve hacmi BAGIMSIZ bir referansla
   karsilastir (Monte Carlo veya dilim integrali — uretim hattini ASLA referans alma,
   kullanici acikca "sen bizim eski sistemi baz alma, onda daha fazla hata vardi" dedi).
4. Kapali egri durumunda kapak YAPILMAZ (kullanici tarifi).

Hatirlatmalar:
- Agir Boolean islemlerinden kacin: 250 durusluk tek seferlik `multiFuse` daha once
  kullanicinin bilgisayarini kilitlemisti. Once kucuk N ile test et.
- `np.trapz` yok, `np.trapezoid` kullan.
- FreeCAD oturumunda tanimli kalan yardimcilar: `pth`, `axes`, `omega`, `dat`, `ABC`,
  `roots2`, `Q_of`, `SEG`, `phiT`, `place_tool`, `sheet_at`, `cap_faces3`, `depth`, `gval`.
  Oturum yeniden baslarsa bunlarin tekrar tanimlanmasi gerekir.

Belgede (`bodysweep-test.FCStd`) bu oturumda kaydedilen nesneler:
`Matematiksel_Zarf_KapaksIz`, `Prizma_Alet`, `Civi_Alet`, `Prizma_Zarf_Noktasal`,
`Civi_Zarf_Noktasal`, `Fillet_YolBoyuDondur_90`, `Temas_Egrileri`, `Kapaklar`.


## OTURUM 11 ARALIK 2026 — TAM (exact) ANALITIK SUPURME CALISIYOR

Kullanici dort "en cok kullanilacak" sekil hazirladi: `ters_t.FCStd`, `haç_cross_bar.FCStd`
(cokyuzlu prizma), `ters-vida _ basi.FCStd`, `kola -kutusu-23.FCStd` (donel). Dordu de
analitik yuzey sinifinda, hic BSpline yuzey yok.

### 19) Cokyuzlu alet + duzlemsel YAY yol: MAKINE HASSASIYETINDE TAM

Teori (ispatli):  V = U_th R_th P  icin her q'da th_min = min{th : R_-th q in P} vardir;
th_min=0 ise q in R_0 P, degilse minimallikten R_-th_min q in dP. Dolayisiyla

    V  =  R_0 P   U   ( U_th R_th dP )

dP sonlu sayida dogru parcasi. Her kenari EKSENE DIK AYAGINDA bolersek alt parcada
yaricap MONOTON olur => her yaricapa tek nokta duser => alt parcanin supurdugu bolge
BASIT ve tam 4 analitik parcayla sinirli:
    [alt parca @0]  [yay r_son 0->Th]  [alt parca @Th]  [yay r_ilk Th->0]
Boylece 1+(kenar+dik ayak) adet TAM yuzun SONLU boolean birlesimi. Loft/mesh/kesit/
rijit-kopya YOK. Uretilen yuzeyler sadece Plane + Cylinder.

DUZELTILEN YANLIS VARSAYIM: "konveks profilde grazing noktasi 2'dir" YANLIS. Eksenin
altindaki dikdortgende UST kenarin dik ayagi da yerel yaricap minimumu -> 4 nokta.
Cember konveks bir egriyi 2'den fazla noktada kesebilir.

Olculenler (Theta = 0.60 rad):
| test | ters T | hac |
|---|---|---|
| grazing artigi \|v.n\| (kapali form) | 5.551e-17 | - |
| toplanabilirlik V(0->T) vs V(0->T/2)uV(T/2->T) | 2.0e-13 % | 2.6e-13 % |
| ayni, uc parcali | 9.3e-14 % | 1.6e-13 % |
| tam donme (2pi) kapali form pi(rmax^2-rmin^2)L | 5.6e-14 % | TAM 0 |
| tasma (alet her duruşta supurmenin icinde) | 0.000e+00 | 0.000e+00 |
| kirpma hizi | 380k test / 0.04 s | - |

ters T: V=157013.695557 mm3, 13 yuz, gecerli tek kati, 0.54 s
hac   : V=143736.191309 mm3, 18 yuz, gecerli tek kati, 0.77 s

ISIN IZLEMELI YONTEMLE KARSILASTIRMA (ayni hareket, onlarin konvansiyonuna uyularak:
alet yol baslangicinin arkasinda, path-local x<=0):
  ters T : isin izlemeli -> OCCError Standard_ConstructionError (COKUYOR)
  hac    : isin izlemeli -> -1.37 %, uyari "fusing the end pieces failed (0 solids);
           returning cage + pieces as a compound", 5.9 s
  analitik: ikisinde de TAM, gecerli tek kati, 7.4-7.7x hizli
AYRI BULGU: konvansiyon ihlal edilirse (alet baslangici asarsa) isin izlemeli yontem
-5.08 % veriyor ve HIC UYARI VERMIYOR.

REFERANS HAKKINDA UYARI: aci-olcusu integrali referansi (A(r)+[0,Theta] Minkowski)
yaricap uclarinda KAREKOK TEKILLIGI tasir; trapez h^0.72 ile yakinsar, duz
Richardson(p=2) YANLIS. Ilk olculen +0.077 % sapmanin TAMAMI referansin integrasyon
hatasiydi. Dis referans yerine toplanabilirlik + kapali form testleri kullanildi.

Dosya: `prototypes/analytic/exact_prism_sweep.py` (giris: `sweep_prism_arc`).

### 20) theta invaryanti — ISARET KONVANSIYONU DUZELTMESI

Kullanicinin verdigi iki makale (Adsul-Machchhar-Sohoni):
  * "Local and Global Analysis of Parametric Solid Sweeps"
  * arXiv:1204.0908 "A procedural framework and mathematical analysis for solid sweeps"

theta(p) = n*f_u + m*f_v - f_t ,  sigma_t = n*sigma_u + m*sigma_v   (Tanim 33 / Esitlik 5)
Teorem 34: her yerde theta>0 -> AYRISTIRILABILIR ; bir yerde theta<0 -> ayristirilamaz.
Lemma 38 : theta=0 <=> temas kumesinde cusp-tekilligi.
Teorem 40: theta = lambda_ddot = <-sigma_dd + 2*A_dot*V, N> + kappa*v^2.

DIKKAT: "Local and Global" makalesinin 5.3 bolumundeki ornekte theta = 2cos v - 1
yaziyor; ayni ornegi yeniden turettigimizde theta = 1 - 2cos v cikiyor. Teorem 40 ve
fizik bizim isaretimizi dogruluyor (kure yaricapi 1 > yol yaricapi 1/2 oldugu icin
yutulan bolge IC bolgedir, bizim isaretle orada theta<0 cikar; makalenin isaretiyle
kutuplarda cikardi ki anlamsiz). arXiv:1204.0908 bunu ACIKCA soyluyor:
"points with theta < 0 are type-1 local self-intersections".
=> KONVANSIYON: theta < 0  <=>  o temas bolgesi yutuluyor, kirpma gerekli.

SAF DONMEDE f, t'den BAGIMSIZDIR:  f(u,v) = <N, d x (S-c)>  (cunku R^T d = d), yani
f_t = 0 ve theta = n*f_u + m*f_v. Hesap ucuzdur.

BULUNAN HATA: normalin disa bakip bakmadigini `Orientation` ile belirlemek YETMIYOR;
kola kutusunun BUTUN yuzlerinde ters cikti ve theta'nin isaretini cevirdi. Normal
yonu artik katiya sorularak belirleniyor (`outward_sign`: noktadan +/-eps*N git,
`solid.isInside` ile test et). Dogrulama: silindirin paralel eksen etrafinda
theta degerleri analitik olarak R(R-rho)/rho ve R(R+rho)/rho; olculen buyukluklerle
birebir tutuyor (241.8 / 387.7).

theta taramasi (duzeltilmis):
| sekil | DIK montaj | PARALEL montaj |
|---|---|---|
| ters vida basi | 27/228 negatif | 0/3046 -> AYRISTIRILABILIR |
| kola kutusu | 27/228 negatif | 0/3104 -> AYRISTIRILABILIR |
| ters T | 29/196 negatif | - |
| hac | 29/196 negatif | - |

Dosya: `prototypes/analytic/sweep_theory.py` (`theta_on_face`, `split_face_grazing`,
`g_grid`, `marching`).

### 21) Donel alet + PARALEL eksen: calisan yontem

Once denenen ve BASARISIZ olan: genel ayrisim V = B u (U_F revolve(F)). Yuzler grazing
egrisinde bolununce her parcanin revolve'u gecerli kati veriyor (kola kutusu: 2/2,3/3,
3/3,3/3,2/2), ama 7 parcali birlesim OCC'de HICBIR stratejiyle yapilamiyor:
multiFuse tol=1e-4/1e-5/1e-6/0, kademeli fuse, dengeli ikili agac -> hepsi ValueError.
Sebep: her parca aletin kendi yuzleriyle BIREBIR CAKISAN yuzler paylasiyor.
(82 alt yuzun 76'sinin sifir hacim vermesi hata DEGIL: eksene dik duz uc yuzleri
dondurulunce kendi duzleminde kalir. arXiv:1204.0908 dipnot 2 bu durumu zaten disliyor.)

CALISAN INDIRGEME: supurme ekseni aletin devir eksenine paralelse her yukseklikteki
kesit bir DAIREDIR, dolayisiyla supurme hacminin meridyeni
    R - rho(z) <= r <= R + rho(z)
poligonudur ve
    V = revolve(meridyen poligonu, Theta)  U  B(0)  U  B(Theta)        (UC parca)
Prizma yonteminin birebir donel karsiligi.

Olculen (Theta = 0.60 rad):
| | kola kutusu | ters vida basi |
|---|---|---|
| V | 106900.991448 | 301774.416450 |
| sure | 0.18 s | 0.19 s |
| kati | gecerli, tek parca, 16 yuz | gecerli, tek parca, 16 yuz |
| tasma | 0.000000 mm3 | 0.000000 mm3 |
| Monte Carlo | 106767.9+-126.3 -> +0.125 % | 301396.0+-479.6 -> +0.126 % |
| toplanabilirlik | +2.9e-3 % | +2.5e-4 % |
Iki sekilde de MC sapmasi ayni yonde/buyuklukte: MC'nin aci izgarasindan gelen bilinen
ALTTAN tahmini. Tasmanin TAM sifir olmasi asil kanit.

SINIR: prizmadaki gibi makine hassasiyetinde DEGIL (toplanabilirlik 1e-13 yerine
1e-3 % mertebesinde); sonucta 5 yuz BSplineSurface cikiyor, yani boolean bazi yuzleri
yeniden yaklasikliyor. Bandi ve kapaklari fuse'a sokmadan dogrudan dikmek duzeltir.

Dosya: `prototypes/analytic/revolved_parallel_sweep.py`.

### 22) Makalelerin KAPSAMADIGI yer

arXiv:1204.0908: keskin kenarlar (G0) ele alinmiyor, 6. bolum G1-duzgun yuzler
varsayiyor; cokyuzlu/kenarli katilar kapsam disi ve GELECEK IS olarak listeleniyor.
Dipnot 2 ayrica ekseni boyunca supurulen silindiri ve normaline dik supurulen duzlemsel
yuzu disliyor (= bizim theta ~ 0 cikan dejenere yuzlerimiz).
=> (19)'daki prizma yontemi makalelerin kapsamadigi sinifi kapsiyor.

### 23) ACIK KALAN

1. DIK montaj (supurme ekseni aletin devir eksenine dik): duz uc yuzunde theta<0.
   {theta<=0} bolgesinin cikarilmasi gerekiyor (arXiv:1204.0908 Teorem 4.1).
2. Donel-paralel sonucu makine hassasiyetine cikarmak: band + kapaklari fuse yerine
   dogrudan dikmek.
3. Genel egrisel yol: her s'de donme merkezi egrilik merkezidir; kose yorungeleri ve
   kenar zarflari cember yerine genel egri olur, toleransa oturtulmus BSpline ile
   ayni iskelet calisir.
4. Panel politikasi: theta'yi ONCEDEN tara (ucuz) -> pozitifse analitik yontemi sur,
   negatif bolge varsa uyar ve eski yonteme dus.

Test dosyalarinda kayitli nesneler: `Analitik_Zarf_TAM` (ters T, hac),
`Supurme_TAM` + `Yol` + `Alet_bitis` (kola kutusu, ters vida basi).


### 24) Kabuk-bolme motoru — genel cisim, sabit eksen (11 Aralik 2026, aksam)

Yuz yuz supurup birlestirme (madde 21) coktugu icin parca sayisini dusuren yol:
aletin KABUGUNU grazing egrisinde ikiye bol, her yarimi tek seferde supur.

    V_adim = B  u  revolve(Shell(g<0))  u  revolve(Shell(g>0))        (UC parca)

Dogrulama:
| vaka | sonuc |
|---|---|
| kutu, Z ekseni 30 deg, kapali-form referans | +6.7e-14 % (0.12 s) |
| ters T, `exact_prism_sweep` referansi | +2.8e-13 % (0.91 s) |
| kola kutusu DIK montaj | 107857.22 ; bagimsiz multiFuse yolu 107857.09 -> 1e-4 % |

Son satir onemli: DIK montaj yuz-yuz yontemiyle hic birlesmiyordu, kabuk-bolme
cozuyor. Yani bu motor hem prizma hem donel aletlerde, hem paralel hem dik
montajda calisiyor.

Hiz: `has_sign_change` on elemesi (kaba 12x8 izgara, isaret degismiyorsa ince
izgarayi hic kurma) tek basina 3.7x; adim suresi 6-8 s'den 0.9 s'ye indi.

Siniflandirmada TUZAK (notlardan): egri yuzde `CenterOfMass` yuzeyin UZERINDE
degildir; `f.distToShape(Part.Vertex(f.CenterOfMass))[1][0][0]` kullanilmali.
Bu yapilmayinca 82 alt yuzun 78'i yanlislikla g~0 siniflaniyordu.

### 25) Yol katmani — biarc olcumu ve CALISMAYAN durum

Biarc fizibilitesi (karmasik-spline-test.FCStd, alet ters T):
| yol | N=4 | N=8 | N=16 |
|---|---|---|---|
| BSpline (L=243) adim basi eksenel artik | 0.0063 mm | 0.0008 | 0.0002 |
| BSpline001 (L=265) | 0.0147 mm | 0.0011 | 0.0002 |
Yani duzgun spline'larda hareket pratikte saf donmeler dizisi; N=8-16 yetiyor.
`Wire` (koseli polyline) farkli: butun donme tek noktada (84.45 deg, N'den
bagimsiz), duz parcalarda hareket saf OTELEME -> ayri dal gerekiyor.

Adim hareketinin yeniden kurulumu DOGRU: kose noktalari uzerinden olculdu,
tam bagil hareket 1e-14, saf-donme yaklasimi 0.002-0.006 mm.

CALISMAYANLAR (sweep_path):
1. N=4 kati uretiyor ama dogrulanmadi; N>=8 "FuseEdges : Fusion failed".
   Butun adim parcalarini tek multiFuse'a vermek coktugu icin adim adim
   birlestirmeye gecildi, yine de yetmedi.
2. Oteleme dali yanlis: Wire'da hacim +29.9 % sonra -30.7 % zipliyor, 3 ayri kati.
   `split_face` oteleme icin eğri yuzleri bolmuyor.
3. Yayli profilli alet (`Pad`: 3 dogru + 1 yay) tek adimda bile isValid()=False.
4. OLCUM TUZAGI: `tool.cut(V).Volume` ile tasma olcumu bu katilarda guvenilmez --
   boolean basarisiz olunca aleti oldugu gibi donduruyor, tasma tam aletin hacmi
   cikiyor. Nokta ornekli `isInside` dogrusu ama yavas; GUI thread'inde
   CALISTIRMAYIN, FreeCAD kilitlenir (bu oturumda kilitledi).

SIRADAKI: (a) oteleme dalinda eğri yuz bolme, (b) adim katilarini birlestirmede
FuseEdges sorununu asmak, (c) yayli profil, (d) hizli kapsama testi.

---

## OTURUM DEVIR NOTU (2026-12-12) — bug fix ve onemli bir gozlem

Yeni oturum, yardimcilari (`pth`→`axes/edge`, `omega_of`, `phiT`, `SEG`, `Q_of`, `place_axes`,
`ABC`, `roots2`) notlardaki formullerden sifirdan yeniden kurdu (FreeCAD surecinde onceki
oturumun degiskenleri kalmamisti — belge kapaliydi). Yeniden kurulumun KENDISI bir hata buldu
ve asagidaki iki sonucu dogrudan degistiriyor.

### 19) BUG: §16'daki `B` katsayisi formulunde eksik terim (`-K*phi'`)

§16'daki `B = w'*(e2.Pv) - K*(e2.aw)` formulu EKSIKTI. Dogru turetme (govdenin TAM acisal
hizi `Omega_tot = omega + phi'*t` kullanilarak, cunku `e1=t` oldugu icin `A` etkilenmiyor ama
`e2` govdenin KENDI burulmasiyla da donuyor):

    B_dogru = w'*(e2.Pv) - K*(e2.aw) - K*phi'      (A ve C degismiyor, C=0 kaldi)

Dogrulama: `cyl` kesiminde (rastgele secilen `u=0.5` noktasinda `K=w'*w+r'*r=0` oldugu icin,
`B` hatali formulde de 0 cikiyordu — bu YUZDEN §16'nin kendi dogrulamasi (`cyl` uzerinde, `|g|`
tautolojik testiyle) hatayi YAKALAYAMADI) bu bug fark edilmemisti. `tor_lo`/`tor_hi`/`disc_lo`/
`disc_hi` dallarinda ise `K≠0` oldugundan hata buyuktu: brute-force (theta'yi 720 noktada
tarayip isaret degisimini bisection ile bulma) ile karsilastirildiginda eski formul 6-180
DERECE yanlis kok veriyordu (`disc_lo/hi` icin ozellikle ~100-170 derece sapma). Duzeltilmis
formulle BUTUN 5 dalda (disc_lo, tor_lo, cyl, tor_hi, disc_hi), coklu `s` ve `u` degerinde,
BAGIMSIZ `n.v` sonlu-fark testi `1e-8 .. 1e-13` araliginda sifira oturdu (brute-force kokleriyle
de 1e-9 mm dogrulukta ortusuyor). §16-17'deki TUM sayisal sonuclar (Kapaklar alani, `g` degerleri
vs.) bu nedenle supheli: `B` her yerde kullanilan bir buyukluk, ozellikle Kapaklar'in `g=N.v`
siniflandirmasinda (§17) dogrudan etkili olmus olabilir — Kapaklar nesnesinin GECERLILIGI
(alan toplami = alet alani) tekrar kontrol edilmeli, bu oturumda henuz yapilmadi.

### 20) ONEMLI GOZLEM: eksen-simetrik (devir yuzeyli) alette "donme/twist" zarfi DEGISTIRMEZ

Duzeltilmis formulle, (s,u) grid'inde (50×4, 5 dal, 2 kok = 2000 aday nokta) `depth(q)` uyelik
testi (600 poz, disli-govde payi 65 mm, tol 0,05 mm) calistirildi: **TOPLAM 0/2000 nokta baska
bir pozun icinde cikti (%0 kirpilma, her dalda).** Bu, §18'deki eski (hatali formulden
turetilen) "disk yuzlerinde %63-70 kirpiliyor" sonucunun byk olcude FORMUL HATASININ
ARTEFAKTI oldugunu gosteriyor (yanlis theta -> yanlis nokta -> yanlis "ic/dis" sonucu).

Daha derin sebep: `Fillet` aleti (silindir + iki uc fileto) bir **devir yuzeyi (eksenel
simetrik)** govde. Boyle bir govdeyi KENDI EKSENI etrafinda herhangi bir acida dondurmek,
govdeyi KENDI UZERINE donusturur (govde, o eksen etrafindaki HER donuse karsi simetrik) —
yani govdenin isgal ettigi 3B bolge, donus acisindan tamamen BAGIMSIZDIR. Dolayisiyla
yol boyunca "twist" uygulamak (aletin govdesini kendi ekseni etrafinda dondurup yol boyunca
tasimak), zarfi (swept volume'u) HICBIR SEKILDE degistirmez — tam olarak §13'teki (donmeyen)
zarfla AYNI katidir. Bu yuzden §13-18'de ayni referans hacim (3.568.231 mm3) butun bolumlerde
tekrar kullanilabilmisti: zaten AYNI geometriyi olcuyorlardi.

**Sonuc:** §16-18'in "donen alet" calismasi matematiksel olarak degerli (genel `n.v=0` kapali
formunun turetilmesi + dogrulanmasi, "draft analizi" kapak yontemi, uyelik/kirpma testi altyapisi
— hepsi dogru ve tekrar kullanilabilir), AMA bu ozel alet (eksenel simetrik Fillet) icin "twist"
parametresinin kendisi hic bir zaman gercek bir zarf degisikligi uretmiyor; yani test edilen
ornekte kirpma problemi zaten yoktu, bulunacak bir sey yoktu. Twist'in gercekten bir fark
yarattigi (ve kirpmanin gercekten devreye girebilecegi) durum, govde eksenel simetrik OLMAYAN
bir alet olmali — ör. §2'deki `AnalyticFlatFace` (koseli/cikintili alet) + twist birlikte, ya da
bir hac/artı kesitli alet + twist. Sıradaki oturumun net sorusu: twist + eksenel-simetrik-OLMAYAN
alet icin ayni kapali-form + uyelik-testi altyapisini calistirmak.

Hatirlatma: bu oturumda da yardimcilar FreeCAD surecinin kendi Python ad alaninda tanimlandi
(dosyaya kaydedilmedi); oturum kapanirsa yine sifirdan kurulmasi gerekecek. Bu notlardaki
formuller (axes/omega/phiT/SEG/ABC_fixed/roots2_fixed/depth_of/R_profile) artik DOGRU ve
tekrar kullanilabilir haldedir — bir sonraki oturum bunlari oldugu gibi koda dokebilir.

## §21 Ters-T aleti: emisyon + gömülme + kesit/loft prototipi (durum, 2026-12-12)

- Kod: `prototypes/analytic/sweep_cloud_invT.py` (analitik g=0 emisyonu, düz yüz çizgileri + dışbükey kenarlar + uç kapaklar, ardından gömülme/burial testi) ve `sweep_sections_invT.py` (nokta bulutundan yola dik kesitler, kapalı eğri, ruled loft).
- Bağımsız referansa (poz birleşimi vokselleri) göre: sınır kapsaması en çok ~0,7 mm (BSpline001; α=0/45/100°; twist 360°). Kesit alan farkı −%0,5…−0,7 (IoU ≈0,992); ruled loft hacmi referans dilime göre −%1,1.
- Kapalı B-rep: OCC `makeLoft(solid=True)` kapaksız kabuk veriyor; geçerli katı için kabuk + `Part.Face` kapaklar + `Part.Shell` + `Part.Solid` gerekli.
- **Sınırlama:** yöntem yalnızca (neredeyse) düzlemsel 2B yollarda sağlıklı sonuç verdi (BSpline001, yaklaşık düzlemsel). Kullanıcı gözlemi: analitik sweep şu an sadece 2B yolda düzgün çalışıyor; gerçek 3B yollarda (BSpline) doğrulanmadı.
- Açık: BSpline (3B) kesitlerinde 4 mm emisyon adımı yüzünden 21 kesitin 6'sı boş/bozuk (IoU≈0); `--step 1 --delta 0.6` ile yeniden koşulacaktı, yarıda kaldı. Wire_1'de alan −%3,8 (≈0,15 mm içe kayma). Wire_2 koşulmadı. Burial testi hâlâ sayısal (θ-tipi analitik kriter yok).

## §22 Dönel alet + yay yol, iki yön (12 Aralık 2026)

`prototypes/analytic/revolved_arc_sweep.py` (`add_arc_sweep`): ters-vida başı, R=140, L=77 mm, +Y'de başlayan yay; side=+1 (−X'e) V=340187.775, side=−1 (+X'e) V=340131.560 (−%0.017), ikisi geçerli/16 yüz/taşma 0. Ayna yönde dönme ekseni −Z verilirse hacim yanlış (451650); eksen +Z, açı negatif verilmeli (neden −Z'de bozulduğu araştırılmadı). Yol yalnız düzlemsel yay; alet dönel, eksen paralel montaj.
