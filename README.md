# 🎞 Reversa — Film Lab | Reversa 底片轉正工具

**Develop your film scans into finished photographs.**

Reversa turns raw scans of color and black-and-white film negatives into finished positive images — no Lightroom required. Sample the orange film base directly off the negative, pick from classic film-stock looks, fine-tune exposure and color, auto-straighten crooked or keystoned scans, and process a single frame or an entire roll in one pass.

Reversa 將彩色與黑白底片的掃描原檔轉換為完成的正片影像，無需 Lightroom。可直接在負片上採樣橙色片基、套用經典底片風格、微調曝光與色彩、自動拉直歪斜或變形的掃描，並可單張或整捲一次批次處理。

---

## English

### Features

- **🎞 Standalone negative → positive engine** — invert, orange-mask removal, and film looks, all built in; no Lightroom or plugin needed
- **🎯 Manual film-base sampling** — rectangle-select the brightest orange film base straight off the negative; it's removed *before* inversion so the conversion is keyed to your film
- **📐 Auto-straighten** — per-image rotation **and** perspective (keystone) correction for scans that went in misaligned
- **🎨 Film-stock presets** — Kodak Portra 400, Kodak Gold 200, Fuji Velvia 50, Fuji Pro 400H, Ilford HP5 B&W, Kodak Tri-X 400 B&W, Cinestill 800T, Agfa Vista 200 — plus custom presets you can duplicate, edit, export and import as JSON
- **🎚 Fine output tuning** — exposure, contrast, gamma, saturation, white-balance temperature, and per-channel red/green/blue gains, each with a slider **and** an exact numeric entry box (fine ±10% range)
- **🔄 Rotate & mirror** — 90°, −90°, 180°, and horizontal flip
- **📦 Batch processing** — whole rolls at once, with drag-and-drop, pause/cancel, a progress bar, a completion summary, and a `conversion_log.txt`
- **💾 Pro formats** — export to JPEG (quality slider), 16-bit TIFF, or PNG; RAW input (CR2, CR3, NEF, ARW, DNG, RAF, ORF, RW2)
- **🌗 Before/after split preview** with a draggable divider
- **🌐 Bilingual** — English and Traditional Chinese, switchable at runtime
- **🔌 Optional Lightroom bridge** — opt-in routing through Lightroom Classic + Negative Lab Pro; off by default

### Setup

Requires **Python 3.10+**.

