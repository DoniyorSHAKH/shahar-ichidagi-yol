# Shahar ichidagi yo'l

Blender (Cycles) bilan to'liq kod orqali yasalgan 25 soniyalik video: shahar ko'chasi haydovchi ko'zi bilan
ko'rsatiladi. Hamma narsani Python skriptlari quradi: yo'llar, chiziqlar, binolar, svetoforlar, harakatdagi
mashinalar, piyodalar va kabina. Sahnani qo'lda chizish shart emas.

![Kadr](docs/preview.jpg)

**Video:** [shahar-ichidagi-yol.mp4](../../releases/latest) (Releases, 1920×1080, 30 fps, 25 s, 39 MB).

## Sahnada nima bor

- Yon ko'chadan o'ngga burilib, 2+2 qatorli prospektga chiqamiz. Piyodalar o'tish joyidan o'tib ketishadi.
- Oldimizda sariq taksi ketyapti, chap qatorda qora SUV bor. Keyingi chorrahada ~30 km/soatgacha
  sekinlashamiz, so'ng 45 km/soatda davom etamiz.
- Kabina: ChatGPT'da yaratilgan kabina rasmi yashil fon bilan "keying" qilinadi. Rul va qo'llar burilishga
  qarab aylanadi, spidometr tezlikni ko'rsatadi.
- Ko'zgular haqiqiy: salondagi va chap yon ko'zguda orqadagi yo'l real vaqtda aks etadi. Salondagi
  ko'zgu aksi `rear_mirror_mask.png` maskasi bilan faqat ko'zgu ramkasi ichida ko'rinadi.

Render sozlamalari: Cycles, 128 sample (adaptive 0.015), OptiX denoise, motion blur, 1920×1080, 30 fps.

## Talablar

- [Blender 5.3](https://www.blender.org/download/)
- NVIDIA videokarta (OptiX). Protsessorda ham ishlaydi, lekin juda sekin.
- Python 3 va [Pillow](https://pypi.org/project/pillow/), NumPy (`tools/` skriptlari uchun)
- [ffmpeg](https://ffmpeg.org/) (kadrlarni videoga yig'ish uchun)

## Assetlarni tayyorlash

Kod va kabina rasmlari repoda bor. Uchinchi tomon assetlari esa repoga kirmaydi. Ularni bir marta asl
manbalaridan yuklab olasiz (mualliflari: [CREDITS.md](CREDITS.md)).

1. **Poly Haven** (CC0: asfalt, daraxtlar, osmon):
   ```
   python tools/fetch_polyhaven.py tex:clean_asphalt model:island_tree_01 model:island_tree_02 hdri:kloofendal_48d_partly_cloudy_puresky
   ```
2. **Mashinalar** (Sketchfab, CC Attribution). Sketchfab hisobingiz sozlamalaridagi API tokenni
   `~/.pk_sketchfab_token` fayliga yoki `SKETCHFAB_TOKEN` o'zgaruvchisiga yozing, keyin:
   ```
   python tools/fetch_sketchfab.py taxi_sonata suv_kona sedan_camry sedan_corolla sedan_generic truck_box truck_fuso
   ```
3. **Odamlar** (`assets/humans/people.blend`). Blender'ga MPFB 2 (MakeHuman for Blender)
   kengaytmasini va "MakeHuman system assets" to'plamini o'rnating. CMU mocap BVH fayllarini
   (cgspeed konversiyasi) `assets/humans/mocap/` ga qo'ying, so'ng:
   ```
   blender -b -P tools/make_people.py
   ```

4. **Shahar teksturalari** repoga kirmaydi. `assets/gpt/` ga shu nomlar bilan o'zingizning rasmlaringizni
   qo'ying: `facade_apartment.png`, `facade_brick.png`, `facade_glass.png`, `facade_shops_day.png`
   (bino va do'kon fasadlari), `bus_lane_red.png`, `ad_bus_shelter.png`, shuningdek
   `derived/sidewalk_plain.png` va `derived/tactile_strip.png` (trotuar). Ularsiz `city.py` sahnani yig'a olmaydi.

`assets/gpt/derived/` dagi kabina qatlamlari tayyor holda repoda bor. Kabina rasmlarini o'zgartirsangiz, ularni
`tools/make_wheel_layers.py`, `tools/fix_forearm_edges.py` va `tools/make_mirror_mask.py` bilan qayta yasaysiz.

## Yig'ish va render

```
# 1. sahnani yig'ish: out/q1000/q1000.blend (750 kadr)
blender -b --factory-startup -P scenes/q1000.py

# 2. tezkor ko'rib chiqish (protsessorda, kichik o'lcham, out/q1000/preview/)
blender -b out/q1000/q1000.blend -P tools/preview.py -- --frames 1,200,400 --pct 40 --samples 16

# 3. to'liq render: out/q1000/frames/0001.png ... (to'xtatib qayta ishga tushirsa, davom etadi)
blender -b out/q1000/q1000.blend -P tools/render_scene.py -- --device GPU --samples 128

# 4. video
ffmpeg -framerate 30 -i out/q1000/frames/%04d.png -c:v libx264 -crf 16 -preset slow -pix_fmt yuv420p out/q1000/q1000.mp4
```

Kadrlarni bir nechta jarayonga bo'lsa bo'ladi, masalan `--frames 1-375` va `--frames 376-750`.
Bitta GPU'da 2 ta jarayon parallel ishlasa, kartadan yaxshiroq foydalaniladi.

**Render vaqti** (RTX 5090 da o'lchangan): bitta jarayon ~19 kadr/daqiqa, ikkita jarayon birga
~25 kadr/daqiqa. Butun video (750 kadr) taxminan 30–40 daqiqa oladi. Protsessorda bu bir necha kungacha
cho'zilishi mumkin.

## Claude Code bilan

Papkani [Claude Code](https://claude.com/claude-code) da oching va vazifani oddiy so'z bilan yozing,
masalan: "assetlarni yuklab, q1000 sahnasini yig'ib render qil". Claude Code yuqoridagi buyruqlarni o'zi
bajaradi. Render baribir sizning kompyuteringizda yoki siz ulagan GPU serverda bo'ladi. Claude'ning o'zi
render qilmaydi.

## Tuzilma

```
kit/pk.py         umumiy qismlar: sahna sozlamalari, mashinalar, harakat yo'llari, piyodalar, kabina, ko'zgular
kit/city.py       shahar: ko'chalar, chorrahalar, binolar, svetoforlar, bekatlar
kit/highway.py    yo'l qoplamasi va to'siqlar (city.py undan foydalanadi)
scenes/q1000.py   shu videoning sahnasi
tools/            render, ko'rib chiqish, asset yuklash va kabina qatlamlarini yasash skriptlari
assets/gpt/       kabina rasmlari va ulardan olingan qatlamlar (shahar teksturalari kirmaydi)
assets/vehicles/models.json   mashina modellari ro'yxati (manba, muallif, litsenziya)
```

## Litsenziya

Kod va kabina rasmlari uchun ochiq litsenziya hali tanlanmagan: barcha huquqlar muallifda. Uchinchi tomon
assetlari o'z litsenziyalarida qoladi ([CREDITS.md](CREDITS.md)).
