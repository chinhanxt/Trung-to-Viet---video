# Huong dan dong goi tool giao khach

Tai lieu nay ghi lai cach dong goi ban Python GUI portable de khach co the giai nen va chay tren may cong cong, vi du may quan net.

## Ket luan dong goi

Du an da bo Tauri/React. Huong dong goi chinh la Python portable folder/zip voi PySide6/Qt GUI:

```text
AI-Dubbing-Portable.zip
  AI-Dubbing-Portable/
    run.bat
    config.json
    runtime/
      python/
        python.exe
        Lib/
        Scripts/
    backend/
    Kokoro-Vietnamese-main/
    tools/
      Retrieval-based-Voice-Conversion-WebUI/
      rvc_webui_infer.py
    RVC/
      v1.pth
      v1.index
      v2.pth
      v2.index
    bin/
      ffmpeg.exe
      ffprobe.exe
    cache/
    output/
    logs/
```

Khach chi can giai nen zip va chay `run.bat`.

## Nguyen tac cho may quan net

- Khong yeu cau quyen admin.
- Khong can Node, Rust, Tauri, npm hay cargo.
- Khong phu thuoc Python/FFmpeg co san tren may.
- Khong ghi file vao `C:\Program Files`.
- Khong sua registry, khong cai service.
- Chi ghi vao `cache/`, `output/`, `logs/` trong folder portable.
- Mac dinh nen co CPU fallback. CUDA chi bat neu may co NVIDIA driver phu hop.
- Khong nhung API key, token, cookie vao app giao khach.

## Viec can chuan hoa truoc ban giao

1. Pin dependency trong `backend/requirements-kokoro.txt`.
2. Build runtime tren Windows dung Python version muc tieu.
3. Bo sung `bin/ffmpeg.exe` va `bin/ffprobe.exe`.
4. Test ca CPU mode va GPU mode neu co may NVIDIA.
5. Neu dung API/key dich, chuyen key len backend server rieng thay vi de trong app.

## Quy trinh build Windows portable

1. Tao folder build sach:

```bat
mkdir AI-Dubbing-Portable
cd AI-Dubbing-Portable
mkdir runtime backend Kokoro-Vietnamese-main tools RVC bin cache output logs
```

2. Dat Python portable vao:

```text
runtime/python/python.exe
runtime/python/Lib/site-packages/
```

GUI mac dinh dung PySide6/Qt, nen runtime portable can cai `PySide6`. Tkinter chi la fallback khi set `AI_DUBBING_GUI=tk`.

Neu test tren Ubuntu/Linux, cai them:

```bash
sudo apt install libxcb-cursor0
```

3. Copy source can chay:

```text
backend/
Kokoro-Vietnamese-main/
tools/rvc_webui_infer.py
tools/Retrieval-based-Voice-Conversion-WebUI/
RVC/
config.json
```

4. Cai dependency vao runtime:

```bat
runtime\python\python.exe -m pip install -r backend\requirements-kokoro.txt
```

Neu build GPU, cai dung torch/CUDA wheel phu hop voi driver may dich. Neu khong chac, build ban CPU truoc.

5. Copy binary ngoai:

```text
bin/ffmpeg.exe
bin/ffprobe.exe
```

6. Tao `run.bat`:

```bat
@echo off
setlocal
cd /d "%~dp0"
set PYTHONPATH=%CD%\backend\src
"%CD%\runtime\python\python.exe" -m ai_dubbing_worker.gui
pause
```

7. Nen loai khoi zip:

```text
.venv/
node_modules/
desktop/
frontend/
cache cu/
output cu/
__pycache__/
*.pyc
```

## Checklist test truoc khi gui khach

Test tren Windows sach hoac Windows Sandbox:

- Giai nen zip vao `D:\AI-Dubbing-Portable`.
- Chay `run.bat` khong can admin.
- Chon video input tu Desktop/Downloads.
- Bam `Phan tich`, co timeline hien ra.
- Sua mot cau timeline, bam `Render`.
- Output ghi duoc vao `output/`.
- Nut mo video dau ra chay duoc.
- `cache/` sinh job moi.
- Neu tat mang, loi dich hien ro rang.
- Neu khong co CUDA, chuyen CPU mode va app van chay hoac bao loi de hieu.
- Xoa folder, giai nen lai, app van chay.
- Test duong dan co space, vi du `D:\Tool Khach\AI-Dubbing-Portable`.

## Ban giao nen gom

```text
AI-Dubbing-Portable.zip
HUONG-DAN-SU-DUNG.txt
CHANGELOG.txt
```

Huong dan cho khach chi can ngan gon:

1. Giai nen zip.
2. Chay `run.bat`.
3. Chon video.
4. Chon giong/style/thiet bi.
5. Bam `Phan tich`.
6. Chinh timeline neu can.
7. Bam `Render`.
8. Lay ket qua trong `output/`.

## Ghi chu bao mat

May quan net la moi truong khong dang tin. Khong bao gio dat secret quan trong trong app giao khach. Neu san pham can license, API key, tai khoan dich, hay quota, nen co backend/server rieng de xac thuc va xu ly secret.

Neu khach chi can chay cuc bo offline thi chap nhan rui ro bi copy tool/model. Neu can chong copy nghiem tuc, dung ban client-server: may khach chi upload video, server cua minh xu ly AI va tra file ket qua.