```bash
cd reversa
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Run

```bash
python main.py
```

### Usage

1. **Load a preview** — click *Load Preview Image* (or double-click a file in the batch queue) to see the negative and converted positive side by side.
2. **Straighten (optional)** — toggle *⊿ Auto-Straighten* to deskew and perspective-correct the scan; use *↺ / ↻ / 180° / ⇄ Mirror* for deliberate rotation and flipping.
3. **Set the film base (optional)** — click *Select Film Base 🎯* and drag a rectangle over the brightest orange area of the negative; *Clear Base* returns to preset-based correction.
4. **Pick a preset** — click any film stock in the left panel; the preview updates instantly. *Duplicate* a built-in to edit it, then *Export* / *Import* to share.
5. **Tune the output** — adjust exposure, contrast, gamma, saturation, temperature, and R/G/B gains via slider or by typing a value; *Reset* restores neutral.
6. **Save one image** — *Save As…* exports the previewed frame (full resolution, with preset + tuning + straighten + orientation) to PNG, TIFF, or JPEG.
7. **Batch a roll** — add files or a folder, choose an output folder and format, then *Start Batch*. Every setting above (preset, film base, tuning, rotation, auto-straighten) is applied to each image; auto-straighten runs per-photo.
8. **Language** — switch between English and 繁體中文 from the *Language* menu or *Settings*; the choice is remembered.

### Tests

```bash
python -m pytest tests/ -v
```

---

## 繁體中文

### 功能特色

- **🎞 獨立負片轉正片引擎** — 內建反轉、橘色片基移除與底片風格，無需 Lightroom 或外掛
- **🎯 手動片基採樣** — 直接在負片上框選最亮的橙色片基；在反轉「之前」移除，使轉換貼合您的底片
- **📐 自動拉直** — 逐張校正旋轉「與」透視（梯形）變形，修正掃描未對齊的問題
- **🎨 底片風格預設** — Kodak Portra 400、Kodak Gold 200、Fuji Velvia 50、Fuji Pro 400H、Ilford HP5 黑白、Kodak Tri-X 400 黑白、Cinestill 800T、Agfa Vista 200，並可複製、編輯、以 JSON 匯出／匯入自訂預設
- **🎚 精細輸出微調** — 曝光、對比、伽瑪、飽和度、白平衡色溫，以及紅／綠／藍各通道增益，每項皆同時提供滑桿「與」精確數值輸入（精細 ±10% 範圍）
- **🔄 旋轉與鏡像** — 90°、−90°、180° 與水平翻轉
- **📦 批次處理** — 一次處理整捲，支援拖放、暫停／取消、進度條、完成摘要與 `conversion_log.txt`
- **💾 專業格式** — 輸出 JPEG（品質滑桿）、16 位元 TIFF 或 PNG；支援 RAW 輸入（CR2、CR3、NEF、ARW、DNG、RAF、ORF、RW2）
- **🌗 前後對照預覽**，附可拖曳分割線
- **🌐 雙語介面** — 英文與繁體中文，可即時切換
- **🔌 選用 Lightroom 橋接** — 可選擇透過 Lightroom Classic + Negative Lab Pro 處理；預設關閉

### 安裝

需要 **Python 3.10 以上**。

```bash
cd reversa
python3 -m venv .venv
source .venv/bin/activate        # Windows 系統：.venv\Scripts\activate
pip install -r requirements.txt
```

### 執行

```bash
python main.py
```

### 使用說明

1. **載入預覽** — 點選「載入預覽圖片」（或在批次佇列中雙擊檔案），並排查看負片與轉換後的正片。
2. **拉直（選用）** — 切換「⊿ 自動拉直」以校正傾斜與透視變形；使用「↺ / ↻ / 180° / ⇄ 鏡像」進行刻意的旋轉與翻轉。
3. **設定片基（選用）** — 點選「選取片基 🎯」並在負片最亮的橙色區域拖曳框選；「清除片基」可回到以預設校正。
4. **選擇預設** — 點選左側面板的底片款式，預覽立即更新；可「複製」內建預設後編輯，並以「匯出」／「匯入」分享。
5. **微調輸出** — 透過滑桿或直接輸入數值調整曝光、對比、伽瑪、飽和度、色溫與紅／綠／藍增益；「重設」可回復中性值。
6. **儲存單張** — 「另存新檔…」可將預覽的影像（完整解析度，含預設、微調、拉直與方向）輸出為 PNG、TIFF 或 JPEG。
7. **批次處理整捲** — 加入檔案或資料夾，選擇輸出資料夾與格式，再按「開始批次處理」。以上所有設定（預設、片基、微調、旋轉、自動拉直）都會套用到每張影像；自動拉直會逐張執行。
8. **語言切換** — 從「語言」選單或「設定」切換英文與繁體中文，選擇會自動記住。

### 測試

```bash
python -m pytest tests/ -v
```

---

## Project Structure | 專案結構

```
reversa/
├── main.py                    # Entry point | 進入點
├── app.py                     # QApplication + theming | 應用程式與主題
├── core/
│   ├── batch_processor.py     # Batch engine | 批次處理引擎
│   ├── film_presets.py        # Film presets | 底片預設
│   ├── image_converter.py     # Conversion + straighten + orientation | 轉換、拉直與方向
│   └── lightroom_bridge.py    # Lightroom/NLP bridge | Lightroom 橋接
├── ui/
│   ├── main_window.py         # Main window | 主視窗
│   ├── preset_panel.py        # Preset list | 預設清單
│   ├── batch_panel.py         # Batch controls | 批次控制
│   ├── preview_panel.py       # Preview + base/straighten/orient | 預覽與片基／拉直／方向
│   ├── tuning_panel.py        # Output tuning controls | 輸出微調
│   └── settings_dialog.py     # Settings | 設定
├── i18n/
│   ├── language_en.json       # English strings
│   └── language_zh-TW.json    # 繁體中文字串
├── presets/custom_presets.json
├── tests/                     # pytest unit tests | 單元測試
├── config.json                # Saved preferences | 使用者偏好
└── requirements.txt
```

---

*Reversa is built for 35mm film workflows, with a dark, darkroom-inspired interface designed for long editing sessions.*
