# Time work

Kompyuter oldida uzoq o'tirib qolmaslik uchun Windows dasturi. Web-kamera (Logi C270) sizni ko'radi:
30 daqiqa o'tirsangiz, ikkala monitor liquid glass blur bilan qoplanadi va 5 daqiqa turib yurib
kelishga undaydi. Vaqt bo'limlarga ajratilib, HamroH planer botga yuboriladi.

## Qanday ishlaydi

| | |
|---|---|
| **O'tirish** | Yuz ko'rinadi va ko'z ochiq: qayoqqa qarashingizdan qat'i nazar sanaladi. Blur shu bo'yicha keladi. |
| **Diqqat** | Faqat ekranga qaragan vaqt. Hisobotga yoziladi ("30 daqiqadan 24 tasi diqqat bilan"). |
| **Turib ketish** | 2 daqiqagacha blok saqlanadi, oshsa 30:00 qaytadan. |
| **Uyqu** | Oxirgi 1 daqiqaning 80% ida ko'z yumuq va klaviatura tinch bo'lsa: sanalmaydi. |
| **Dam** | Faqat stul bo'sh bo'lganda sanaydi. O'tirib qolsangiz soat to'xtaydi. Dam tugagach 2-monitorda soat oshib sanaydi, istalgan joyni bosing. |
| **Uzun dam** | Ketma-ket 4 blokdan keyin 15 daqiqa. |
| **Esc** | Damda Esc ni 3 soniya bosib turing: dam o'tkazib yuboriladi. |
| **Kino / o'yin** | To'liq ekran brauzer/pleer yoki Steam o'yini: blur yo'q, har 30 daqiqada kichik bildirishnoma. |
| **Qo'ng'iroq** | Zoom, Meet, Teams oynasi ochiq bo'lsa taymer to'xtaydi va kamera bo'shatiladi. |
| **Qulf** | Win+L da hech narsa sanalmaydi, kamera bo'shatiladi. |

Kamera kadrlari hech qayerga saqlanmaydi va yuborilmaydi: faqat xotirada tahlil qilinadi.

## Tray (soat yonidagi belgi)

Raqam: blurgacha qolgan daqiqa. Rang: 🟢 ekranda ishlayapsiz · 🟡 stulda, lekin chetga qarayapsiz ·
⚪ yo'q yoki uxlayapsiz · 🟣 kino/o'yin · 🔵 dam · 🔴 qo'ng'iroq yoki kamera o'chirilgan.

O'ng tugma menyusi: kamerani o'chirish, hozir dam olish, **Sozlamalar…**, **Windows bilan yonsin**, chiqish.

## Sozlamalar

Trayda **Sozlamalar…**: vaqtlar, bo'limlar, avtomatik "Ish" hisoblanadigan dasturlar, "doim shunday yoz"
bilan eslab qolinganlar, Steam'dan tashqari o'yinlar. Hammasi `config.json` da.

## Planer bot (ixtiyoriy)

Har bir blok `/hook/timework` ga yuboriladi (internet bo'lmasa navbatda kutadi). Manzil va maxfiy kalit
`.env` da (`TIMEWORK_URL`, `TIMEWORK_KEY`), uni hech kimga bermang. Botda: kun yakuni 23:25 da
"Kompyuter" qismi, Bugun sahifasida kartochka, "Kompyuter: Dars" kabi avto maqsadlar.

## Ishga tushirish

```
.venv\Scripts\pythonw -m app.main
```

Windows bilan o'zi yonishi uchun: trayda **Windows bilan yonsin** (Startup papkasiga yorliq qo'yiladi,
`Win+R` → `shell:startup` da ko'rinadi).

## Dasturchi uchun

- `app/timer.py` holatlar mashinasi, `presence.py` kamera, `camguard.py` qulf/qo'ng'iroq/o'yin/kino,
  `activity.py` dastur → bo'lim, `overlay.py` blur, `tray.py`, `storage.py` (`data/timework.db`),
  `sync.py` planer botga, `settings.py`, `autostart.py`.
- Testlar: `.venv\Scripts\python -m pytest -q`
- Jonli sinov (Jarvis ovozi bilan) faqat muallif kompyuterida ishlaydi.
- Kamera kalibrlash: `tools\kamera_sinov.py` (`--koz` ko'z sinovi).
