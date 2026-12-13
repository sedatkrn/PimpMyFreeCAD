# Analitik Solid Sweep — matematik ve dogrulama

`pda_solidsweep_math.py` (cekirdek, FreeCAD'siz) ve `pda_solidsweep.py` (FreeCAD baglantisi)
icin turetilis, gecerlilik kosullari ve olculmus sonuclar.

Bu yaklasim, mevcut **Ray-traced** ve **Exact** yontemlerinin yerine gecmek uzere degil,
**bilinen govdeler** (silindir, ekstrude prizma: kutu, ters-T, hac, I, L) icin tam analitik
ve cok daha hizli bir ucuncu yol olarak dusunulmustur.

## 1. Temel denklem

Govde `B`, sinirinda `p`, dis normali `n(p)`. Hareket

    x(p,u) = r(u) + Q(u) p

`Q(u) ∈ SO(3)` cerceve (RMF + burulma). Aci hizi `Ω = Q' Qᵀ`, vektoru `ω(u)`.
Govde cercevesine indirgendiginde geriye **iki vektor** kalir:

    t(u) = Q(u)ᵀ r'(u)        yol hizi
    w(u) = Q(u)ᵀ ω(u)         aci hizi

Degme (grazing) kosulu `n_dunya · v = 0`, govde cercevesinde:

> **g(p, u) = n(p) · [ t(u) + w(u) × p ] = 0**

Her `u` icin bu, `∂B` uzerinde bir **karakteristik egri** `Γ(u)` keser (siluet). Zarf:

    E = { r(u) + Q(u) p : u ∈ [0,L], p ∈ Γ(u) }

Kapaklar saf isaret testiyle gelir (ray atmaya gerek yok):

| | kosul |
|---|---|
| baslangic kapagi | `{ p ∈ ∂B : n·(t + w×p) < 0 }` at `u = 0` |
| bitis kapagi | `{ p ∈ ∂B : n·(t + w×p) > 0 }` at `u = L` |
| kapali yol | kapak yok |

## 2. Kesin (global) bicim ve kirpma

`f` govdenin kendi cercevesindeki isaretli uzaklik fonksiyonu ise

    Φ(x) = min_u  f( Q(u)ᵀ (x − r(u)) )

Supurulen kati `{Φ ≤ 0}`, zarf `{Φ = 0}`. Bu ifadenin `u`'ya gore duraganlik kosulu
**tam olarak `g = 0`** verir (zincir kurali: `d/du = −g`). Yani `g = 0` yerel, `Φ` global
yuzudur ayni denklemin — ve `min` iceride kalan parcalari kendiliginden kirpar.

**Onemli:** `g = 0` sinirin bir **ust kumesini** verir. Olculen dort sahnede de hicbir
karakteristik nokta katinin disina dusmedi, ama bir kismi icerde kaldi ve atilmasi gerekti.

## 3. Ozel haller

| mod | `Q` | `g` |
|---|---|---|
| Follow-path, yay uzunlugu | ilk sutun `T` | `n · [e₁ + w×p]`, burulmasiz `w = (0, −k₂, k₁)` (Bishop) |
| Z-up (sabit eksen) | `I` | `n · r'(u)` — saf siluet |

Z-up + silindir halinde `g = 0` dogrudan klasik iki kolu verir:
`(x,y) = (x(u), y(u)) ± R·n_yatay`, `n_yatay = (−y', x')/√(x'²+y'²)`.
(Dikkat: normalizasyon **yatay izdusumun** hiziyla yapilir; `s` yay uzunluguysa bu
`√(1 − z'²)`'dir, 1 degil.)

## 4. Cokyuzlu govdede

`g` her duz yuzde **affine**: `g_f(p) = n_f·t + p·(n_f × w)`. Dolayisiyla

* **yuz** → sifir kumesi bir **dogru parcasi** (kesin, iterasyonsuz; icbukey yuzde cift-tek kurali)
* **kenar** → `(n₁·ṽ)(n₂·ṽ) ≤ 0` — **esitsizlik**, esitlik degil
* **kose** → komsu yuzlerin `n_i·ṽ` degerleri `0`'i sariyorsa siluette

Parcalar uclarindan birbirine tam oturur (bir yuz parcasinin ucu, o kenardaki kok noktasidir),
bu yuzden uc-uca baglama ile **kapali halkalar** elde edilir — bunlar dogrudan quad cage satirlaridir.

## 5. Gecerlilik kosullari

1. **Katlanma:** `g = 0` **ve** `∂g/∂u = 0` ayni anda → swallowtail. Pratik yeterli kosul:
   `κ_max · ρ < 1` (ρ = govdenin cevrel yaricapi).
2. **Global:** `reach(r) > ρ`. Yerel egrilik kosulu yetmez; yol kendine yaklasirsa da katlanir.
3. `r ∈ C²`, `Q ∈ C¹`, `∂B` parca parca `C¹`.
4. Frenet degil **RMF** (Bishop): `κ = 0` bukulme noktalarinda Frenet'in `N`'i tanimsizdir.

## 6. Olculmus dogrulama

Her sahnede karakteristik noktalar bagimsiz olarak `Φ` ile test edildi
(`tests/smoke_solidsweep_math.py`, sadece numpy):

| sahne | `max Φ` | sinirda | kirpilan | disarida |
|---|---|---|---|---|
| kutu 0.6×1.4×0.9, S egrisi + 90° burulma | `+1.0e-15` | %73.7 | %26.3 | **0** |
| silindir dik (sabit eksen), konik sarmal | `+2.8e-16` | %97.1 | %2.9 | **0** |
| silindir, S egrisi + 90° burulma | `+7.8e-16` | %82.3 | %17.7 | **0** |
| ters-T prizma, 3B yol, RMF | `+1.0e-15` | %56.8 | %43.2 | **0** |

Ayrica dogrulanan noktalar:

* **Konik sarmalda** `ρ_yatay < R` olan bolgede ic kolun **%92**'si kirpildi,
  `ρ_yatay ≥ R` olan bolgede sadece **%2.6** — yani klasik `a > R` kosulu, genel haliyle
  `ρ_yatay(u) > R`, dogrudan olculdu.
* **Burulma, dejenere kapagi bozar.** Ekseni tegete dik bir silindirde `n_kapak · t ≡ 0`
  oldugundan burulmasiz halde `g` tum kapakta ozdes sifirdir (dejenere). Burulma ile
  `g = 0` kapakta tek bir **dogru** olur ve ust yuzey bir **acilabilir (developable)**
  zarfa doner.
* **Kosesi olan govdede sinirin cogu kenarlardan gelir.** Ters-T'de orneklerin %39'u,
  dikdortgen kutuda %92'si kenar katkisidir. Kutunun **8 kosesi hicbir zaman kirpilmadi**
  (%0) — kose, siluete girdigi anda gercekten en dis noktadir, dolayisiyla cage'in en
  guvenilir omurgasidir.

## 7. Olculmus hiz

2 cekirdekli bir makinede, C referans uygulamasiyla; ayni sahne (kutu, S + 90°, 800 poz):

| yol | sure |
|---|---|
| analitik B-rep (6 yuz + 12 kenar + 8 kose) | 0.9 ms siluet + 63 ms kirpma = **64 ms** |
| mesh, 43.200 yuz | 188 ms siluet + 63 ms kirpma = **251 ms** |
| mesh, 235.200 yuz | 1.54 s + 64 ms = **1.6 s** |
| referans: brute-force SDF grid + marching cubes | 4.54 s + 0.14 s = **4.7 s** |

Olcekleme: siluet `O(F × NU)` (poz basina ~180 M yuz-degerlendirme/s/cekirdek, pozlar
bagimsiz → thread sayisiyla dogrusal). Kirpma `O(N_siluet × W)`; `W` = `2ρ` yaricapi
icindeki poz sayisi, ucuz kure reddi testlerin ~%85'ini eler.

## 7b. Uc pozlardaki hesap hatasi (13 Ara 2026, cozuldu)

Ilk ve son pozda `t` ve `w` tek yanli turevden geliyordu, yani alet orada sanki yavas
hareket ediyormus gibi cikiyordu. Sabit egrilikli bir yayda olculdu (gercek `|w| = kappa`):

| uca eklenen sanal poz | son pozda `|w|`/gercek | bir onceki |
|---|---|---|
| yok | **0.50** | 0.75 |
| 1 | 0.75 | 1.00 |
| **2** | **1.00** | **1.00** |
| ayna (`2R0 - R1`) | **0.25** | 0.75 |

Cozum: `Motion(end_pad=2)` - iki uca ikinci derece disdegerleme ile birer sanal poz
cifti eklenir, `t`/`w` oradan hesaplanip sanal pozlar atilir. **Aynalama yanlistir:**
`2R0 - R1` uctaki uc noktayi dogrusal yapar, egriligi sifirlar ve hatayi buyutur.
Ayrica burulma gercek yol uzunluguna yayilmali; sanal pozlar dahil edilirse yolun
basinda tau 0 yerine 4.19, sonunda 90 yerine 85.81 derece cikiyor.

Ayrica: yolun ilk ve son pozu hic kullanilmiyordu (`range(1, n-1)`), supurme yolun
ucuna varmiyordu - olculen eksik: baslangicta 11.9 mm, bitiste 1.7 mm.

## 7c. Uc kapaktaki asil hata: `g ~ 0` dejenere yuzler (ACIK)

Kapak, aletin yuzeyi siluet egrisiyle bolunup `n.(t + w x p)` isaretine gore seciliyor.
Ama normali hiza NEREDEYSE DIK olan yuzlerde `g ~ 0`: bu yuzler ne onde ne arkadadir,
**degme** halindedirler ve YANAL zarfa aittirler. Isaret testi orada anlamsiz, yuzu
rastgele bir tarafa atiyor.

Olculen (torna aleti, Sketch003, 50 poz; son poz 51). Bitis kapagina giren yuzler ve
bu yuzlerin aletin HANGI pozlarinda icinde kaldigi:

| kapak yuzu | alan | icinde kaldigi pozlar |
|---|---|---|
| 9 | **2828.3** (= pi*30^2, tabanin alt diski) | 46, 47, 48, 49, 50 |
| 0 | 2546.3 | 47, 48, 49 |
| 1 | 1020.1 | 48, 49, 50 |

Yani tabanin alt diski kapaga karisiyor, oysa supurulen katinin icinde kaliyor. Sonuc:
kapak eksik cikiyor ve iceride kalan yuzeyler duruyor (govde borusunun taban icinden
gectigi "tunel").

Yapilmasi gereken: kapaga yalnizca `g` BELIRGIN pozitif (bitis) / negatif (baslangic)
olan yuzler girmeli, kalan her sey icindelik testinden gecmeli.

## 7d. Icindelik testi (kesin, gridsiz)

`revolve_inside` / `interior_mask`: dunya noktasi govde cercevesine goturulup `(r, z)`'ye
indirgenir ve profil poligonuna gore cift-tek testi yapilir. SDF yok.

Dogrulama: 10 bilinen nokta **10/10**; Monte Carlo hacmi 99.933, FreeCAD'in verdigi
gercek alet hacmi 99.753 -> **%0.2** fark.

Uygulandiginda 2976 yuzun **525'i** icerde cikti ve atildi, tunel gitti. Ama yuzler
BUTUN olarak atiliyor, kesisme egrisinden kesilmiyor: sinir tirtikli kaliyor ve
serbest kenar 223 -> 317 oluyor.

## 8. Simdiki durum ve siradaki adimlar

Calisan:

* RMF + burulma cercevesi, `t`/`w` hesabi
* silindir ve ekstrude prizma (kutu, ters-T, hac, I, L ...) tanima
* kesin siluet halkalari, kirpma, dikis hizalamali quad cage
* hafif mesh onizleme (`pda_solidsweep.preview_selection`) - FreeCAD'de denendi:
  kutu 17.496 ucgen / 2.3 s, silindir 19.096 ucgen / 1.6 s (160 poz, 48 sutun)

Eksik / siradaki:

1. **Koseye sabitlenmis sutun ornekleme (en oncelikli).** Sutunlar su an halka boyunca
   YAY UZUNLUGUNA gore esit araliklarla ornekleniyor; dikis `order_loop` ile sabit bir
   yari duzleme, faz ise `resample_phase` ile bir onceki satira en yakin olacak sekilde
   SUREKLI secilyor. Silindirde bu yetiyor (olculen: 129 satir, sutun atlamasi ort 0.75 /
   max 1.22, buyuk atlama **0**). Kosesi olan govdede yetmiyor: kutuda 199 satirin
   icinde ~42 sutun (quad'larin %0.4'u) buyuk atlama yapiyor, max 9.6 — onizlemede ince
   catlak olarak gorunuyor.
   **Teshis:** faz secimi suclu DEGIL. Olcum: faz kriterini toplam uzaklik / maksimum
   uzaklik / karisik yaptim, sonuc degismedi (42 / 43 / 43). Sebep, siluetin hangi
   kenarlardan gectiginin bazi pozlarda topolojik olarak degismesi; yay uzunluguna gore
   esit ornekleme o anda koseleri farkli sutunlara dusuruyor.
   **Cozum:** `loop_corners` ile halkanin kose noktalarini bul, ncol sutunu kose
   araliklarina yay uzunluguna gore dagit ve bu dagitimi iz boyunca SABIT tut; boylece
   kose k her satirda ayni sutunda kalir. Bir denemesi yapildi ama kose sayisi pozdan
   poza degisince dagitim tutmadigi icin geri alindi - dogru yol, kose sayisi degisince
   eski dagitimi tasiyacak bir eslestirme yazmak.

2. **Icbukey govdede halka topolojisi.** Ters-T'de poz basina ortalama 1.84 halka cikiyor
   ve sayi yol boyunca degisiyor. Su an izler (`build_tracks`) ayri ayri oruluyor; halkalarin
   birlesip ayrildigi yerlerde dogru baglanti kurulmasi gerekiyor. Tek tuk dejenere poz
   (yuzun hizla tam paralel oldugu an) artik izi kirmiyor, atlaniyor (`miss < 2`).
3. **Kati uretimi (kismen calisiyor: `pda_solidsweep.solid`).** Yamalar halkalara
   zincirleniyor, her halka ruled loft ile kabuga ceviriliyor, uclar dolgu yuzeyle
   kapatiliyor ve kati elde ediliyor. Olculen (torna aleti, Sketch003, 50 poz, 10 sutun):
   7 yama -> 2 halka; halka0 1296 yuz, halka1 1764 yuz; **ikisi de gecerli ve kapali kati**
   (hacim 984.670 ve 150.590), toplam ~1 s.
   Kalan iki sorun:
   a) **Halkalarin fuse'u.** `multiFuse` 25 s suruyor ve `isValid()=False` veriyor;
      ustelik sonuc hacmi (1.217.785) iki katinin toplamindan (1.135.260) BUYUK cikiyor,
      ki birlesim icin imkansiz - yani sonuc bozuk. Once her halkanin kendi icinde
      kesisip kesismedigine bakmak gerek (yol kavisliyken loft kendini kesebiliyor).
   b) **Uc kapaklar - COZULDU.** Dolgu yuzey (makeFilledFace) yanlisti: siluet halkasi
      duzlemsel olmadigi icin dolgu balon gibi sisiyor, uclarda tuhaf cikintilar
      olusuyordu. Artik kapak, aletin KENDI yuzeyinin
      `n.(t + w x p) < 0` olan parcasi (baslangic) ve `> 0` olan parcasi (bitis):
      alet, poz 0 / poz L siluet egrileriyle `BOPTools.SplitAPI.slice` ile bolunuyor ve
      parcalar isaret testiyle seciliyor. Olculen: alet 15 parcaya bolundu, baslangicta
      3 yuz (alan 3487), bitiste 12 yuz (alan 11374) secildi; uclardaki balonlar gitti.

   c) **Kabuk henuz kapanmiyor** (3039 yuz, 95 serbest kenar). Iki sebep:
      - FreeCAD yan kabuklari ve kapaklari DIKMIYOR (yukaridaki sewShape notu);
      - halka sayisi birden fazlaysa yan yuzeyler BIRBIRINI KESIYOR. Dogrusu bu
        kesisme egrisini bulup her iki sayfayi orada kirpmak ve tek kabuga indirmek -
        iki ayri katiyi fuse etmek degil (fuse 25 s suruyor ve bozuk sonuc veriyor).
   Not: FreeCAD'in dikis API'si (sewShape / Part.Shell / makeShell / ShapeFix) ayri
   BSpline yuzlerini BIRLESTIRMEDI - 7 yuz 28 kenar olarak kaldi, tolerans 0.1'e
   cikarilsa bile. Yamalarin sinir sutunlari birbirine TAM oturdugu halde (olculen fark
   0.000e+00, yuzler arasi mesafe 0) sewShape ise yaramadi; bu yuzden loft yolu secildi,
   cunku OCC loft'un urettigi yuzler zaten topolojik olarak kenar paylasiyor.
4. **Uyarlamali poz sayisi:** egrilik ve `τ'` yuksekken sik, duz kisimda seyrek.
5. **Katlanma tespiti:** `κ·ρ ≥ 1` bolgelerini isaretleyip kullaniciya uyarmak
   (Fusion da cozmuyor, sadece bildiriyor).
6. Panel entegrasyonu: `Method` listesine "Analytic (deneysel)" eklemek.

## Hizli deneme

```python
# FreeCAD Python konsolu: once ALETI (kati), sonra YOLU sec
import pda_solidsweep as ss
ss.cage_selection(twist=90)        # once tel kafes - hizli kontrol
ss.preview_selection(twist=90)     # hafif mesh onizleme
```

FreeCAD'siz cekirdek testi:

```bash
python3 tests/smoke_solidsweep_math.py
```
