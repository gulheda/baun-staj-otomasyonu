# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
- **Komisyon üyesi (hoca):** dönem başında ve sonunda masaüstünde, art arda çok sayıda başvuru inceler; EK-1'in imza/kaşesini gözle kontrol eder, onaylar, büroya Excel gönderir, defteri sayfa sayfa inceler, stajı tamamlar ve aktarır. Uzun oturumlar; koyu temayı tercih ediyor.
- **Öğrenci:** EK-1 formunu doldurur, PDF'i indirir, imzalı nüshayı/kabul belgesini/defteri yükler, durumunu çoğunlukla telefondan takip eder.
- **Yönetici:** ayarlar ve kullanıcılar (Django admin).

## Product Purpose
Bilgisayar Mühendisliği staj sürecini kâğıttan çıkarır: form tabanlı EK-1 ile hatayı kaynağında önler, kural kontrolünü anında yapar, hocanın yükünü gözle bakılması gereken şeylere (imza, kaşe, onay tarihi) indirir. Başarı: hoca bir başvuruyu birkaç dakikada sonuçlandırır, öğrenci nerede olduğunu her an bilir.

## Positioning
25 maddelik resmi EK-1 kural setini form anında uygulayan, imza/kaşeyi bilinçli olarak insana bırakan (K-22) ve kişisel veriyi dışarı göndermeyen bölüm içi araç.

## Operating Context
- Başvuru durumları: Taslak → Ön kontrolde → Düzeltme bekliyor ⇄ İncelemede → Onaylandı → Büroya gönderildi → Kabul belgesi yüklendi → Stajda → Defter yüklendi ⇄ Defter düzeltme → Defter onaylandı (sicil bekleniyor) → Tamamlandı → Aktarıldı.
- Belgeler: EK-1 (sistem üretir), imzalı EK-1 taraması, kabul belgesi, defter PDF'i; büro Excel'i ve aktarım Excel'i. Sicil fişi kâğıtta kalır (K-25).
- Hocanın ekranları: başvuru listesi, başvuru ayrıntısı + kontrol listesi, büro gönderimi, defter inceleme (sayfa küçük resimleri), aktarım.
- Öğrencinin ekranları: başvurularım, EK-1 formu, ayrıntı/yükleme, soru sor (bekletiliyor, K-27).

## Capabilities and Constraints
- Django şablonları (sunucu tarafı HTML), JavaScript çok az. Yeni ön yüz çatısı yok; CSS ve gerekirse küçük JS.
- Dil Türkçe. T.C./telefon gibi kişisel veriler ekranda gerektiği kadar gösterilir.
- Dış CDN/yazı tipi servisi kullanılmaz (KVKK/çevrim dışı çalışma): yazı tipleri ve varlıklar yerelde barındırılır.
- Tanıtım modu şeridi (DEMO_GIRIS) görünür kalmalı.

## Brand Commitments
Kurum kimliği (BAÜN logosu, kurum renkleri) **kullanılmaz** — kullanıcı kararı. Bağımsız, özgün bir araç gibi görünmeli. Klasik/şablon (Bootstrap-admin, hazır dashboard) görünümü istenmiyor; parlak, "zart zurt" görüntü de istenmiyor.

## Evidence on Hand
Sentetik örnek veri (`manage.py ornek_veri`), gerçek öğrenci verisi tasarım işinde kullanılmaz.

## Product Principles
1. Hoca gözünü yalnız insan kararı gereken yere harcar; makinenin kesin bildiği şey sessizce geçer.
2. Durum her ekranda tek bakışta okunur.
3. Uzun oturumda göz yormaz: düşük kontrast parlamaları yok, sakin yüzeyler.
4. Kişisel veri en az görünürlükte.

## Accessibility & Inclusion
WCAG AA kontrast (koyu ve açık temada), klavye ile kullanım, odak görünürlüğü, hareket azaltma tercihine uyum.
