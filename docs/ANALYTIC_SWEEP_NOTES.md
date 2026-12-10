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
